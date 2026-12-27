import inspect
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from molrelay.contracts import Claim, Submission, plan, uid
from molrelay.deck import Quantum, deck
from molrelay.gworker import cycle
from molrelay.local import local_queue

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
 Optimization completed.
 Frequencies -- 1000 2000 3000
 IR Inten    -- 1 2 3
 Temperature 298.15 Kelvin. Pressure 1.000 Atm.
 Zero-point correction= 0.021
 Sum of electronic and thermal Enthalpies= -75.8
 Sum of electronic and thermal Free Energies= -75.9
 Normal termination of Gaussian 16
"""


class GaussianWorkerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.worker_root = self.root / "worker"
        self.q = Quantum.model_validate_json(SPEC.read_bytes())
        self.op, self.node = self.enterContext(local_queue(self.root / "db" / "queue.sqlite"))
        self.exe = Path(r"D:\G16W\g16.exe")

    def submit(self, job=None):
        body = Submission(job=job or self.q)
        self.op.request("/jobs", body)
        self.url = "/jobs/" + body.id
        return body.id

    def fake_runner(self, run, exe, mode, timeout, heartbeat):
        q = Quantum.model_validate_json((run / "request.json").read_bytes())
        (run / "job.log").write_text(deck(q) + "\n" + FIXTURE, encoding="latin1")
        (run / "job.chk").write_bytes(b"CHK")
        (run / "execution.json").write_text(
            json.dumps({"process": "exited", "returncode": 0, "elapsed_s": 0.1}),
            encoding="ascii",
        )
        return "normal"

    def test_claim_execute_deliver(self):
        job_id = self.submit()
        self.assertEqual(self.op.request("/jobs/" + job_id)["state"], "queued")
        state = cycle(self.node, self.worker_root, "win", self.exe, runner=self.fake_runner)
        self.assertEqual(state, "succeeded")
        info = self.op.request("/jobs/" + job_id)
        self.assertEqual(info["state"], "succeeded")
        self.assertEqual(info["scientific_status"], "normal")
        result = self.op.request("/jobs/" + job_id + "/result")
        self.assertEqual(set(result["files"]), {"summary.json", "job.gjf", "report.md"})
        summary = json.loads(result["files"]["summary.json"]["text"])
        self.assertIn("execution", summary)
        self.assertEqual(summary["job"]["version"], "gaussian-v1")
        self.assertEqual(set(summary["artifacts"]), {"job.log", "job.chk"})
        self.assertIn("MolRelay Gaussian", result["files"]["report.md"]["text"])
        self.assertEqual(self.op.request("/nodes")[0]["engine"], "gaussian-v1")
        # Idle: there is nothing new to claim and the pending attempt is reused.
        self.assertIsNone(
            cycle(self.node, self.worker_root, "win", self.exe, runner=self.fake_runner)
        )

    def test_dual_synthetic_runs_overlap_and_deliver_separately(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        jobs = {self.submit(), self.submit()}
        gate = Barrier(2)
        info = {
            "logical_cpu": 16,
            "total_memory_bytes": 32 * 1024**3,
            "available_bytes": 24 * 1024**3,
            "free_disk_bytes": 40 * 1024**3,
        }

        def synthetic(run, exe, mode, timeout, heartbeat):
            gate.wait(timeout=5)
            self.assertTrue(heartbeat())
            return self.fake_runner(run, exe, mode, timeout, heartbeat)

        def simulate(name):
            root = self.worker_root / name
            state = cycle(self.node, root, name, self.exe, runner=synthetic, dual=True)
            self.assertEqual(state, "succeeded")
            self.assertFalse((root / "pending.json").exists())
            ticket = json.loads(next(root.glob("*/ticket.json")).read_bytes())
            self.assertEqual(ticket["worker"], name)
            self.assertEqual(self.op.request("/jobs/" + ticket["id"])["worker"], name)
            return ticket["id"]

        with (
            patch("molrelay.gworker.resources", return_value=info),
            patch("molrelay.gworker.commit_snapshot", return_value=(48 * 1024**3, None, 0)),
            ThreadPoolExecutor(2) as pool,
        ):
            self.assertEqual(set(pool.map(simulate, ("win01", "win02"))), jobs)

    def test_restart_never_relaunches(self):
        job_id = self.submit()

        def crash(*args):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            cycle(self.node, self.worker_root, "win", self.exe, runner=crash)
        self.assertEqual(self.op.request("/jobs/" + job_id)["state"], "running")

        def forbidden(*args):
            raise AssertionError("a claimed attempt was launched again")

        state = cycle(self.node, self.worker_root, "win", self.exe, runner=forbidden)
        self.assertEqual(state, "failed")
        info = self.op.request("/jobs/" + job_id)
        self.assertEqual((info["state"], info["error"]), ("failed", "interrupted"))

    def test_timeout_becomes_failed_delivery(self):
        job_id = self.submit()

        def slow(*args):
            raise RuntimeError("timeout")

        self.assertEqual(
            cycle(self.node, self.worker_root, "win", self.exe, runner=slow), "failed"
        )
        info = self.op.request("/jobs/" + job_id)
        self.assertEqual((info["state"], info["error"]), ("failed", "timeout"))

        # The next cycle can claim another job instead of staying stuck.
        other = self.submit()
        self.assertEqual(
            cycle(self.node, self.worker_root, "win", self.exe, runner=self.fake_runner),
            "succeeded",
        )
        self.assertEqual(self.op.request("/jobs/" + other)["state"], "succeeded")
        self.assertFalse((self.worker_root / "failures.json").exists())

    def test_repeated_failures_pause_only_this_slot_and_survive_restart(self):
        def fail(*args):
            raise RuntimeError("nonzero_exit")

        for _ in range(3):
            self.submit()
        for _ in range(2):
            self.assertEqual(
                cycle(self.node, self.worker_root, "win01", self.exe, runner=fail), "failed"
            )
        with patch.object(
            self.node, "request", side_effect=AssertionError("claimed while paused")
        ):
            self.assertEqual(cycle(self.node, self.worker_root, "win01", self.exe), "paused")
        self.assertEqual(self.op.request(self.url)["state"], "queued")
        self.assertEqual(
            cycle(self.node, self.root / "other", "other", self.exe, runner=self.fake_runner),
            "succeeded",
        )

    def test_zero_log_crash_pauses_after_lost_finish_ack_and_manual_resume(self):
        def crash(run, *args):
            (run / "execution.json").write_text(
                json.dumps(
                    {"process": "nonzero_exit", "returncode": 3221225477, "log_bytes": 0}
                )
            )
            raise RuntimeError("nonzero_exit")

        request = self.node.request

        def lose_ack(path, body=None):
            reply = request(path, body)
            if path.endswith("/finish"):
                raise TimeoutError
            return reply

        self.submit()
        self.submit()
        with (
            patch.object(self.node, "request", side_effect=lose_ack),
            self.assertRaises(TimeoutError),
        ):
            cycle(self.node, self.worker_root, "win01", self.exe, runner=crash)
        self.assertEqual(cycle(self.node, self.worker_root, "win01", self.exe), "failed")
        self.assertEqual(cycle(self.node, self.worker_root, "win01", self.exe), "paused")
        self.assertEqual(self.op.request(self.url)["state"], "queued")
        (self.worker_root / "failures.json").rename(self.worker_root / "reviewed.json")
        self.assertEqual(
            cycle(self.node, self.worker_root, "win01", self.exe, runner=self.fake_runner),
            "succeeded",
        )

    def test_offline_after_upload_retries_finish_without_rerun(self):
        job_id = self.submit()
        request = self.node.request

        def offline(path, body=None):
            if path.endswith("/finish"):
                raise TimeoutError
            return request(path, body)

        with (
            patch.object(self.node, "request", side_effect=offline),
            self.assertRaises(TimeoutError),
        ):
            cycle(self.node, self.worker_root, "win", self.exe, runner=self.fake_runner)
        self.assertEqual(self.op.request("/jobs/" + job_id)["state"], "running")
        self.assertTrue((self.worker_root / "pending.json").exists())

        def forbidden(*args):
            raise AssertionError("completed attempt was rerun")

        state = cycle(self.node, self.worker_root, "win", self.exe, runner=forbidden)
        self.assertEqual(state, "succeeded")
        self.assertEqual(self.op.request("/jobs/" + job_id)["state"], "succeeded")
        self.assertFalse((self.worker_root / "pending.json").exists())

    def test_does_not_claim_other_engine(self):
        self.submit(plan("ethanol", 2))
        self.assertIsNone(
            cycle(self.node, self.worker_root, "win", self.exe, runner=self.fake_runner)
        )
        self.assertEqual(self.op.request("/jobs")[0]["state"], "queued")

    def test_claim_mismatch_rejected(self):
        claim = Claim(engine="gaussian-v1", worker="win", attempt=uid())
        self.assertIsNone(self.node.request("/claim", claim))

    def test_default_timeout_is_seven_days(self):
        from molrelay.__main__ import parser
        from molrelay.gworker import cycle, work

        self.assertEqual(inspect.signature(cycle).parameters["timeout"].default, 604800)
        self.assertEqual(inspect.signature(work).parameters["timeout"].default, 604800)
        self.assertEqual(parser().parse_args(["worker"]).timeout, 604800)


if __name__ == "__main__":
    unittest.main()
