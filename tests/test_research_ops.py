"""Synthetic exact identities and negative controls."""

import unittest

from molrelay.research_data import AnalysisRequest
from molrelay.research_ops import analyze


def calc(op, xs=(1, 2, 3), ys=(3, 5, 7), **kwargs):
    rows = [
        {"key": str(i), "x": x, "y": y, "units": {"x": "1", "y": "1"}, "group": str(i % 2)}
        for i, (x, y) in enumerate(zip(xs, ys))
    ]
    d = {"batch": {"id": "demo"}, "expected_ids": [r["key"] for r in rows], "steps": rows[::-1]}
    return analyze(
        d,
        AnalysisRequest(
            operation=op,
            field="y",
            x_field="x"
            if op in ("pearson", "spearman", "regression", "leave_one_out", "difference")
            else None,
            **kwargs,
        ),
    )


class Ops(unittest.TestCase):
    def test_linear(self):
        for x, y in [((1, 2, 3), (3, 5, 7)), ((3, 1, 2), (7, 3, 5))]:
            fit = calc("regression", x, y).values[0]
            self.assertEqual((fit["slope"], fit["intercept"]), (2, 1))
            self.assertAlmostEqual(calc("pearson", x, y).values[0]["r"], 1)
        self.assertEqual(calc("difference").values[0]["differences"]["0"], 2)
        self.assertEqual(len(calc("leave_one_out").values[0]["omissions"]), 3)
        self.assertAlmostEqual(calc("spearman", ys=(2, 2, 4)).values[0]["rho"], 0.866025403784)
        self.assertEqual(calc("mean").values[0]["mean"], 5)
        self.assertEqual(len(calc("summary", group_by="group").values), 2)
        self.assertEqual(
            calc("rank", ys=(4, 4, 3)).values[0]["ranks"], {"0": 1, "1": 1, "2": 3}
        )

    def test_degenerate(self):
        for xs in [(1, 1, 1), (1,), (float("nan"),)]:
            result = calc("regression", xs)
            self.assertFalse(result.values)
            self.assertIn("block", [c.outcome for c in result.checks])

    def test_conversion(self):
        d = {
            "steps": [
                {"key": "a", "x": 1, "y": 2, "units": {"y": "V"}},
                {"key": "b", "x": 2, "y": 4000, "units": {"y": "mV"}},
            ]
        }
        req = AnalysisRequest(operation="regression", field="y", x_field="x", unit="mV")
        self.assertEqual(analyze(d, req).values[0]["slope"], 2000)
        self.assertEqual(
            analyze(d, req.model_copy(update={"operation": "pearson"})).values[0]["r"], 1
        )

    def test_unrelated_units_cannot_create_a_winner(self):
        d = {
            "steps": [
                {"key": "a", "v": 2, "units": {"v": "s"}},
                {"key": "b", "v": 1, "units": {"v": "V"}},
            ]
        }
        self.assertFalse(analyze(d, AnalysisRequest(operation="rank", field="v")).values)

    def test_unknown_baseline_and_reference_exclusion(self):
        d = {"steps": [{"key": "a", "value": 2}], "expected_ids": ["a", "missing"]}
        req = AnalysisRequest(operation="rank", field="value", scope=["a"])
        result = analyze(d, req)
        self.assertEqual(result.checks[0].rule_id, "coverage")
        self.assertEqual(result.dataset.expected_ids, ["a"])
