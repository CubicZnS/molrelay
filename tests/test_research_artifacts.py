"""Synthetic artifact revisions, with no provider, log or controller access."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from molrelay import local_results as store
from molrelay import operator_ui
from molrelay import research_artifacts as art
from molrelay.research_ops import AnalysisRequest, analyze


class Artifacts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "_root", return_value=self.root))
        self.target = {"kind": "batch", "id": "d" * 32}
        self.d = {
            "target": self.target,
            "batch": {"id": self.target["id"]},
            "expected_ids": list("abcd"),
            "steps": [
                {"key": k, "x": x, "y": y, "group": g}
                for k, x, y, g in zip("abcd", [1, 2, 10, 11], [0, 4, 5, 8], "ABAB")
            ],
        }
        self.q = AnalysisRequest(operation="pearson", field="y", x_field="x", group_by="group")
        self.result = analyze(self.d, self.q)
        self.state = store.save_initial(
            self.d, {"text": "original", "research_results": [self.result.model_dump()]}
        )
        self.chart = self.state["initial"]["artifacts"][0]

    def call(self, **kw):
        request = {
            "action": "resultArtifact",
            "target": self.target,
            "revision": self.state["revision"],
            "command": {"id": self.chart["id"], "revision": len(self.chart["versions"]), **kw},
        }
        reply = operator_ui.handle(request, self.root)
        if "artifact" in reply:
            self.chart = reply["artifact"]
            self.state = store.load_discussion(self.target)
        return reply

    def test_edit_chain(self):
        with (
            patch.object(art, "analyze", side_effect=AssertionError),
            patch.object(operator_ui.evidence_files, "read_file", side_effect=AssertionError),
        ):
            self.assertEqual(self.chart["versions"][0]["spec"]["mark"], "scatter")
            for change in [
                {"group": "merged"},
                {"group": "grouped"},
                {"palette": "green"},
                {"sort": "descending"},
            ]:
                self.assertIn("artifact", self.call(patch=change))
            self.assertIn("artifact", self.call(undo=True))
        versions = self.chart["versions"]
        self.assertEqual(versions[-1]["spec"], versions[-3]["spec"])
        self.assertEqual({v["result_id"] for v in versions}, {self.result.id})
        self.assertEqual(self.state["initial"]["research_results"][0], self.result.model_dump())
        self.assertEqual(self.state["initial"]["text"], "original")

    def test_receipt(self):
        receipt = {
            "status": "ok",
            "rows": 4,
            "marks": 4,
            "legend": 2,
            "series": ["A", "B"],
            "colors": ["rgb(1, 2, 3)", "rgb(5, 6, 7)"],
        }
        self.assertIn("error", self.call(receipt={**receipt, "marks": 3}))
        self.assertIn("error", self.call(receipt={**receipt, "colors": ["red", "red"]}))
        self.assertIn("error", self.call(receipt={**receipt, "colors": ["rgb(1, 2, 3)"] * 2}))
        self.assertIn("artifact", self.call(receipt=receipt))
        self.assertIn("artifact", self.call(patch={"mark": "bar"}))
        self.assertIn("error", self.call(revision=1, receipt=receipt))
        self.assertIn(
            "artifact",
            self.call(
                receipt={
                    "status": "failed",
                    "rows": 4,
                    "marks": 0,
                    "legend": 0,
                    "series": [],
                    "colors": [],
                }
            ),
        )
        self.assertEqual(self.chart["versions"][0]["receipt"]["status"], "ok")

    def test_reanalysis_undo(self):
        request = AnalysisRequest(operation="mean", field="y", scope=["a", "c"])
        reply = self.call(analysis=request.model_dump())
        self.assertIn("artifact", reply)
        v = self.chart["versions"][-1]
        self.assertNotEqual(v["result_id"], self.result.id)
        self.assertEqual(self.chart["results"][v["result_id"]]["values"][0]["mean"], 2.5)
        self.assertIn("artifact", self.call(undo=True))
        self.assertEqual(self.chart["versions"][-1]["result_id"], self.result.id)
        self.assertIn(
            "error", self.call(analysis={**request.model_dump(), "scope": ["outside"]})
        )
        store.replace_digest({**self.d, "steps": self.d["steps"][1:]})
        self.state = store.load_discussion(self.target)
        self.assertIn("error", self.call(analysis=request.model_dump()))

    def test_reject_unsafe_and_ambiguous(self):
        for change in [
            {"css": "url(x)"},
            {"palette": "#fff"},
            {"y": "unknown"},
            {"label": "<script>"},
            {"series_order": ["A", "A"]},
            {"sort": "foo"},
        ]:
            self.assertIn("error", self.call(patch=change))
        self.assertIn("error", self.call(id="a" * 32, patch={"mark": "bar"}))
        self.assertIn("error", self.call(undo=True))
        self.assertIn("error", self.call(patch={"mark": "bar"}, undo=True))

    def test_incomplete_or_duplicate_x_never_connected(self):
        self.assertIn("artifact", self.call(patch={"mark": "line"}))
        for missing in (True, False):
            if missing:
                self.d["steps"][0]["y"] = None
            else:
                self.d["steps"][0].update(y=0, x=10)
            request = AnalysisRequest(
                operation="compare", x_field="x", field="y", group_by="group"
            )
            result = analyze(self.d, request)
            self.state = store.save_initial(self.d, {"research_results": [result.model_dump()]})
            self.chart = self.state["initial"]["artifacts"][0]
            self.assertEqual(self.chart["versions"][0]["spec"]["mark"], "scatter")
            self.assertIn("error", self.call(patch={"mark": "line"}))

    def test_duplicate_titles_require_explicit_selection(self):
        record = {"text": "followup", "research_results": [self.result.model_dump()]}
        self.state = store.save_followup(self.d, [{"role": "user", "content": "again"}], record)
        self.assertIsNone(art.display_context(self.state, None))
        self.assertIn("artifact", self.call(patch={"palette": "green"}))
        first = art.display_context(self.state, self.chart["id"])
        other = art.display_context(self.state, record["artifacts"][0]["id"])
        self.assertEqual(first["spec"]["palette"], "green")
        self.assertEqual(other["spec"]["palette"], "blue")
        self.assertIsNone(first["receipt"])
        self.state["digest"]["steps"][0]["x"] = 77
        self.assertIsNone(art.display_context(self.state, self.chart["id"]))

    def test_legacy_text_is_not_reinterpreted(self):
        old = {"text": "| X | Y |\n|---|---|\n| a | 1 |\n[[plot:bar:2]]"}
        self.assertEqual(store.save_initial(self.d, old)["initial"], old)
        self.assertNotIn("artifacts", old)
