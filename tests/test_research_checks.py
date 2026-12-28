"""Synthetic Gaussian provenance and scientific prerequisites."""

import unittest

from molrelay import explain
from molrelay.gaussian_checks import lineage
from molrelay.research_data import AnalysisRequest
from molrelay.research_ops import analyze


class Checks(unittest.TestCase):
    def test_geometry(self):
        summaries = {
            "parent": {"final_geometry": [[1, 0, 0, 0]]},
            "child": {"job": {"atoms": [["H", 0, 0, 0]]}},
        }
        s = {"key": "child", "after": ["parent"], "geometry_from": "parent"}
        self.assertEqual(lineage(s, summaries), "matched")
        summaries["child"]["job"]["atoms"][0][1] = 1
        self.assertEqual(lineage(s, summaries), "different")
        self.assertEqual(lineage(s, {}), "unknown")
        self.assertEqual(
            lineage({"key": "child", "after": ["parent"], "geometry_from": None}, summaries),
            "independent",
        )
        self.assertEqual(lineage({"key": "child"}, summaries), "unknown")
        digest = explain.build_digest({"steps": [s]}, summaries)
        self.assertEqual(digest["steps"][0]["geometry_check"], "different")

    def test_reference_and_stationarity(self):
        base = {
            "method": "m",
            "basis": "b",
            "charge": 0,
            "multiplicity": 1,
            "composition": "C",
            "temperature_K": 300,
            "pressure_atm": 1,
            "task": "optfreq",
            "termination": "normal",
            "imaginary_modes": 0,
            "solvent": None,
        }
        a, b = dict(base, key="a", gibbs_hartree=-1), dict(base, key="b", gibbs_hartree=-2)
        d = {"steps": [a, b], "expected_ids": ["a", "b"]}
        req = AnalysisRequest(operation="rank", field="gibbs_hartree", descending=False)
        self.assertEqual(analyze(d, req).values[0]["ranks"]["b"], 1)
        for field, value in (
            ("temperature_K", 250),
            ("imaginary_modes", 1),
            ("termination", "error"),
            ("geometry_check", "different"),
            ("method", None),
        ):
            d["steps"] = [a, {**b, field: value}]
            self.assertFalse(analyze(d, req).values)

    def test_unverified_parent_cannot_certify_geometry(self):
        s = {"key": "m", "geometry_from": "p", "after": ["p"]}
        source = {
            "p": {"final_geometry": [[1, 0, 0, 0]]},
            "m": {"job": {"atoms": [["H", 0, 0, 0]]}},
        }
        source["p"]["analysis"] = {"status": "review"}
        self.assertEqual(lineage(s, source), "unknown")
        self.assertEqual(lineage({**s, "geometry_from": None}, source), "independent")

    def test_mismatched_input_summary(self):
        step = {
            "key": "a",
            "method": "m",
            "basis": "b",
            "task": "sp",
            "state": "succeeded",
            "scientific_status": "normal",
        }
        summary = {
            "job": {"method": "other", "basis": "b", "task": "sp"},
            "analysis": {"status": "normal", "sections": [{"dipole_debye": 3}]},
        }
        d = explain.build_digest({"steps": [step]}, {"a": summary})
        self.assertFalse(
            analyze(d, AnalysisRequest(operation="rank", field="dipole_debye")).values
        )
