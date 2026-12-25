"""Synthetic process fixtures. Public vendor outputs are checked by validation/check.py."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from molrelay.__main__ import collect
from molrelay.client import Rejected, download_result
from molrelay.contracts import Claim, Strict, Submission, uid
from molrelay.deck import TASKS, Quantum, deck
from molrelay.glog import analyze, parse
from molrelay.local import local_queue
from molrelay.quantum import claim_job, deliver, finalize_run, monitor, prepare
from molrelay.transfer import CHUNK

SPEC = Path("examples/quantum/water.json")
FIXTURE = """ Charge = 0 Multiplicity = 1
 Standard orientation:
 ---
 title
 title
 ---
 1 8 0 0 0 0
 2 1 0 0 0 1
 3 1 0 0 1 0
 ---
 SCF Done: E(RB3LYP) = -7.6D+01 A.U.
 Alpha  occ. eigenvalues -- -20.5 -1.5 -1.1 -0.8 -0.5
 Alpha virt. eigenvalues -- 0.10 0.2
 Optimization completed.
 Frequencies -- 1000 2000 3000
 IR Inten    -- 1 2 3
 Temperature 298.15 Kelvin. Pressure 1.000 Atm.
 Zero-point correction= 0.021
 Sum of electronic and thermal Enthalpies= -75.8
 Sum of electronic and thermal Free Energies= -75.9
 Normal termination of Gaussian 16
