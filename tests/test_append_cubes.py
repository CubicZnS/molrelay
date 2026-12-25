"""Synthetic tests for post-hoc cube append using a downloaded fchk."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_electronic as electronics

from molrelay.contracts import uid
from molrelay.deck import ELEMENTS, Quantum
from molrelay.operator_ui import append_cubes
from molrelay.planner import PlanError


class FakeApi:
    def __init__(self, job):
        self.job = job
        self.calls = []

    def request(self, path):
        self.calls.append(path)
        return {"state": "succeeded", "job": self.job.model_dump(mode="json")}


class AppendCubesTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.q = Quantum.model_validate_json(Path("examples/quantum/water.json").read_bytes())
        self.assertEqual(self.q.cubes, "none")
        section = electronics.parse(electronics.FIXTURE)["sections"][0]
        section = {
            **section,
            "geometry_atomic_number_angstrom": [
                [ELEMENTS.index(atom[0]), *atom[1:]] for atom in self.q.atoms
            ],
        }
        self.folder = self.root / "downloaded"
        self.folder.mkdir()
        (self.folder / "request.json").write_text(self.q.model_dump_json(), encoding="utf-8")
        (self.folder / "summary.json").write_text(
            json.dumps(
                {
                    "job": self.q.model_dump(mode="json"),
                    "analysis": {"status": "normal", "sections": [section]},
                }
            ),
            encoding="utf-8",
        )
        (self.folder / "job.fchk").write_text("synthetic placeholder", encoding="ascii")

    def fake_cubegen(self, job_id, fchk, specs):
        self.assertEqual(job_id, self.job_id)
        self.assertEqual(fchk, self.folder / "job.fchk")
        out = []
        for spec in specs:
            if spec["role"] == "density":
                text = electronics.cube_text(self.q, electronics.density_values(self.q))
            else:
                text = electronics.cube_text(
                    self.q, electronics.orbital_values(), mo_number=spec["orbital_number"]
                )
            (self.folder / spec["name"]).write_text(text, encoding="ascii")
            out.append({"name": spec["name"], "rc": 0, "size": len(text), "elapsed": 0.01})
        return {"ok": True, "records": out}

    def test_append_density_and_frontier_from_downloaded_fchk(self):
        self.job_id = uid()
        api = FakeApi(self.q)
        with patch(
            "molrelay.operator_ui._windows_append_cubes", side_effect=self.fake_cubegen
        ) as run:
            reply = append_cubes(api, self.job_id, "density+frontier", str(self.folder))
        self.assertEqual(set(reply["files"]), {"density.cube", "homo.cube", "lumo.cube"})
        self.assertEqual(run.call_count, 1)
        self.assertIn(f"/jobs/{self.job_id}", api.calls)
        record = json.loads((self.folder / "electronic.json").read_text())
        self.assertTrue(record["appended"])
        self.assertEqual(record["requested"], "density+frontier")
        self.assertEqual(set(record["files"]), {"density.cube", "homo.cube", "lumo.cube"})
        self.assertTrue(all(fact["ok"] for fact in record["files"].values()))
        with self.assertRaises(PlanError):
            append_cubes(api, self.job_id, "density", str(self.folder))

    def test_append_refuses_job_that_already_requested_cubes(self):
        self.job_id = uid()
        already = self.q.model_copy(update={"cubes": "density"})
        with self.assertRaises(PlanError):
            append_cubes(FakeApi(already), self.job_id, "density", str(self.folder))
