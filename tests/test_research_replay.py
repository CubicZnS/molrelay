"""Synthetic only. A planner and a writer are replayed without network access."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from molrelay import explain, local_results, log_tools

CASES = json.loads((Path(__file__).parent / "fixtures/research/scenarios.json").read_text())
SETTINGS = {"endpoint": "https://example.invalid", "model": "synthetic"}


def event(name="", **args):
    msg = {"role": "assistant", "content": "DONE"}
    if name:
        msg["tool_calls"] = [
            {
                "id": "mock",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)},
            }
        ]
    return json.dumps({"choices": [{"message": msg}]}).encode()


def sample(case, variant):
    name, field, question, alt, conflict = case
    steps = []
    for i, k in enumerate(("alpha", "beta", "gamma")):
        s = {
            "key": k,
            "job_id": f"{i:032x}",
            "state": "succeeded",
            "scientific_status": "normal",
            "task": {"thermal": "optfreq", "path": "optfreq", "spectrum": "td"}.get(
                name, "measure"
            ),
            "temperature_K": 300,
            "pressure_atm": 1,
            "method": "m",
            "basis": "b",
            "composition": "X",
            "charge": 0,
            "multiplicity": 1,
            "solvent": None,
            "termination": "normal",
            "imaginary_modes": 0,
        }
        if name == "spectrum":
            s["strongest_transition"] = {"nm": 400 + i, "state": 1, "f": 0.5}
        else:
            s[field] = i
        if name == "sensor":
            s["units"] = {field: "V"}
        steps.append(s)
    if variant == "missing":
        steps.pop()
    elif variant == "conflict":
        if conflict == "duplicate":
            steps[-1]["key"] = "beta"
        elif conflict == "unit":
            steps[-1]["units"][field] = "s"
        elif conflict == "withdrawn":
            steps[-1]["scientific_status"] = "review"
        elif conflict == "state_identity":
            steps[-1]["strongest_transition"]["state"] = 2
        else:
            steps[-1][conflict] = 310 if conflict == "temperature_K" else "error"
    return {
        "steps": steps,
        "batch": {"id": name},
        "expected_ids": ["alpha", "beta", "gamma"],
    }, alt if variant == "rewrite" else question


class Replay(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(local_results, "_root", return_value=root))
        self.enterContext(
            patch.object(log_tools.evidence_files, "read_file", side_effect=AssertionError)
        )
        self.enterContext(patch.object(explain.time, "time", return_value=100))

    def test_metrics(self):
        d, _q = sample(CASES["cases"][0], "complete")
        with patch.object(
            explain,
            "_post_json",
            side_effect=[
                event("compare_results", steps=["alpha"]),
                event("compare_results", steps=["alpha"]),
                event(),
            ],
        ):
            audit = log_tools.augment(explain.build_messages(d), d, SETTINGS, "", None)[
                "retrieval"
            ]
        self.assertEqual(audit["unique_calls"], 1)
        self.assertGreater(audit["new_fields"], 0)
        self.assertEqual(audit["read_bytes"], 0)
        self.assertIsNone(audit["tokens"])

    def test_replay(self):
        self.assertTrue(CASES["synthetic"])
        for case in CASES["cases"]:
            for variant in ("complete", "missing", "conflict", "rewrite"):
                d, q = sample(case, variant)
                for initial in (True, False):
                    with self.subTest(case=case[0], variant=variant, initial=initial):
                        with (
                            patch.object(
                                explain,
                                "_post_json",
                                side_effect=[
                                    event("analyze_results", operation="rank", field=case[1]),
                                    event(),
                                ],
                            ),
                            patch.object(
                                explain,
                                "chat_completion",
                                return_value={"model": "mock", "text": "全量第一 999 [G555]"},
                            ),
                        ):
                            args = (d,) if initial else (d, [{"role": "user", "content": q}])
                            endpoint = (
                                explain.analyze_digest
                                if initial
                                else explain.analyze_discussion
                            )
                            rec = endpoint(
                                *args,
                                SETTINGS,
                                "",
                                retrieval=lambda *a: log_tools.augment(*a, None),
                            )
                        self.assertNotIn("999", rec["text"])
                        self.assertNotIn("[G555]", rec["text"])
                        self.assertEqual(
                            rec["retrieval"]["trace"][0]["tool"], "analyze_results"
                        )
                        if variant == "missing":
                            self.assertIn("gamma", rec["text"])
                            self.assertIn("2/3", rec["text"])
                        elif variant == "conflict":
                            self.assertTrue(rec["research_results"][0]["checks"])
                        else:
                            self.assertIn("3/3", rec["text"])
                            self.assertIn("alpha", rec["text"])

    def test_valid_writer_and_retry_no_unchecked_stream(self):
        d, q = sample(CASES["cases"][4], "complete")

        def retrieve(*args):
            return log_tools.augment(*args, None)

        def valid(messages, **kwargs):
            ids = json.loads(messages[0]["content"].split("result_ids=")[-1])
            return {"model": "mock", "text": json.dumps({"result_ids": ids, "plot": "bar"})}

        deltas = []
        with (
            patch.object(
                explain,
                "_post_json",
                side_effect=[
                    event("analyze_results", operation="rank", field="reading"),
                    event(),
                ],
            ),
            patch.object(explain, "chat_completion", side_effect=valid),
        ):
            record = explain.analyze_discussion(
                d,
                [{"role": "user", "content": q}],
                SETTINGS,
                "",
                retrieval=retrieve,
                on_delta=lambda f, t: deltas.append((f, t)),
            )
        self.assertEqual(deltas, [("text", record["text"])])
        self.assertIn("[[plot:bar:2]]", record["text"])
        self.assertFalse(record["local_fallback"])
        self.assertEqual(len(record["writer_usage"]), 1)

    def test_no_tool_no_ranking(self):
        d, q = sample(CASES["cases"][0], "complete")
        with patch.object(explain, "chat_completion", side_effect=AssertionError):
            result = explain.analyze_discussion(
                d, [{"role": "user", "content": q}], SETTINGS, ""
            )
        self.assertIn("暂不报告", result["text"])

    def test_concept_question_is_not_a_request_for_a_number(self):
        d, _ = sample(CASES["cases"][1], "complete")
        concept = json.dumps(
            {"choices": [{"message": {"role": "assistant", "content": "CONCEPT"}}]}
        ).encode()
        with (
            patch.object(explain, "_post_json", return_value=concept),
            patch.object(
                explain, "chat_completion", return_value={"model": "mock", "text": "概念说明"}
            ),
        ):
            reply = explain.analyze_discussion(
                d,
                [{"role": "user", "content": "什么是 Pearson 相关系数？"}],
                SETTINGS,
                "",
                retrieval=lambda *a: log_tools.augment(*a, None),
            )
        self.assertEqual(reply["text"], "概念说明")

    def test_checked_report_survives_save(self):
        d, _ = sample(CASES["cases"][4], "complete")
        d["target"] = {"kind": "batch", "id": "a" * 32}
        with (
            patch.object(
                explain,
                "_post_json",
                side_effect=[
                    event("analyze_results", operation="mean", field="reading"),
                    event(),
                ],
            ),
            patch.object(
                explain,
                "chat_completion",
                return_value={"model": "mock", "text": '{"result_ids":["wrong"]}'},
            ) as writer,
        ):
            rec = explain.analyze_digest(
                d, SETTINGS, "", retrieval=lambda *a: log_tools.augment(*a, None)
            )
        self.assertEqual(writer.call_count, 2)
        self.assertTrue(rec["local_fallback"])
        self.assertIn("均值 = 1 V", rec["text"])
        local_results.save_initial(d, rec)
        local_results.save_followup(d, [{"role": "user", "content": "mean"}], rec)
        saved = local_results.load_discussion(d["target"])
        self.assertEqual(saved["turns"][0]["research_results"], rec["research_results"])
