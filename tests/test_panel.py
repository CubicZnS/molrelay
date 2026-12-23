"""Synthetic telemetry and a temporary, real MolRelay controller."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from molrelay.contracts import Claim, Submission, uid
from molrelay.deck import Quantum
from molrelay.local import local_queue
from panel.mini import queue
from panel.snapshot import Mini, Windows, merge
from panel.windows import inspect_worker


class PanelTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "queue.sqlite"
        self.op, self.worker = self.enterContext(local_queue(self.db))
        self.body = Submission(
            job=Quantum.model_validate_json(Path("examples/quantum/water.json").read_bytes())
        )
        self.op.request("/jobs", self.body)
        self.claim = Claim(worker="win01", attempt=uid(), engine="gaussian-v1")

    def snapshot(self, windows=None):
        mini = Mini.model_validate({"api": True, **queue(self.db)})
        return merge(mini, windows)["mini"]["jobs"][0]

    def test_queue_read_only_and_expiry(self):
        self.assertEqual(self.snapshot()["state"], "queued")
        self.worker.request("/claim", self.claim)
        claimed = self.snapshot()
        self.assertEqual(claimed["state"], "claimed")
        self.assertEqual(claimed["name"], "H2O · Opt+Freq")
        self.assertNotIn("attempt", claimed)
        self.assertNotIn("atoms", claimed)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE jobs SET updated=0")
        self.assertEqual(self.snapshot()["state"], "stale")
        self.assertEqual(self.op.request("/jobs/" + self.body.id)["state"], "running")
        with self.assertRaises(sqlite3.OperationalError):
            queue(self.root / "missing.sqlite")
        self.assertFalse((self.root / "missing.sqlite").exists())

    def test_verified_process_and_delivery(self):
        ticket = self.worker.request("/claim", self.claim)
        node = self.root / "win01"
        run = node / self.claim.attempt / "run"
        run.mkdir(parents=True)
        (node / "pending.json").write_text(self.claim.model_dump_json())
        self.assertFalse(inspect_worker(self.root))
        (run.parent / "ticket.json").write_text(json.dumps(ticket))
        now = datetime.now(UTC)
        (run / "started.json").write_text(
            json.dumps({"pid": 42, "started_at": now.isoformat()})
        )
        (run / "progress.jsonl").write_text('{"phase":"scf","scf_cycle":7}\n{"unfinished"')
        with patch("panel.windows.psutil.Process") as proc:
            process = proc.return_value
            process.name.return_value = "G16.exe"
            process.create_time.return_value = now.timestamp() - 600
            process.cwd.return_value = str(run)
            self.assertFalse(inspect_worker(self.root))
            process.create_time.return_value = now.timestamp()
            live = Windows.model_validate({"attempts": inspect_worker(self.root)})
            job = self.snapshot(live)
            self.assertEqual((job["state"], job["phase"], job["cycle"]), ("running", "scf", 7))
            live.attempts[0].attempt = uid()
            self.assertEqual(self.snapshot(live)["state"], "claimed")
            process.cwd.return_value = str(self.root)
            self.assertFalse(inspect_worker(self.root))
        (run / "execution.json").write_text('{"elapsed_s": 9.6}')
        done = Windows.model_validate({"attempts": inspect_worker(self.root)})
        self.assertEqual(self.snapshot(done)["state"], "returning")
        self.assertIsNone(merge(None, done)["mini"])

    def test_old_active_jobs_are_never_hidden(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            for i in range(51):
                db.execute(
                    "INSERT INTO jobs(id, job, state, created, updated) VALUES(?,?,?,?,?)",
                    (uid(), self.body.job.model_dump_json(), "cancelled", i, i),
                )
        snapshot = queue(self.db)
        self.assertTrue(snapshot["truncated"])
        self.assertEqual(len(snapshot["jobs"]), 51)
        self.assertEqual(snapshot["jobs"][0]["id"], self.body.id)
