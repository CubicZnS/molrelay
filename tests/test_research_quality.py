"""Synthetic provenance, review and legacy migration counterexamples."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from molrelay import local_results as store
from molrelay.research_ops import AnalysisRequest, analyze


class Quality(unittest.TestCase):
    def setUp(self):
        self.target = {"kind": "batch", "id": "f" * 32}
        self.row = {
            "key": "u",
            "job_id": "1" * 32,
            "state": "succeeded",
            "scientific_status": "review",
            "issues": ["drift"],
            "quality_issues": [{"id": "drift", "source": "probe"}],
            "dependencies": {"reading": ["probe"], "derived": ["reading"], "other": ["camera"]},
            "reading": 1,
            "derived": 2,
            "other": 7,
        }
        self.d = {
            "batch": {"id": self.target["id"]},
            "target": self.target,
            "steps": [self.row],
        }
        self.enterContext(
            patch.object(
                store,
                "_root",
                return_value=Path(self.enterContext(tempfile.TemporaryDirectory())),
            )
        )

    def run_field(self, k, op="mean"):
        return analyze(self.d, AnalysisRequest(operation=op, field=k))

    def test_independent_and_shared(self):
        self.assertTrue(self.run_field("other").values)
        for k in ("reading", "derived"):
            self.assertFalse(self.run_field(k).values)
        self.row["dependencies"]["other"] = ["derived"]
        self.assertFalse(self.run_field("other").values)
        self.row["dependencies"]["other"] = ["other"]
        self.assertFalse(self.run_field("other").values)

    def test_electronic(self):
        self.row.pop("quality_issues")
        self.row.update(
            issues=["电子结构 · bad grid"],
            electronic={"issues": ["bad grid"]},
            analysis_status="review",
            termination="normal",
            dipole_debye=3,
        )
        self.assertTrue(self.run_field("dipole_debye").values)
        self.row["issues"].append("unresolved")
        self.assertFalse(self.run_field("dipole_debye").values)

    def test_manifest(self):
        state = store.save_initial(self.d, {"text": "old"})
        path = store._discussion_path(self.target)
        before = path.read_bytes()
        view = {
            "id": self.target["id"],
            "steps": [self.row, {"key": "other", "job_id": "2" * 32}],
        }
        with patch.object(
            store, "load_index", return_value={"batches": {view["id"]: {"view": view}}}
        ):
            self.assertEqual(
                store.load_discussion(self.target)["digest"]["expected_ids"], ["u", "other"]
            )
            view["steps"][0] = {**self.row, "job_id": "3" * 32}
            self.assertNotIn("expected_ids", store.load_discussion(self.target)["digest"])
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(state["initial"]["text"], "old")

    def test_scoped_review_expires_with_evidence(self):
        result = self.run_field("other")
        state = store.save_initial(
            self.d, {"text": "fixture", "research_results": [result.model_dump()]}
        )
        change = {
            "action": "exclude",
            "id": result.id,
            "field": "other",
            "step": "u",
            "text": "camera calibration disputed",
        }
        updated = store.save_research(
            self.target, {}, expected=state["revision"], change=change
        )
        self.assertFalse(analyze(updated["digest"], result.request).values)
        self.assertTrue(
            analyze(
                updated["digest"], AnalysisRequest(operation="compare", field="other")
            ).values
        )
        self.assertEqual(updated["digest"]["steps"][0]["scientific_status"], "review")
        self.assertEqual(updated["memory"]["items"][0]["status"], "stale")
        with self.assertRaises(ValueError):
            store.save_research(self.target, {}, expected=updated["revision"], change=change)
        self.row["other"] = 12
        changed = store.replace_digest(self.d)
        review = next(i for i in changed["memory"]["items"] if i.get("field_review"))
        self.assertEqual(review["status"], "stale")
        self.assertTrue(analyze(changed["digest"], result.request).values)

    def test_control_source_is_also_checked(self):
        req = AnalysisRequest.model_validate(
            {"operation": "mean", "field": "other", "design": {"controls": ["reading"]}}
        )
        self.assertFalse(analyze(self.d, req).values)

    def test_identity_blocks_raw_comparison(self):
        self.row.update(
            input_conflicts=["method"], scientific_status="normal", quality_issues=[]
        )
        self.assertFalse(self.run_field("other", "compare").values)

    def test_manifest_declared_membership(self):
        view = {"id": self.target["id"], "steps": [self.row], "expected_ids": ["u", "missing"]}
        with patch.object(
            store, "load_index", return_value={"batches": {view["id"]: {"view": view}}}
        ):
            self.assertEqual(
                store.restore_manifest(self.d, self.target)["expected_ids"],
                view["expected_ids"],
            )
        with patch.object(store, "load_index", return_value={"batches": {view["id"]: 42}}):
            self.assertIs(store.restore_manifest(self.d, self.target), self.d)
