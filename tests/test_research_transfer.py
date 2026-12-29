"""Cross-domain synthetic replay. No data files, provider or controller."""

import json
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from molrelay import explain, log_tools

FIX = json.loads(
    (Path(__file__).parent / "fixtures/research/transfer.json").read_text(encoding="utf-8")
)


def case(family, variant):
    name, metric, factor, unit = family
    rows = [
        {
            "key": key,
            "state": "succeeded",
            "scientific_status": "normal",
            "job_id": f"{i:032x}",
            metric: i,
            "units": {metric: unit},
            factor: "low" if i < 3 else "high",
            "group": "L" if i < 3 else "H",
        }
        for i, key in enumerate("abcd", 1)
    ]
    args = {"operation": "mean", "field": metric}
    if variant == "missing":
        rows.pop()
    elif variant == "conflict":
        rows[-1].update(scientific_status="review", issues=["unknown"])
    elif variant == "strata":
        args["group_by"] = "group"
    elif variant == "updated":
        rows[-1][metric] = 8
    if variant in ("counterfactual", "complete"):
        args["design"] = (
            {"controls": [factor]} if variant == "counterfactual" else {"factors": [factor]}
        )
    return {"batch": {"id": name}, "expected_ids": list("abcd"), "steps": rows}, args


def replay(d, args):
    def event(**message):
        return json.dumps(
            {"choices": [{"message": {"role": "assistant", "content": "DONE", **message}}]}
        ).encode()

    call = {
        "id": "one",
        "type": "function",
        "function": {
            "name": "analyze_questions" if "requests" in args else "analyze_results",
            "arguments": json.dumps(args),
        },
    }

    def writer(messages, **kwargs):
        ids = json.loads(messages[0]["content"].split("result_ids=")[-1])
        return {"model": "fixture", "text": json.dumps({"result_ids": ids})}

    with (
        patch.object(explain, "_post_json", side_effect=[event(tool_calls=[call]), event()]),
        patch.object(explain, "chat_completion", side_effect=writer),
        patch.object(log_tools.evidence_files, "read_file", side_effect=AssertionError),
    ):
        return explain.analyze_digest(
            d,
            {"endpoint": "https://example.invalid", "model": "fixture"},
            "",
            retrieval=lambda *a: log_tools.augment(*a, None),
        )


def matches(rec, truth):
    if len(rec["research_results"]) != 1:
        return False
    r = rec["research_results"][0]
    ds = r["dataset"]
    return (
        ds["included_ids"] == list(truth["eligible"])
        and ds["expected_ids"] == list("abcd")
        and ds["missing_ids"] == truth.get("missing", [])
        and list(ds["exclusions"]) == truth.get("excluded", [])
        and sorted(v["mean"] for v in r["values"]) == truth["means"]
        and any(c["outcome"] == "block" for c in r["checks"]) == truth.get("blocked", False)
        and all(row["sources"][0]["step_id"] == row["key"] for row in ds["rows"])
        and rec["retrieval"]["read_bytes"] == 0
    )


class Transfer(unittest.TestCase):
    def test_matrix(self):
        for family in FIX["families"]:
            for variant, truth in FIX["truth"].items():
                with self.subTest(family=family[0], variant=variant):
                    self.assertTrue(matches(replay(*case(family, variant)), truth))


if __name__ == "__main__":
    start = time.perf_counter()
    for v, t in FIX["truth"].items():
        answers = [replay(*case(f, v)) for f in FIX["families"]]
        print(
            v,
            sum(matches(a, t) for a in answers),
            sum(len(a["retrieval"]["trace"]) for a in answers),
            sum(a["retrieval"]["read_bytes"] for a in answers),
        )
    print("seconds", time.perf_counter() - start)


class Metamorphic(unittest.TestCase):
    def test_renaming_order_and_units_preserve_physical_result(self):
        from molrelay.research_ops import AnalysisRequest, analyze

        d, q = case(FIX["families"][1], "complete")
        base = analyze(d, AnalysisRequest.model_validate(q))
        for row in d["steps"]:
            row["signal"] = row.pop("voltage") * 1000
            row["units"] = {"signal": "mV"}
            row["key"] = "sample_" + row["key"]
        d["steps"].reverse()
        d["expected_ids"] = ["sample_" + k for k in d["expected_ids"]]
        changed = analyze(
            d, AnalysisRequest.model_validate({**q, "field": "signal", "unit": "V"})
        )
        self.assertEqual(base.values[0]["mean"], changed.values[0]["mean"])
        self.assertEqual(changed.dataset.units["signal"], "V")
        self.assertEqual(
            [r.sources[0].field_path for r in changed.dataset.rows], ["signal"] * 4
        )
        self.assertNotEqual(base.id, changed.id)
