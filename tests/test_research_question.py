"""Synthetic design and population constraints."""

import json
import unittest

from test_research_transfer import FIX, case

from molrelay import log_tools
from molrelay.research_data import AnalysisRequest
from molrelay.research_ops import analyze
from molrelay.research_question import bind_question


class Questions(unittest.TestCase):
    def setUp(self):
        self.d, self.q = case(FIX["families"][0], "complete")

    def test_roles(self):
        def run(**design):
            return analyze(self.d, AnalysisRequest.model_validate({**self.q, "design": design}))

        self.assertTrue(run(factors=["process"]).values)
        self.assertFalse(run(controls=["process"]).values)
        self.assertEqual(len(run(strata=["process"]).values), 2)
        self.assertFalse(run(independent_id="group").values)
        self.assertFalse(run(pair_key="group").values)
        self.assertTrue(run(pair_key="key").values)
        for bad in (
            {"controls": ["missing"]},
            {"controls": ["process"], "factors": ["process"]},
            {"controls": ["job_id"]},
        ):
            with self.assertRaises(ValueError):
                run(**bad)
        self.assertEqual(
            bind_question(self.d, AnalysisRequest.model_validate(self.q)).scope, list("abcd")
        )

    def test_global_subset_and_single_record_denominators(self):
        for keys in ("abcd", "bc", "d"):
            args = {**self.q, "operation": "rank" if len(keys) > 1 else "compare"}
            if keys != "abcd":
                args["scope"] = list(keys)
            result = analyze(self.d, AnalysisRequest.model_validate(args))
            self.assertEqual(result.dataset.expected_ids, list(keys))
            self.assertEqual(result.dataset.included_ids, list(keys))
            self.assertTrue(result.values)

    def test_partial_agenda(self):
        session = log_tools.Session(self.d, None)
        out = session.execute(
            "analyze_questions",
            json.dumps(
                {
                    "overview": True,
                    "requests": [
                        self.q,
                        {**self.q, "field": "missing"},
                        {"field": "missing2", "operation": "rank"},
                    ],
                }
            ),
        )
        self.assertEqual(len(session.analyses), 1)
        self.assertEqual(len(out["questions"]), 3)
        self.assertEqual(len([i for i in out["questions"] if i.get("clarify")]), 1)

    def test_overview_is_scoped(self):
        from molrelay.research_report import overview

        self.d["steps"][3]["method"] = "outside"
        result = analyze(
            self.d, AnalysisRequest.model_validate({**self.q, "scope": ["a", "b"]})
        )
        self.assertNotIn("outside", overview(self.d, [result.model_dump()]))

    def test_unknown_subquestion_retains_others(self):
        from test_research_transfer import replay

        rec = replay(
            self.d,
            {"overview": True, "requests": [self.q, {"field": "unknown", "operation": "mean"}]},
        )
        self.assertIn("2.5", rec["text"])
        self.assertIn("unknown", rec["text"])
        self.assertIn("当前", rec["text"])

    def test_malformed_sibling_in_lookup(self):
        session = log_tools.Session(self.d, None)
        _, out = session.lookup(
            "analyze_questions",
            json.dumps({"requests": [{"operation": "pearson", "field": "hardness"}, self.q]}),
        )
        self.assertEqual([i["status"] for i in out["questions"]], ["unbound", "available"])
