"""Synthetic, isolated research sessions."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from molrelay import local_results as store
from molrelay import operator_ui
from molrelay import research_state as memory
from molrelay.research_ops import AnalysisRequest, analyze


class StateTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(store, "_root", return_value=self.root))
        self.target = {"kind": "batch", "id": "a" * 32}
        self.d = {
            "target": self.target,
            "batch": {"id": self.target["id"], "label": "same"},
            "steps": [{"key": "a", "value": 1}, {"key": "b", "value": 2}],
            "expected_ids": ["a", "b"],
            "version": "batch-explain-v1",
        }
        store.save_initial(self.d, {"text": "unverified old claim"})

    def load(self):
        return store.load_discussion(self.target)

    def test_thirty_turns_and_refresh(self):
        store.save_research(self.target, {"hypothesis": "tentative", "questions": "unclear"})
        for i in range(30):
            state = self.load()
            result = analyze(
                self.d, AnalysisRequest(operation="mean", field="value", scope=["ab"[i % 2]])
            )
            store.save_followup(
                self.d,
                state["history"] + [{"role": "user", "content": "test"}],
                {"text": "tentative", "research_results": [result.model_dump()]},
                expected=state["revision"],
            )
        state = self.load()
        self.assertEqual(len(state["turns"]), 30)
        self.assertEqual(
            len([it for it in state["memory"]["items"] if it["kind"] == "finding"]), 2
        )
        self.assertIn("unclear", str(memory.context(state["memory"])))
        self.assertNotIn("unverified old claim", str(state["memory"]))
        newer = {**self.d, "steps": [{"key": "a", "value": 3}, self.d["steps"][1]]}
        store.replace_digest(newer)
        current = self.load()
        self.assertEqual(current["history"], state["history"])
        found = [it["status"] for it in current["memory"]["items"] if it["kind"] == "finding"]
        self.assertCountEqual(found, ["stale", "supported"])
        self.assertNotIn("stale", str(memory.context(current["memory"])))
        self.assertEqual(
            next(it for it in current["memory"]["items"] if it["kind"] == "hypothesis")[
                "status"
            ],
            "open",
        )

    def test_compare_and_swap(self):
        revision = self.load()["revision"]

        def update(n):
            try:
                store.save_research(self.target, {"goal": str(n)}, expected=revision)
                return True
            except ValueError:
                return False

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(update, [1, 2])), 1)
        with self.assertRaises(ValueError):
            store.save_followup(self.d, [], {"text": "late"}, expected=revision)
        self.assertFalse(self.load()["turns"])

    def test_corrupt_and_missing(self):
        store.save_research(self.target, {"review": "user only"})
        path = store.memory_path(self.target, self.load()["revision"])
        data = path.read_bytes()
        path.write_text('{"version":999}')
        self.assertTrue(self.load()["memory_warning"])
        with self.assertRaises(ValueError):
            store.save_research(self.target, {})
        self.assertEqual(path.read_text(), '{"version":999}')
        path.unlink()
        self.assertIn("user only", str(self.load()["memory"]))
        self.assertTrue(data)

    def test_isolation_and_legacy(self):
        other = {"kind": "job", "id": self.target["id"]}
        store.save_research(self.target, {"review": "private review"})
        store.save_initial({**self.d, "target": other}, {"text": "other"})
        self.assertNotIn("private review", str(store.load_discussion(other)))
        legacy = self.load()
        legacy.pop("revision")
        legacy.pop("memory")
        store._write_json(store._discussion_path(self.target), legacy)
        self.assertNotIn("unverified old claim", str(self.load()["memory"]))

    def test_correction_and_local_recompute(self):
        result = analyze(self.d, AnalysisRequest(operation="mean", field="value"))
        store.save_followup(
            self.d,
            self.load()["history"],
            {
                "research_results": [result.model_dump()],
                "text": "answer",
                "proposals": [{"kind": "question", "text": "open issue"}],
            },
        )
        state = self.load()
        question = next(i for i in state["memory"]["items"] if i["kind"] == "question")
        store.save_research(
            self.target,
            state["research"],
            change={"id": question["id"], "action": "correct", "text": "human correction"},
        )
        self.assertIn("human correction", str(memory.context(self.load()["memory"])))
        new = {**self.d, "steps": [{"key": "a", "value": 4}, self.d["steps"][1]]}
        store.replace_digest(new)
        stale = next(i for i in self.load()["memory"]["items"] if i["status"] == "stale")
        with patch.object(operator_ui.explain, "read_api_key", side_effect=AssertionError):
            reply = operator_ui.result_followup(
                {
                    "digest": new,
                    "recompute": stale["id"],
                    "history": [{"role": "user", "content": "repeat"}],
                }
            )
        self.assertIn("均值 = 3", reply["analysis"]["text"])
        self.assertEqual(self.load()["turns"][0]["text"], "answer")

    def test_late_and_cancelled(self):
        def changed(*args, **kwargs):
            store.save_research(self.target, {"goal": "changed"})
            return {"text": "late"}

        with (
            patch.object(operator_ui.explain, "read_api_key", return_value="synthetic"),
            patch.object(operator_ui.explain, "load_llm_settings", return_value={}),
            patch.object(operator_ui.explain, "analyze_discussion", side_effect=changed),
            patch.object(operator_ui, "_save_explanation", side_effect=AssertionError),
            self.assertRaises(store.Changed),
        ):
            operator_ui.result_followup(
                {"digest": self.d, "history": [{"role": "user", "content": "go"}]}
            )
        self.assertFalse(self.load()["turns"])

    def test_cancel_mid_lookup_discards_proposals(self):
        from test_log_tools import completion

        d = {**self.d, "steps": [{"key": "a", "job_id": "c" * 32, "state": "succeeded"}]}
        store.replace_digest(d)
        before = self.load()
        events = []

        def progress(event):
            events.append(event)
            return event.get("kind") != "resolved"

        with (
            patch.object(operator_ui.explain, "read_api_key", return_value="synthetic"),
            patch.object(
                operator_ui.explain,
                "load_llm_settings",
                return_value={"model": "mock", "endpoint": "https://example.invalid"},
            ),
            patch.object(
                operator_ui.explain,
                "_post_json",
                side_effect=[
                    completion("propose_note", {"kind": "question", "text": "not published"}),
                    completion(),
                ],
            ),
            patch.object(operator_ui, "_save_explanation", side_effect=AssertionError),
        ):
            response = operator_ui.handle(
                {
                    "action": "resultFollowup",
                    "digest": d,
                    "history": [{"role": "user", "content": "look"}],
                },
                self.root,
                progress,
            )
        self.assertTrue(response.get("cancelled"))
        self.assertEqual(self.load(), before)

    def test_preference_withdrawal_and_write_failure(self):
        store.save_research(self.target, {"preference": "by group"})
        self.assertIn("by group", str(memory.context(self.load()["memory"])))
        store.save_research(self.target, {"preference": ""})
        before = self.load()
        self.assertNotIn("by group", str(memory.context(before["memory"])))
        original = store._write_json

        def fail(path, value):
            if path.parent.name == "discussions":
                raise OSError("synthetic")
            original(path, value)

        with patch.object(store, "_write_json", side_effect=fail), self.assertRaises(OSError):
            store.save_research(self.target, {"goal": "new"})
        self.assertEqual(before, self.load())

    def test_derived_and_unbound_model_proposals_expire(self):
        store.save_followup(
            self.d,
            self.load()["history"],
            {"text": "old", "proposals": [{"kind": "hypothesis", "text": "old guess"}]},
        )
        store.replace_digest(
            {**self.d, "steps": [{"key": "a", "value": 7}, self.d["steps"][1]]}
        )
        self.assertNotIn("old guess", str(memory.context(self.load()["memory"])))
        self.assertIn("old guess", str(self.load()["memory"]))

    def test_empty_goal_and_proposal_repetition(self):
        store.save_research(self.target, {"goal": ""})
        for n in range(3):
            store.save_followup(
                self.d,
                self.load()["history"],
                {"text": "test", "proposals": [{"kind": "hypothesis", "text": "tentative"}]},
            )
        ctx = memory.context(self.load()["memory"])
        self.assertEqual([i["status"] for i in ctx["hypothesis"]], ["open"])
        store.save_research(self.target, {"goal": "new goal"})
        self.assertNotIn("hypothesis", memory.context(self.load()["memory"]))

    def test_no_stale_context_after_dispute(self):
        result = analyze(self.d, AnalysisRequest(operation="mean", field="value"))
        store.save_followup(
            self.d,
            self.load()["history"],
            {"research_results": [result.model_dump()], "text": "Old interpretation"},
        )
        state = self.load()
        item = next(i for i in state["memory"]["items"] if i["kind"] == "finding")
        store.save_research(
            self.target, state["research"], change={"id": item["id"], "action": "dispute"}
        )
        seen = []

        def capture(digest, history, *args, **kw):
            seen.append((digest, history))
            return {"text": "test"}

        with (
            patch.object(operator_ui.explain, "read_api_key", return_value="synthetic"),
            patch.object(operator_ui.explain, "load_llm_settings", return_value={}),
            patch.object(operator_ui.explain, "analyze_discussion", side_effect=capture),
            patch.object(operator_ui, "_save_explanation", return_value=self.root),
        ):
            operator_ui.result_followup(
                {"digest": self.d, "history": [{"role": "user", "content": "continue"}]}
            )
        self.assertNotIn("Old interpretation", str(seen))
        self.assertIn("disputed", str(seen[0][0]["research_memory"]))