"""


class QuantumTest(unittest.TestCase):
    def setUp(self):
        self.q = Quantum.model_validate_json(SPEC.read_bytes())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run_dir = self.root / "assignment"

    def test_templates(self):
        for task in TASKS:
            body = json.loads(SPEC.read_text())
            body.update(task=task, solvent="Water", npa=True)
            if task == "refine":
                body["final_basis"] = "Def2TZVP"
            gjf = deck(Quantum.model_validate(body))
            self.assertIn("SCRF=(SMD,Solvent=Water)", gjf)
            self.assertIn(TASKS[task], gjf)
            self.assertEqual("--Link1--" in gjf, task == "refine")
            self.assertTrue(gjf.endswith("\n\n"))

    def test_invalid(self):
        for extra in [
            {"cores": 0},
            {"memory_gb": 120},
            {"multiplicity": 2},
            {"method": "HF\n%chk=C:"},
            {"atoms": [["H", 0, 0, 0], ["H", 0, 0, 0]]},
            {"command": "shell"},
            {"task": "refine"},
        ]:
            with self.assertRaises(ValueError):
                Quantum.model_validate({**self.q.model_dump(), **extra})

    def test_log(self):
        self.assertEqual(parse(FIXTURE, "minimum")["status"], "normal")
        self.assertEqual(parse(FIXTURE, "ts")["status"], "review")
        self.assertEqual(parse(FIXTURE.replace("1000", "-1000"), "ts")["status"], "normal")
        self.assertEqual(parse(FIXTURE + " Entering Link 1")["status"], "incomplete")
        self.assertEqual(
            parse(FIXTURE + " Convergence failure\n Error termination via Lnk1e")["status"],
            "error",
        )
        self.assertEqual(
            parse("Convergence failure\n Error termination via Lnk1e")["sections"][0][
                "diagnosis"
            ],
            "scf",
        )
        log = self.root / "test.log"
        log.write_bytes(FIXTURE.encode())
        d = analyze(log, self.root / "out")
        self.assertAlmostEqual(d["sections"][0]["alpha_frontier"]["gap_eV"], 16.32683, places=4)
        self.assertTrue((self.root / "out" / "step-1.ir.csv").exists())

    def test_modes(self):
        for mode in ("files", "stdio"):
            folder = self.root / mode
            prepare(self.q, folder)
            script = self.root / "fake.py"
            script.write_text(
                "import sys,pathlib\ns="
                + repr(FIXTURE)
                + "\nif len(sys.argv)>1: pathlib.Path(sys.argv[2]).write_text(s)\nelse: print(s)\n",
                encoding="ascii",
            )
            result = monitor(folder, [sys.executable, str(script)], mode, 15)
            self.assertEqual(result["process"], "exited")
            self.assertEqual(result["scf_events"], 1)
            self.assertIn("Normal termination", (folder / "job.log").read_text())

    def test_cancel_timeout_exit(self):
        for state, seconds, code in [
            ("cancelled", 5, "import time;time.sleep(10)"),
            ("timeout", 0, "import time;time.sleep(10)"),
            ("nonzero_exit", 10, "raise SystemExit(2)"),
        ]:
            folder = self.root / state
            prepare(self.q, folder)
            result = monitor(
                folder,
                [sys.executable, "-c", code],
                "stdio",
                seconds,
                lambda state=state: state != "cancelled",
            )
            self.assertEqual(result["process"], state)

    def setup_queue(self):
        op, node = self.enterContext(local_queue(self.root / "db"))
        s = Submission(job=self.q)
        op.request("/jobs", s)
        self.assertIsNone(node.request("/claim", Claim(worker="mm", attempt=uid())))
        self.assertEqual(claim_job(node, self.run_dir, "win"), s.id)
        folder = self.run_dir / "run"
        (folder / "job.log").write_bytes(
            (deck(self.q).splitlines()[5] + "\n" + FIXTURE).encode()
        )
        return op, node, "/jobs/" + s.id, folder

    def test_resume(self):
        op, node, url, folder = self.setup_queue()
        chk = b"X" * (CHUNK + 7)
        (folder / "job.chk").write_bytes(chk)
        (folder / "job.fchk").write_bytes(b"FCHK")
        request = node.request

        def lost(path, body):
            data = request(path, body)
            if path.endswith("/parts") and body.name == "job.chk":
                raise TimeoutError
            return data

        with patch.object(node, "request", side_effect=lost), self.assertRaises(TimeoutError):
            deliver(node, self.run_dir)
        with self.assertRaises(Rejected):
            op.request(url + "/parts/job.chk/0")
        with patch.object(node, "request", wraps=request) as calls:
            deliver(node, self.run_dir)
            self.assertEqual(
                [a.args[1].index for a in calls.call_args_list if a.args[0].endswith("/parts")],
                [1, 0],
            )
        deliver(node, self.run_dir)
        with patch("molrelay.__main__.show"):
            collect(op, url.split("/")[-1], self.root / "output")
        self.assertEqual((self.root / "output" / "job.chk").read_bytes(), chk)
        self.assertEqual((self.root / "output" / "job.fchk").read_bytes(), b"FCHK")

    def test_download_reports_monotonic_progress(self):
        op, node, url, folder = self.setup_queue()
        job = url.rsplit("/", 1)[1]
        (folder / "job.chk").write_bytes(b"X" * (CHUNK + 7))
        (folder / "job.fchk").write_bytes(b"FCHK")
        deliver(node, self.run_dir)
        seen = []
        destination = self.root / "progress-download"
        download_result(
            op,
            job,
            destination,
            progress=lambda done, total, name: seen.append((done, total, name)),
        )
        total = sum(
            (folder / name).stat().st_size for name in ("job.log", "job.chk", "job.fchk")
        )
        self.assertTrue(seen)
        self.assertEqual([item[1] for item in seen], [total] * len(seen))
        self.assertEqual(seen[-1][0], total)
        self.assertTrue(all(seen[i][0] <= seen[i + 1][0] for i in range(len(seen) - 1)))
        self.assertEqual({item[2] for item in seen}, {"job.log", "job.chk", "job.fchk"})
        self.assertTrue((destination / "analysis/report.md").is_file())

    def test_cancelled_delivery(self):
        op, node, url, _folder = self.setup_queue()
        op.request(url + "/cancel", Strict())
        with self.assertRaises(Rejected):
            deliver(node, self.run_dir)

    def test_reject_wrong_log(self):
        op, node, url, folder = self.setup_queue()
        (folder / "job.log").write_bytes(FIXTURE.encode())
        with self.assertRaises(ValueError):
            deliver(node, self.run_dir)
        self.assertEqual(op.request(url)["state"], "running")

    def test_geometry_sources(self):
        from molrelay.structure import from_smiles, from_xyz

        q = from_smiles("CCO", {"solvent": "Water"})
        self.assertEqual(len(q.atoms), 9)
        self.assertIn("SCRF=(SMD,Solvent=Water)", deck(q))
        with self.assertRaises(ValueError):
            from_smiles("[NH4+]", {})
        path = self.root / "water.xyz"
        path.write_text("3\nH2O\nO 0 0 0\nH 0 0 1\nH 0 1 0\n")
        self.assertEqual(len(from_xyz(path, {}).atoms), 3)
        path.write_text("1\ninvalid\nO 0 0 0\nH 0 0 1\n")
        with self.assertRaises(ValueError):
            from_xyz(path, {})

    def test_fragment_and_multilayer(self):
        fragment = "Mulliken charges:\n1 O -0.1\nSum of charges\nFragment guess: doing MCBS calculation for fragment 1\nMulliken charges:\n1 O 0.0\nSum of charges\n"
        result = parse(fragment + "ONIOM: grid\n" + FIXTURE)
        self.assertEqual(result["sections"][0]["mulliken_e"], [-0.1])
        self.assertEqual(result["status"], "review")

    def test_scientific_failure_is_visible(self):
        op, node, url, folder = self.setup_queue()
        with (folder / "job.log").open("ab") as f:
            f.write(b"Convergence failure\n Error termination via Lnk1e\n")
        deliver(node, self.run_dir)
        self.assertEqual(op.request(url)["scientific_status"], "error")
        self.assertEqual(op.request("/jobs")[0]["scientific_status"], "error")

    def test_plots_and_geometry(self):
        import xml.etree.ElementTree as ET

        log = self.root / "run.log"
        log.write_text("SCF Done: E(RB3LYP) = -75.0 A.U.\n" + FIXTURE)
        analyze(log, self.root / "result")
        for kind in ("ir", "scf"):
            self.assertTrue(
                ET.parse(self.root / "result" / f"step-1.{kind}.svg")
                .getroot()
                .tag.endswith("svg")
            )
        self.assertTrue((self.root / "result" / "step-1.xyz").read_text().startswith("3\n"))
        self.assertEqual(
            parse(FIXTURE.replace("1000 2000 3000", "1000 2000 3000 4000"), "minimum")[
                "status"
            ],
            "review",
        )

    def test_requested_method_and_modes(self):
        from molrelay.quantum import assess

        self.assertEqual(assess(self.q, deck(self.q) + FIXTURE)["status"], "normal")
        self.assertEqual(assess(self.q, " # HF/STO-3G\n" + FIXTURE)["status"], "review")

    def test_failure_classification(self):
        for code, marker in [
            ("disk", "disk full"),
            ("memory", "out of memory"),
            ("input", "QPErr"),
            ("checkpoint", "checkpoint file not found"),
            ("optimization", "Optimization stopped."),
        ]:
            record = parse(marker + "\n Error termination via Lnk1e")
            self.assertEqual(record["sections"][0]["diagnosis"], code)

    def test_monitor_progress_and_evidence(self):
        folder = self.root / "progress-monitor"
        prepare(self.q, folder)
        script = self.root / "fake_progress.py"
        script.write_text(
            "import sys,pathlib\ns="
            + repr(FIXTURE)
            + "\npathlib.Path(sys.argv[2]).write_text(s)\n",
            encoding="ascii",
        )
        result = monitor(folder, [sys.executable, str(script)], "files", 15)
        self.assertEqual(result["process"], "exited")
        self.assertGreater(result["pid"], 0)
        self.assertIn("started_at", result)
        self.assertEqual(result["last_progress"]["normal_terminations"], 1)
        lines = (folder / "progress.jsonl").read_text().splitlines()
        self.assertTrue(lines)
        self.assertEqual(json.loads(lines[-1])["phase"], "finished")
        self.assertEqual(result["timeout_s"], 15)
        self.assertEqual(json.loads((folder / "started.json").read_bytes())["timeout_s"], 15)

    def test_finalize_run_writes_analysis_and_geometry(self):
        folder = self.root / "finalize"
        prepare(self.q, folder)
        (folder / "job.log").write_text(deck(self.q) + FIXTURE, encoding="latin1")
        (folder / "execution.json").write_text(
            json.dumps({"process": "exited", "returncode": 0}), encoding="ascii"
        )
        result = finalize_run(folder, self.q, self.root / "G16W" / "g16.exe")
        self.assertEqual(result["status"], "normal")
        self.assertTrue((folder / "analysis.json").is_file())
        self.assertTrue((folder / "report.md").is_file())
        xyz = (folder / "optimized.xyz").read_text(encoding="ascii")
        self.assertEqual(xyz.splitlines()[0], "3")
