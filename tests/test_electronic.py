"""Synthetic cube fixtures only; no Windows Gaussian or cubegen execution."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_quantum import FIXTURE
from test_research import synthetic, water

from molrelay.client import download_result
from molrelay.contracts import Claim, Submission, uid
from molrelay.cube import BOHR_TO_ANGSTROM, CubeError, read_cube
from molrelay.deck import ELEMENTS, Quantum, deck
from molrelay.electronic import cube_plan, possible_names, validate_cube
from molrelay.glog import parse
from molrelay.local import local_queue
from molrelay.quantum import claim_job, deliver, finalize_run


def cube_text(q, values, mo_number=None):
    """A tiny valid cube: 3x2x2 grid, 0.5 bohr voxels, identical atom order."""
    count = len(values)
    assert count == 3 * 2 * 2
    lines = ["synthetic cube", "MolRelay electronic test"]
    natoms = -len(q.atoms) if mo_number is not None else len(q.atoms)
    lines.append(f"{natoms} 0.0 0.0 0.0 1")
    lines.append("3 0.5 0.0 0.0")
    lines.append("2 0.0 0.5 0.0")
    lines.append("2 0.0 0.0 0.5")
    for element, x, y, z in q.atoms:
        lines.append(
            f"{ELEMENTS.index(element)} {ELEMENTS.index(element)}.0 "
            f"{x / BOHR_TO_ANGSTROM:.6f} {y / BOHR_TO_ANGSTROM:.6f} "
            f"{z / BOHR_TO_ANGSTROM:.6f}"
        )
    if mo_number is not None:
        lines.append(f"1 {mo_number}")
    lines.extend(" ".join(str(value) for value in values[i : i + 6]) for i in (0, 6))
    return "\n".join(lines) + "\n"


def density_values(q):
    values = [0.0] * 12
    electrons = sum(ELEMENTS.index(a[0]) for a in q.atoms) - q.charge
    values[0] = electrons / 0.125
    return values


def orbital_values():
    values = [0.0] * 12
    values[0] = 8**0.5
    return values


class ElectronicTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.q = Quantum.model_validate_json(Path("examples/quantum/water.json").read_bytes())
        self.section = parse(FIXTURE)["sections"][0]
        self.install = self.root / "G16W"
        self.install.mkdir()
        self.exe = self.install / "g16.exe"
        self.exe.write_bytes(b"MZ")
        (self.install / "cubegen.exe").write_bytes(b"MZ")

    def cube(self, name, text):
        path = self.root / name
        path.write_text(text, encoding="ascii")
        return path

    def test_orbitals_and_frontier_indices(self):
        self.assertEqual(len(self.section["orbitals"]["alpha"]["occupied"]), 5)
        frontier = self.section["alpha_frontier"]
        self.assertEqual(frontier["homo_orbital"], 5)
        self.assertEqual(frontier["lumo_orbital"], 6)
        self.assertEqual(frontier["occupied_count"], 5)
        self.assertEqual(frontier["virtual_count"], 2)

    def test_cube_reader_accepts_only_valid_grids(self):
        values = density_values(self.q)
        path = self.cube("density.cube", cube_text(self.q, values))
        cube = read_cube(path)
        self.assertEqual(cube["grid"], [3, 2, 2])
        self.assertEqual(cube["natoms"], 3)
        self.assertAlmostEqual(cube["integral"], 10.0)
        self.assertAlmostEqual(cube["voxel_volume_bohr3"], 0.125)
        spec = cube_plan(self.q.model_copy(update={"cubes": "density"}), self.section)[0]
        self.assertEqual(validate_cube(self.q, spec, cube), [])
        bad = self.cube("bad.cube", cube_text(self.q, [0.0] * 12))
        bad_cube = read_cube(bad)
        self.assertTrue(
            any("电子数" in issue for issue in validate_cube(self.q, spec, bad_cube))
        )
        with self.assertRaises(CubeError):
            read_cube(self.cube("truncated.cube", cube_text(self.q, values)[:-50]))

    def test_orbital_cube_norm_and_mo_number(self):
        spec = cube_plan(self.q.model_copy(update={"cubes": "frontier"}), self.section)[0]
        self.assertEqual(spec["name"], "homo.cube")
        self.assertEqual(spec["kind"], "MO=HOMO")
        self.assertEqual(spec["orbital_number"], 5)
        path = self.cube("homo.cube", cube_text(self.q, orbital_values(), mo_number=5))
        cube = read_cube(path)
        self.assertAlmostEqual(cube["integral_squared"], 1.0)
        self.assertEqual(cube["mo_numbers"], [5])
        self.assertEqual(validate_cube(self.q, spec, cube), [])
        wrong = read_cube(self.cube("wrong.cube", cube_text(self.q, orbital_values(), 6)))
        self.assertTrue(any("MO 编号" in issue for issue in validate_cube(self.q, spec, wrong)))
        bad_norm = read_cube(self.cube("norm.cube", cube_text(self.q, [0.0] * 12, mo_number=5)))
        self.assertTrue(
            any("归一化" in issue for issue in validate_cube(self.q, spec, bad_norm))
        )

    def test_cube_geometry_uses_final_log_geometry(self):
        q = water("sp")
        shifted = q.model_copy(
            update={
                "atoms": [
                    (q.atoms[0][0], q.atoms[0][1] + 0.05, *q.atoms[0][2:]),
                    *q.atoms[1:],
                ]
            }
        )
        geometry = [[ELEMENTS.index(atom[0]), *atom[1:]] for atom in shifted.atoms]
        spec = cube_plan(q.model_copy(update={"cubes": "density"}), None)[0]
        cube = read_cube(self.cube("shifted.cube", cube_text(shifted, density_values(shifted))))
        self.assertTrue(any("坐标" in issue for issue in validate_cube(q, spec, cube)))
        self.assertEqual(validate_cube(q, spec, cube, geometry), [])
        self.assertEqual(validate_cube(shifted, spec, cube, geometry), [])

    def test_plan_supports_restricted_and_two_spin_blocks(self):
        q = self.q.model_copy(update={"cubes": "density+frontier"})
        plan = cube_plan(q, self.section)
        self.assertEqual(
            {item["name"] for item in plan}, {"density.cube", "homo.cube", "lumo.cube"}
        )
        self.assertEqual(
            [item["kind"] for item in plan], ["FDensity=SCF", "MO=HOMO", "MO=LUMO"]
        )
        self.assertEqual(
            possible_names(q),
            {
                "density.cube",
                "homo.cube",
                "lumo.cube",
                "alpha_homo.cube",
                "alpha_lumo.cube",
                "beta_homo.cube",
                "beta_lumo.cube",
            },
        )
        unrestricted = json.loads(json.dumps(self.section))
        unrestricted["orbitals"]["beta"] = unrestricted["orbitals"]["alpha"]
        unrestricted["beta_frontier"] = unrestricted["alpha_frontier"]
        plan = cube_plan(q, unrestricted)
        self.assertEqual(
            {item["name"] for item in plan},
            {
                "density.cube",
                "alpha_homo.cube",
                "alpha_lumo.cube",
                "beta_homo.cube",
                "beta_lumo.cube",
            },
        )
        self.assertEqual(
            [item["kind"] for item in plan if item["name"].startswith("beta")],
            ["BMO=HOMO", "BMO=LUMO"],
        )
        self.assertIn("beta_lumo.cube", possible_names(q))
        one_electron = json.loads(json.dumps(self.section))
        one_electron["orbitals"]["beta"] = {"occupied": [], "virtual": [0.2, 0.3]}
        one_electron.pop("beta_frontier", None)
        q2 = self.q.model_copy(update={"cubes": "frontier", "charge": 1, "multiplicity": 2})
        names = {item["name"] for item in cube_plan(q2, one_electron)}
        self.assertIn("alpha_homo.cube", names)
        self.assertIn("beta_lumo.cube", names)
        self.assertNotIn("beta_homo.cube", names)

    def test_review_checks_occupied_count_and_requested_frontier(self):
        from molrelay.review import assess

        q = water("sp")
        self.assertEqual(assess(q, synthetic(q))["status"], "normal")
        bad = synthetic(q).replace(
            " Alpha  occ. eigenvalues -- -0.5 -0.5 -0.5 -0.5 -0.5",
            " Alpha  occ. eigenvalues -- -0.5 -0.5 -0.5 -0.5",
        )
        self.assertEqual(assess(q, bad)["status"], "review")
        requested = q.model_copy(update={"cubes": "frontier"})
        result = assess(requested, synthetic(requested))
        self.assertEqual(result["status"], "normal", result["issues"])
        missing = synthetic(requested).replace(" Alpha virt. eigenvalues -- 0.10 0.2\n", "")
        self.assertEqual(assess(requested, missing)["status"], "review")

    def fake_cubegen(self, q, calls):
        def run(command, **kwargs):
            calls.append(command)
            folder = Path(kwargs["cwd"])
            kind = command[2]
            name = command[4]
            if kind == "FDensity=SCF":
                text = cube_text(q, density_values(q))
            elif kind == "MO=HOMO":
                text = cube_text(q, orbital_values(), mo_number=5)
            elif kind == "MO=LUMO":
                text = cube_text(q, orbital_values(), mo_number=6)
            else:
                raise AssertionError(kind)
            (folder / name).write_text(text, encoding="ascii")
            return subprocess.CompletedProcess(command, 0, b"", b"")

        return run

    def test_finalize_generates_cubes_and_report(self):
        q = water("sp", cubes="density+frontier")
        folder = self.root / "finalize"
        folder.mkdir()
        (folder / "job.log").write_text(synthetic(q), encoding="latin1")
        (folder / "job.chk").write_bytes(b"CHK")
        (folder / "job.fchk").write_bytes(b"fchk")
        (folder / "execution.json").write_text(
            json.dumps({"process": "exited", "returncode": 0}), encoding="ascii"
        )
        calls = []
        with patch(
            "molrelay.electronic.subprocess.run", side_effect=self.fake_cubegen(q, calls)
        ):
            result = finalize_run(folder, q, self.exe)
        self.assertEqual(result["status"], "normal", result["issues"])
        self.assertEqual(len(calls), 3)
        self.assertEqual([c[2] for c in calls], ["FDensity=SCF", "MO=HOMO", "MO=LUMO"])
        self.assertIn("density.cube", result["electronic"]["files"])
        self.assertTrue(result["electronic"]["files"]["density.cube"]["ok"])
        self.assertTrue((folder / "density.cube").is_file())
        self.assertIn("电子结构文件", (folder / "report.md").read_text(encoding="utf8"))
        saved = json.loads((folder / "analysis.json").read_text(encoding="utf8"))
        self.assertEqual(saved["electronic"]["requested"], "density+frontier")
        self.assertTrue((folder / "analysis" / "step-1.orbitals.csv").is_file())
        self.assertIn("HOMO", (folder / "analysis" / "step-1.orbitals.csv").read_text())
        record = json.loads((folder / "execution.json").read_text(encoding="ascii"))
        self.assertEqual(
            set(record["electronic_cube_files"]), {"density.cube", "homo.cube", "lumo.cube"}
        )

    def test_capability_gate_and_cube_delivery_round_trip(self):
        op, node = self.enterContext(local_queue(self.root / "queue.sqlite"))
        q = water("sp", cubes="density+frontier")
        body = Submission(job=q)
        op.request("/jobs", body)
        old = Claim(engine="gaussian-v1", worker="old", attempt=uid())
        self.assertIsNone(node.request("/claim", old))
        self.assertEqual(op.request("/jobs/" + body.id)["state"], "queued")
        assignment = self.root / "assignment"
        self.assertEqual(claim_job(node, assignment, "win"), body.id)
        run = assignment / "run"
        (run / "job.log").write_text(synthetic(q), encoding="latin1")
        (run / "job.fchk").write_bytes(b"fchk")
        (run / "execution.json").write_text(
            json.dumps({"process": "exited", "returncode": 0}), encoding="ascii"
        )
        calls = []
        with patch(
            "molrelay.electronic.subprocess.run", side_effect=self.fake_cubegen(q, calls)
        ):
            finalize_run(run, q, self.exe)
        deliver(node, assignment)
        info = op.request("/jobs/" + body.id)
        self.assertEqual((info["state"], info["scientific_status"]), ("succeeded", "normal"))
        result = op.request("/jobs/" + body.id + "/result")
        summary = json.loads(result["files"]["summary.json"]["text"])
        self.assertEqual(summary["electronic"]["requested"], "density+frontier")
        self.assertEqual(
            set(summary["artifacts"]),
            {
                "job.log",
                "job.fchk",
                "density.cube",
                "homo.cube",
                "lumo.cube",
            },
        )
        out = self.root / "download"
        review = download_result(op, body.id, out)
        self.assertEqual(review["status"], "normal")
        self.assertEqual(review["electronic"]["requested"], "density+frontier")
        self.assertTrue((out / "density.cube").is_file())
        self.assertTrue((out / "electronic.json").is_file())
        saved = json.loads((out / "analysis" / "analysis.json").read_text(encoding="utf8"))
        self.assertIn("electronic", saved)
        self.assertIn(
            "电子结构文件", (out / "analysis" / "report.md").read_text(encoding="utf8")
        )

    def test_empty_capabilities_are_omitted_for_old_workers(self):
        from molrelay.contracts import Ticket

        old = Claim(engine="gaussian-v1", worker="win", attempt=uid())
        self.assertNotIn("capabilities", old.model_dump())
        self.assertNotIn("capabilities", old.model_dump_json())
        new = old.model_copy(update={"capabilities": ["electronic-v1"]})
        self.assertIn("capabilities", new.model_dump_json())
        ticket = Ticket(
            engine="gaussian-v1",
            worker="win",
            attempt=uid(),
            id=uid(),
            job=water("sp"),
        )
        self.assertNotIn("capabilities", ticket.model_dump_json())
        self.assertNotIn("capabilities", ticket.model_dump())

    def test_old_pending_claim_is_upgraded_for_cube_work(self):
        op, node = self.enterContext(local_queue(self.root / "old.sqlite"))
        q = water("sp", cubes="density")
        body = Submission(job=q)
        op.request("/jobs", body)
        folder = self.root / "old-claim"
        folder.mkdir()
        (folder / "assignment.json").write_text(
            Claim(engine="gaussian-v1", worker="win", attempt=uid()).model_dump_json()
        )
        self.assertEqual(claim_job(node, folder, "win"), body.id)
        upgraded = json.loads((folder / "assignment.json").read_text())
        self.assertIn("electronic-v1", upgraded["capabilities"])

    def test_exact_validated_cube_deck_is_qualified(self):
        from molrelay.templates import preflight

        qualified = self.q.model_copy(update={"task": "sp", "cubes": "density+frontier"})
        self.assertIn("实机核对通过", preflight(qualified, "xyz")["level"])
        other = self.q.model_copy(update={"task": "sp", "cubes": "density"})
        self.assertEqual(preflight(other, "xyz")["level"], "可预览")

    def test_cube_request_rejects_unknown_mode(self):
        with self.assertRaises(ValueError):
            Quantum.model_validate({**self.q.model_dump(), "cubes": "esp"})
        self.assertEqual(self.q.cubes, "none")
        self.assertNotEqual(deck(self.q), deck(self.q.model_copy(update={"cubes": "density"})))


if __name__ == "__main__":
    unittest.main()
