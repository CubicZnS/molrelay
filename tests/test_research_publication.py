"""Synthetic end-to-end checks of the publication boundary, without network calls."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from molrelay import discussion, explain, local_results, log_tools, operator_ui, research_checks
from molrelay.research_ops import AnalysisRequest, analyze


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.settings = {"model": "fixture", "endpoint": "https://example.invalid"}
        self.target = {"kind": "batch", "id": "f" * 32}
        rows = [
            {
                "key": k,
                "job_id": f"{i:032x}",
                "task": "optfreq",
                "basis": "b",
                "method": "m",
                "charge": 0,
                "multiplicity": 1,
                "composition": "X",
                "solvent": None,
                "termination": "normal",
                "state": "succeeded",
                "scientific_status": "normal",
                "imaginary_modes": 0,
                "temperature_K": t,
                "pressure_atm": 1,
                "gibbs_hartree": -i,
                "reading": i,
                "units": {"reading": "V"},
            }
            for i, (k, t) in enumerate([("r_42", 277), ("blue-7", 277), ("item9", 320)], 1)
        ]
        self.d = {
            "target": self.target,
            "version": "batch-explain-v1",
            "batch": {"id": self.target["id"]},
            "steps": rows,
            "expected_ids": [r["key"] for r in rows],
        }
        self.enterContext(
            patch.object(log_tools.evidence_files, "read_file", side_effect=AssertionError)
        )

    def test_no_unchecked_output_on_any_channel(self):
        for streaming in (False, True):
            events = []
            with (
                patch.object(explain, "chat_completion", side_effect=AssertionError),
                patch.object(explain, "chat_completion_stream", side_effect=AssertionError),
            ):
                rec = explain.analyze_discussion(
                    self.d,
                    [{"role": "user", "content": "Is item9 the lowest?"}],
                    self.settings,
                    "",
                    on_delta=(lambda *a, sink=events: sink.append(a)) if streaming else None,
                    retrieval=lambda *a: {"concept_only": True},
                )
            self.assertEqual(rec["publication"]["mode"], "restricted")
            self.assertEqual(rec["text"].count("证据冲突"), 1)
            self.assertEqual(events, [("text", rec["text"])] if streaming else [])
            self.assertFalse(rec["reasoning_text"])

    def test_scope_constrains_tools_and_presentation(self):
        question = "比较 blue-7 与 r_42"
        keys = discussion.sample_scope(self.d, question)
        self.assertEqual(keys, ["r_42", "blue-7"])
        self.assertEqual(discussion.guidance(self.d, question)["conflicts"], [])
        self.assertEqual(
            [r["key"] for r in discussion.select_evidence(self.d, question)["steps"]], keys
        )
        session = log_tools.Session(self.d, None, scope=keys)
        self.assertIn("error", session.execute("read_log", '{"step":"item9","start":1}'))
        q = {"operation": "rank", "field": "gibbs_hartree"}
        with self.assertRaises(ValueError):
            session.execute("analyze_results", json.dumps({**q, "scope": ["r_42"]}))
        result = session.execute("analyze_results", json.dumps(q))
        self.assertEqual(set(result["values"][0]["keys"]), set(keys))
        self.assertEqual(
            discussion.guidance(self.d, question, list(session.analyses.values()))["conflicts"],
            [],
        )

    def test_validated_regrouping_can_execute(self):
        q = AnalysisRequest(operation="rank", field="gibbs_hartree")
        result = analyze(self.d, q)
        self.assertFalse(result.values)
        guide = discussion.guidance(self.d, "", [result.model_dump()])
        call = guide["next_steps"][0]["request"]
        self.assertEqual(call["arguments"]["group_by"], "condition")
        session = log_tools.Session(self.d, None)
        out = session.execute(call["tool"], json.dumps(call["arguments"]))
        self.assertEqual(sorted(v["n"] for v in out["values"]), [1, 2])
        self.assertFalse(
            discussion.guidance(self.d, "", list(session.analyses.values()))["conflicts"]
        )

    def test_resolved_units_and_unrelated_conditions(self):
        self.d["steps"][1]["units"]["reading"] = "mV"
        result = analyze(self.d, AnalysisRequest(operation="mean", field="reading", unit="V"))
        self.assertAlmostEqual(result.values[0]["mean"], (1 + 0.002 + 3) / 3)
        self.assertFalse(discussion.guidance(self.d, "", [result.model_dump()])["conflicts"])

    def test_duplicate_keys_have_no_file_or_automated_resolution(self):
        self.d["steps"].append({**self.d["steps"][0], "job_id": "a" * 32})
        session = log_tools.Session(self.d, None)
        self.assertIn("error", session.execute("compare_results", '{"steps":["r_42"]}'))
        guide = discussion.guidance(self.d, "r_42")
        self.assertEqual(guide["next_steps"][0]["kind"], "manual")
        self.assertIsNone(guide["next_steps"][0]["request"])

    def test_unknown_writer_fields_do_not_reach_report(self):
        for key, value in [
            ("hypothesis", "建议再做一次计算"),
            ("hypothesis", "Collect more data"),
            ("conclusion", "sure"),
            ("action", {"type": "submit"}),
        ]:
            with self.assertRaises(ValueError):
                research_checks.check_result(
                    [{"id": "abc"}], json.dumps({"result_ids": ["abc"], key: value})
                )

    def test_observations_are_local_and_persisted(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(local_results, "_root", return_value=root))
        self.enterContext(patch.object(explain, "read_api_key", side_effect=AssertionError))
        state = local_results.save_initial(self.d, {"text": "synthetic"})
        for question, answer in [
            ("How many steps?", "3"),
            ("只看 blue-7 的温度是多少？", "277 K"),
            ("r_42 reading", "1 V"),
        ]:
            reply = operator_ui.result_followup(
                {
                    "digest": self.d,
                    "history": [{"role": "user", "content": question}],
                    "revision": state["revision"],
                }
            )
            self.assertIn(answer, reply["analysis"]["text"])
            state = local_results.load_discussion(self.target)
            self.assertEqual(state["turns"][-1]["publication"]["mode"], "observation")
