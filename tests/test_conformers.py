"""Synthetic conformer-batch summaries; no Gaussian execution."""

import copy
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_research import synthetic, water

from molrelay.conformers import (
    HARTREE_TO_KCAL_MOL,
    R_KJ_MOL_K,
    aligned_rmsd,
    parse_degeneracy,
    summarize,
    write_report,
)
from molrelay.deck import ELEMENTS
from molrelay.review import assess

BASE = water("optfreq")
BASE_ANALYSIS = assess(BASE, synthetic(BASE))
BASE_GEOMETRY = [[ELEMENTS.index(atom[0]), *atom[1:]] for atom in BASE.atoms]
GEOMETRY_B = [[8, 0, 0, 0], [1, 0.2, 0, 0.98], [1, 0, 1, 0.05]]
GEOMETRY_C = [[8, 0, 0, 0], [1, 0.4, 0, 0.9], [1, 0, 1, 0.1]]


def candidate(entry, key, **overrides):
    return {
        "key": key,
        "job_id": (key.encode().hex() + "0" * 32)[:32],
        "state": entry.get("state", "succeeded"),
        "scientific_status": entry.get("scientific_status", "normal"),
        "after": entry.get("after", []),
        "geometry_from": None,
        "task": entry.get("task", "optfreq"),
        "method": entry.get("qvariant", BASE).method,
        "basis": entry.get("qvariant", BASE).basis,
        "final_basis": None,
        **overrides,
    }


def write_candidate(root, key, g, geom, q=None, write=True):
    if not write:
        return
    folder = root / key
    folder.mkdir(parents=True, exist_ok=True)
    q = q or BASE
    (folder / "request.json").write_text(q.model_dump_json(), encoding="utf8")
    analysis = copy.deepcopy(BASE_ANALYSIS)
    for section in analysis["sections"]:
        section["geometry_atomic_number_angstrom"] = copy.deepcopy(geom)
    analysis["sections"][-1]["gibbs_hartree"] = g
    summary = {
        "job": q.model_dump(),
        "analysis": analysis,
        "final_geometry": geom,
    }
    (folder / "summary.json").write_text(json.dumps(summary), encoding="utf8")


def write_batch(root, entries):
    steps = []
    for index, entry in enumerate(entries, 1):
        key = entry["key"]
        steps.append(
            candidate(
                entry,
                key,
                **{k: v for k, v in entry.items() if k in ("after", "task")},
            )
        )
    (root / "batch.json").write_text(
        json.dumps(
            {
                "version": "batch-v1",
                "id": "a" * 32,
                "label": "conformer test",
                "state": "complete"
                if all(s["state"] == "succeeded" for s in steps)
                else "incomplete",
                "steps": steps,
            }
        ),
        encoding="utf8",
    )


class ConformerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def directed(self, entries):
        root = self.root / ("batch" + str(len(list(self.root.iterdir()))))
        root.mkdir()
        write_batch(root, entries)
        for entry in entries:
            write_candidate(
                root,
                entry["key"],
                entry["g"],
                entry["geom"],
                entry.get("qvariant"),
                entry.get("write", True),
            )
        return root

    def test_rmsd_proper_rotation_and_reflection(self):
        coords = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]]
        rotated = [[x, -z, y] for x, y, z in coords]
        mirrored = [[x, y, -z] for x, y, z in coords]
        self.assertAlmostEqual(aligned_rmsd(coords, rotated), 0, places=8)
        self.assertGreater(aligned_rmsd(coords, mirrored), 0.05)

    def test_complete_ranking_and_weights(self):
        min_g = -75.9
        delta_kcal = [0.5, 2.0]
        gs = [
            min_g,
            min_g + delta_kcal[0] / HARTREE_TO_KCAL_MOL,
            min_g + delta_kcal[1] / HARTREE_TO_KCAL_MOL,
        ]
        root = self.directed(
            [
                {"key": "c001", "g": gs[0], "geom": BASE_GEOMETRY},
                {"key": "c002", "g": gs[1], "geom": GEOMETRY_B},
                {"key": "c003", "g": gs[2], "geom": GEOMETRY_C},
            ]
        )
        result = summarize(root)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["eligible_count"], 3)
        self.assertEqual(result["distinct_groups"], 3)
        self.assertEqual(
            [r["representative"] for r in result["ranking"]], ["c001", "c002", "c003"]
        )
        self.assertAlmostEqual(
            result["ranking"][1]["delta_g_kcal_mol"], delta_kcal[0], places=6
        )
        self.assertAlmostEqual(
            result["ranking"][2]["delta_g_kj_mol"], delta_kcal[1] * 4.184, places=6
        )
        rt = R_KJ_MOL_K * 298.15
        weights = [
            1.0,
            __import__("math").exp(-delta_kcal[0] * 4.184 / rt),
            __import__("math").exp(-delta_kcal[1] * 4.184 / rt),
        ]
        total = sum(weights)
        for row, expected in zip(result["ranking"], weights, strict=True):
            self.assertAlmostEqual(row["weight"], expected / total, places=9)
        self.assertAlmostEqual(sum(r["weight"] for r in result["ranking"]), 1.0, places=9)
        self.assertAlmostEqual(result["energy"]["rt_kJ_mol"], rt, places=9)
        out = self.root / "complete-report"
        paths = write_report(result, out)
        self.assertEqual(
            {p.name for p in paths},
            {"conformer-summary.json", "coverage.csv", "report.md", "ranking.csv"},
        )
        self.assertIn("构象相对自由能与布居", (out / "report.md").read_text(encoding="utf8"))
        with (out / "ranking.csv").open(encoding="utf8") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(rows[0]["representative"], "c001")
        saved = json.loads((out / "conformer-summary.json").read_text(encoding="utf8"))
        self.assertEqual(saved["status"], "complete")

    def test_duplicate_group_and_explicit_degeneracy(self):
        min_g = -75.9
        g2 = min_g + 0.5 / HARTREE_TO_KCAL_MOL
        root = self.directed(
            [
                {"key": "c001", "g": min_g, "geom": BASE_GEOMETRY},
                {"key": "c002", "g": min_g, "geom": BASE_GEOMETRY},
                {"key": "c003", "g": g2, "geom": GEOMETRY_B},
            ]
        )
        result = summarize(root, degeneracy={"c001": 2})
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["distinct_groups"], 2)
        self.assertEqual(result["ranking"][0]["members"], ["c001", "c002"])
        self.assertEqual(result["ranking"][0]["degeneracy"], 2)
        self.assertEqual(result["ranking"][0]["degeneracy_source"], "explicit")
        self.assertEqual(result["ranking"][1]["degeneracy_source"], "default_1")
        with self.assertRaises(ValueError):
            summarize(root, degeneracy={"c002": 2})
        self.assertEqual(parse_degeneracy(["c001=2", "c003=1"]), {"c001": 2, "c003": 1})

    def test_single_group_with_degeneracy_stays_normalized(self):
        root = self.directed(
            [
                {"key": "c001", "g": -75.9, "geom": BASE_GEOMETRY},
                {"key": "c002", "g": -75.9, "geom": BASE_GEOMETRY},
            ]
        )
        result = summarize(root, degeneracy={"c001": 3})
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["distinct_groups"], 1)
        self.assertAlmostEqual(result["ranking"][0]["weight"], 1.0, places=12)
        self.assertAlmostEqual(result["ranking"][0]["weight_percent"], 100.0, places=9)

    def test_incomplete_and_not_comparable_produce_no_ranking(self):
        root = self.directed(
            [
                {"key": "c001", "g": -75.9, "geom": BASE_GEOMETRY},
                {
                    "key": "c002",
                    "g": -75.8,
                    "geom": GEOMETRY_B,
                    "state": "failed",
                    "write": False,
                },
            ]
        )
        result = summarize(root)
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["ranking"], [])
        self.assertEqual(result["missing"][0]["key"], "c002")
        self.assertIn("state=failed", result["missing"][0]["reason"])
        out = self.root / "incomplete-report"
        write_report(result, out)
        self.assertFalse((out / "ranking.csv").exists())
        self.assertIn("未生成布居", (out / "report.md").read_text(encoding="utf8"))

        other = self.root / "other-batch"
        other.mkdir()
        variant = BASE.model_copy(update={"method": "HF"})
        write_batch(
            other,
            [
                {"key": "c001", "g": -75.9, "geom": BASE_GEOMETRY},
                {"key": "c002", "g": -75.8, "geom": GEOMETRY_B, "qvariant": variant},
            ],
        )
        write_candidate(other, "c001", -75.9, BASE_GEOMETRY)
        write_candidate(other, "c002", -75.8, GEOMETRY_B, variant)
        bad = summarize(other)
        self.assertEqual(bad["status"], "not_comparable")
        self.assertTrue(bad["issues"])
        self.assertEqual(bad["ranking"], [])

    def test_no_eligible_stops(self):
        root = self.directed(
            [
                {
                    "key": "c001",
                    "g": -75.9,
                    "geom": BASE_GEOMETRY,
                    "state": "failed",
                    "write": False,
                },
            ]
        )
        self.assertEqual(summarize(root)["status"], "no_eligible")
        with self.assertRaises(ValueError):
            summarize(root, steps=["missing"])
        with self.assertRaises(ValueError):
            summarize(root, steps=["c001", "c001"])
        with self.assertRaises(ValueError):
            parse_degeneracy(["c001=0"])

    def test_cli_writes_summary_and_returns_two_on_incomplete(self):
        root = self.directed([{"key": "c001", "g": -75.9, "geom": BASE_GEOMETRY}])
        out = self.root / "cli-out"
        done = subprocess.run(
            [
                sys.executable,
                "-m",
                "molrelay",
                "batch",
                "conformers",
                str(root),
                "--out",
                str(out),
            ],
            cwd=Path(__file__).resolve().parents[1],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((out / "ranking.csv").is_file())
        self.assertIn("complete", done.stdout)
        inc = self.root / "cli-incomplete"
        root2 = self.directed(
            [
                {
                    "key": "c001",
                    "g": -75.9,
                    "geom": BASE_GEOMETRY,
                    "state": "failed",
                    "write": False,
                }
            ]
        )
        done = subprocess.run(
            [
                sys.executable,
                "-m",
                "molrelay",
                "batch",
                "conformers",
                str(root2),
                "--out",
                str(inc),
            ],
            cwd=Path(__file__).resolve().parents[1],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(done.returncode, 2)
        self.assertTrue((inc / "report.md").is_file())


if __name__ == "__main__":
    unittest.main()
