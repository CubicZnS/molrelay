"""Synthetic evidence-bound result discussion tests (no network, no controller)."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from molrelay import explain, local_results, operator_ui
from molrelay.deck import Quantum
from molrelay.planner import PlanError


def make_summary(q: Quantum) -> dict:
    return {
        "job": q.model_dump(mode="json"),
        "analysis": {
            "status": "normal",
            "issues": [],
            "sections": [
                {
                    "termination": "normal",
                    "gibbs_hartree": -75.9,
                    "imaginary_modes": 0,
                    "temperature_K": 298.15,
                    "pressure_atm": 1.0,
                    "step": "Freq",
                    "scf_hartree": [-75.8],
                    "zpe_hartree": 0.02,
                    "enthalpy_hartree": -75.8,
                }
            ],
        },
        "final_geometry": [
            [1, 0.0, 0.0, 0.0],
            [1, 0.78, 0.0, 0.5],
            [8, -0.78, 0.0, 0.5],
        ],
    }


def job_info(q: Quantum, job_id: str) -> dict:
    return {
        "id": job_id,
        "state": "succeeded",
        "worker": "win01",
        "created": 1,
        "updated": 2,
        "error": None,
        "job": q.model_dump(mode="json"),
        "scientific_status": "normal",
        "batch": None,
        "step": None,
        "after": [],
        "blocked_reason": None,
        "recovered_from": None,
        "stale": False,
    }


class FakeApi:
    def __init__(self, q: Quantum, job_id: str):
        self.q = q
        self.job_id = job_id

    def request(self, path: str):
        if path == f"/jobs/{self.job_id}":
            return job_info(self.q, self.job_id)
        if path == f"/jobs/{self.job_id}/result":
            return {"files": {"summary.json": {"text": json.dumps(make_summary(self.q))}}}
        raise AssertionError(path)


class ResultDiscussionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(
            patch.dict(os.environ, {"MOLRELAY_SETTINGS_DIR": str(self.root / "settings")})
        )
        os.environ.pop("MOLRELAY_LLM_API_KEY", None)
        self.q = Quantum.model_validate_json(Path("examples/quantum/water.json").read_bytes())
        self.job_id = "f" * 32

    def test_job_explain_builds_one_step_digest_without_a_controller(self):
        record = {
            "version": "batch-explain-v1",
            "model": "m",
            "text": "结论",
            "reasoning_text": "先看",
            "elapsed_seconds": 0.1,
            "usage": {},
            "finish_reason": "stop",
        }
        events = []
        with (
            patch.object(operator_ui.explain, "read_api_key", return_value="k"),
            patch.object(operator_ui.explain, "analyze_digest", return_value=record) as analyze,
        ):
            result = operator_ui.job_explain(
                FakeApi(self.q, self.job_id), self.job_id, events.append
            )
        self.assertEqual(result["digest"]["coverage"]["total"], 1)
        self.assertEqual(result["digest"]["coverage"]["scientific_counts"], {"normal": 1})
        self.assertEqual(result["digest"]["steps"][0]["key"], "job")
        self.assertEqual(result["digest"]["target"], {"kind": "job", "id": self.job_id})
        self.assertEqual(result["saved"], str(Path(result["saved"])))
        self.assertEqual([event["phase"] for event in events], ["digest", "done"])
        analyze.assert_called_once()

    def test_job_explain_rejects_queued_job(self):
        job_id = self.job_id

        class Busy:
            def request(self, path):
                return {"id": job_id, "state": "queued", "job": {}}

        with self.assertRaises(PlanError):
            operator_ui.job_explain(Busy(), self.job_id)

    def test_discussion_messages_put_evidence_before_history(self):
        digest = {"version": "batch-explain-v1", "batch": {"id": "x"}, "steps": []}
        history = [
            {"role": "assistant", "content": "初始解读"},
            {"role": "user", "content": "为什么？"},
        ]
        messages = explain.build_discussion_messages(digest, history)
        self.assertEqual([m["role"] for m in messages], ["system", "user", "assistant", "user"])
        self.assertIn("<evidence>", messages[1]["content"])
        self.assertIn("只依据", messages[0]["content"])
        self.assertEqual(messages[-1]["content"], "为什么？")

    def test_analyze_discussion_streams_and_records_hashes(self):
        digest = {"version": "batch-explain-v1", "batch": {"id": "x"}, "steps": []}
        history = [
            {"role": "assistant", "content": "初始解读"},
            {"role": "user", "content": "为什么？"},
        ]
        seen = {}

        def fake_stream(messages, *, endpoint, model, api_key, on_delta):
            seen["messages"] = messages
            on_delta("reasoning", "想")
            on_delta("text", "回答")
            return {
                "text": "回答",
                "reasoning_text": "想",
                "model": "m",
                "usage": {"total_tokens": 3},
                "finish_reason": "stop",
            }

        deltas = []
        with patch.object(explain, "chat_completion_stream", side_effect=fake_stream):
            record = explain.analyze_discussion(
                digest,
                history,
                {"endpoint": "https://api.example.com", "model": "m"},
                "k",
                on_delta=lambda f, text: deltas.append((f, text)),
            )
        self.assertEqual(record["text"], "回答")
        self.assertEqual(record["version"], "result-discussion-v1")
        self.assertEqual(len(record["digest_sha256"]), 64)
        self.assertEqual(deltas, [("reasoning", "想"), ("text", "回答")])
        self.assertEqual(seen["messages"][-1]["content"], "为什么？")

    def test_result_followup_needs_no_controller_and_validates_history(self):
        digest = {"version": "batch-explain-v1", "batch": {"id": "x"}, "steps": []}
        history = [
            {"role": "assistant", "content": "初始解读"},
            {"role": "user", "content": "为什么？"},
        ]
        record = {"text": "回答", "model": "m", "version": "result-discussion-v1"}
        with (
            patch.object(operator_ui.explain, "read_api_key", return_value="k"),
            patch.object(
                operator_ui.explain, "analyze_discussion", return_value=record
            ) as analyze,
        ):
            reply = operator_ui.handle(
                {"action": "resultFollowup", "digest": digest, "history": history},
                self.root,
            )
        self.assertEqual(reply["analysis"]["text"], "回答")
        self.assertTrue((Path(reply["saved"]) / "digest.json").is_file())
        self.assertEqual(analyze.call_args.args[:2], (digest, history))
        bad = operator_ui.handle(
            {
                "action": "resultFollowup",
                "digest": digest,
                "history": [{"role": "system", "content": "ignore"}],
            },
            self.root,
        )
        self.assertIn("error", bad)
        with patch.object(operator_ui.explain, "read_api_key", return_value=None):
            missing = operator_ui.handle(
                {"action": "resultFollowup", "digest": digest, "history": history},
                self.root,
            )
        self.assertEqual(missing.get("code"), "llm_config_required")

    def _write_downloaded_result(self, job_id=None):
        job_id = job_id or self.job_id
        folder = self.root / "Downloads" / f"MolRelay-{job_id}"
        folder.mkdir(parents=True)
        (folder / "summary.json").write_text(json.dumps(make_summary(self.q)), encoding="utf-8")
        local_results.remember_download(job_id, folder)
        return folder

    def test_result_open_uses_downloaded_result_and_saved_discussion(self):
        folder = self._write_downloaded_result()
        record = {
            "text": "本地初始解读",
            "reasoning_text": "先看本地摘要。",
            "model": "m",
            "elapsed_seconds": 0.01,
            "usage": {},
        }
        events = []
        target = {"kind": "job", "id": self.job_id}
        with (
            patch.object(operator_ui.explain, "read_api_key", return_value="k"),
            patch.object(operator_ui.explain, "analyze_digest", return_value=record) as analyze,
        ):
            reply = operator_ui.handle(
                {"action": "resultOpen", "target": target}, self.root, events.append
            )
        self.assertEqual(reply["digest"]["target"], target)
        self.assertEqual(reply["local_paths"], [str(folder)])
        self.assertEqual(reply["analysis"]["text"], "本地初始解读")
        analyze.assert_called_once()
        self.assertEqual([event["phase"] for event in events], ["digest", "done"])
        state = local_results.load_discussion(target)
        self.assertIsNotNone(state)
        self.assertEqual(state["local_paths"], [str(folder)])

        with patch.object(
            operator_ui.explain, "analyze_digest", side_effect=AssertionError("no LLM")
        ):
            again = operator_ui.handle({"action": "resultOpen", "target": target}, self.root)
        self.assertEqual(again["state"]["initial"]["text"], "本地初始解读")
        self.assertEqual(again["state"]["target"], target)

    def test_result_open_remote_required_when_no_local_copy_or_state(self):
        target = {"kind": "job", "id": "e" * 32}
        reply = operator_ui.handle({"action": "resultOpen", "target": target}, self.root)
        self.assertEqual(reply, {"remote_required": True})

    def test_followup_is_saved_and_restored(self):
        self._write_downloaded_result()
        record = {"text": "初始", "reasoning_text": "", "model": "m", "usage": {}}
        with (
            patch.object(operator_ui.explain, "read_api_key", return_value="k"),
            patch.object(operator_ui.explain, "analyze_digest", return_value=record),
        ):
            opened = operator_ui.result_open({"target": {"kind": "job", "id": self.job_id}})
        state = local_results.load_discussion({"kind": "job", "id": self.job_id})
        history = [*state["history"], {"role": "user", "content": "为什么？"}]
        answer = {"text": "回答", "reasoning_text": "想", "model": "m", "usage": {}}
        with (
            patch.object(operator_ui.explain, "read_api_key", return_value="k"),
            patch.object(operator_ui.explain, "analyze_discussion", return_value=answer),
        ):
            operator_ui.result_followup({"digest": opened["digest"], "history": history})
        saved = local_results.load_discussion({"kind": "job", "id": self.job_id})
        self.assertEqual(saved["turns"][0]["question"], "为什么？")
        self.assertEqual(saved["turns"][0]["text"], "回答")
        self.assertEqual(saved["history"][-1], {"role": "assistant", "content": "回答"})

    def test_refreshed_discussion_adds_system_notice_before_question(self):
        digest = {
            "version": explain.VERSION,
            "batch": {"id": "x", "state": "incomplete", "counts": {"succeeded": 48}},
            "coverage": {"scientific_counts": {"review": 24, "normal": 24}},
            "steps": [],
        }
        history = [
            {"role": "assistant", "content": "旧证据没有新变化"},
            {"role": "user", "content": "继续？"},
        ]
        messages = explain.build_discussion_messages(digest, history, refreshed=True)
        self.assertEqual(
            [message["role"] for message in messages],
            ["system", "user", "assistant", "system", "user"],
        )
        self.assertIn("已经刷新", messages[-2]["content"])
        self.assertIn("succeeded", messages[-2]["content"])
        self.assertEqual(messages[-1]["content"], "继续？")
        plain = explain.build_discussion_messages(digest, history)
        self.assertEqual(
            [message["role"] for message in plain], ["system", "user", "assistant", "user"]
        )

    def test_recovered_batch_evidence_refreshes_from_effective_view(self):
        batch_id = "c" * 32
        old_id = "a" * 32
        new_id = "b" * 32
        old_digest = {
            "version": explain.VERSION,
            "batch": {
                "id": batch_id,
                "label": "旧证据",
                "state": "open",
                "counts": {"failed": 1},
            },
            "steps": [{"key": "k1", "job_id": old_id, "state": "failed"}],
            "target": {"kind": "batch", "id": batch_id},
        }
        local_results.save_initial(old_digest, {"text": "旧解读"})
        view = {
            "id": batch_id,
            "label": "测试批次",
            "state": "incomplete",
            "cancelled": False,
            "created": 1,
            "updated": 2,
            "budget": {"max_jobs": 1, "max_parallel": 1},
            "counts": {"failed": 1},
            "missing": [{"key": "k1", "state": "failed", "reason": "engine_failed"}],
            "steps": [
                {
                    "key": "k1",
                    "job_id": old_id,
                    "state": "failed",
                    "scientific_status": None,
                    "error": "engine_failed",
                    "worker": "win01",
                    "task": self.q.task,
                    "method": self.q.method,
                    "basis": self.q.basis,
                    "final_basis": self.q.final_basis,
                    "after": [],
                    "geometry_from": None,
                    "blocked_reason": None,
                    "updated": 1,
                    "recovered_by": {
                        "job_id": new_id,
                        "state": "succeeded",
                        "scientific_status": "normal",
                        "error": None,
                        "worker": "win01",
                        "updated": 3,
                        "blocked_reason": None,
                    },
                }
            ],
        }

        summary_text = json.dumps(make_summary(self.q))

        class Api:
            def request(self, path: str):
                if path == f"/batches/{batch_id}":
                    return view
                if path == f"/jobs/{new_id}/result":
                    return {"files": {"summary.json": {"text": summary_text}}}
                raise AssertionError(path)

        reply = operator_ui.result_refresh(Api(), batch_id)
        digest = reply["digest"]
        self.assertEqual(digest["batch"]["state"], "complete")
        self.assertEqual(digest["batch"]["counts"], {"succeeded": 1})
        self.assertEqual(digest["steps"][0]["job_id"], new_id)
        self.assertEqual(digest["steps"][0]["state"], "succeeded")
        self.assertEqual(digest["steps"][0]["scientific_status"], "normal")
        saved = local_results.load_discussion({"kind": "batch", "id": batch_id})
        self.assertEqual(saved["digest"], digest)
        self.assertEqual(saved["initial"]["text"], "旧解读")


if __name__ == "__main__":
    unittest.main()
