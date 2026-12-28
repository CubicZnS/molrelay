"""Synthetic data coverage and stable identity."""

import unittest

from molrelay.research_data import AnalysisRequest, build_snapshot, select_dataset


def data():
    return {
        "batch": {"id": "demo"},
        "expected_ids": list("abcd"),
        "steps": [
            {"key": "a", "value": 0},
            {"key": "b", "value": 2},
            {"key": "d", "value": 3, "scientific_status": "review"},
            {"key": "x", "value": 6},
        ],
    }


class Coverage(unittest.TestCase):
    def test_partition(self):
        d = data()
        req = AnalysisRequest(operation="rank", field="value")
        ds = select_dataset(build_snapshot(d), req)
        self.assertEqual(ds.included_ids, ["a", "b"])
        self.assertEqual(ds.missing_ids, ["c"])
        self.assertEqual(list(ds.exclusions), ["d"])
        self.assertEqual(ds.unexpected, ["x"])
        self.assertEqual(ds.rows[0].values["value"], 0)
        self.assertEqual(
            select_dataset(
                build_snapshot(d), req.model_copy(update={"scope": ["a"]})
            ).expected_ids,
            ["a"],
        )
        d["steps"].reverse()
        self.assertEqual(ds.revision, build_snapshot(d).revision)
        del d["expected_ids"]
        self.assertIsNone(select_dataset(build_snapshot(d), req).expected_ids)

    def test_duplicate_and_invalid(self):
        d = data()
        d["steps"].append(d["steps"][0])
        req = AnalysisRequest(operation="rank", field="value")
        self.assertIn("a", select_dataset(build_snapshot(d), req).exclusions)
        for extra in (
            {"scope": ["z"]},
            {"scope": ["a", "a"]},
            {"raw": [1]},
            {"field": "../../log"},
            {"field": "job_id"},
        ):
            with self.assertRaises(ValueError):
                select_dataset(
                    build_snapshot(d), AnalysisRequest(**{**req.model_dump(), **extra})
                )
