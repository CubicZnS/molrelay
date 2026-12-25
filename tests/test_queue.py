import json
import secrets
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from molrelay.client import Client, Rejected, export
from molrelay.contracts import (
    Claim,
    Delivery,
    Recovery,
    RecoveryAll,
    Result,
    Strict,
    Submission,
    plan,
    uid,
)
from molrelay.local import local_queue
from molrelay.worker import cycle


class TestQueue(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "queue.sqlite"
        self.op, self.node = self.enterContext(local_queue(self.db))
        self.body = Submission(job=plan("ethanol", 4))
        self.url = "/jobs/" + self.body.id
        self.op.request("/jobs", self.body)

    def test_roles(self):
        for api, path, body in [
            (self.node, "/jobs", None),
            (self.op, "/claim", Claim(worker="x", attempt=uid())),
            (
                Client(f"http://127.0.0.1:{self.op.port}", secrets.token_urlsafe(32)),
                "/jobs",
                None,
            ),
        ]:
            with self.assertRaises(Rejected) as ctx:
                api.request(path, body)
            self.assertEqual(ctx.exception.status, 401)
        for host in ("http://example.org", "http://localhost.example", "https://u@host"):
            with self.assertRaises(ValueError):
                Client(host, "")

    def test_private_https_client_allows_slow_chunk_transfers(self):
        self.assertEqual(Client("http://127.0.0.1:1", "unused").timeout, 120)

    def test_idempotence_concurrency_and_fencing(self):
        self.op.request("/jobs", self.body)
        self.assertEqual(len(self.op.request("/jobs")), 1)
        with self.assertRaises(Rejected):
            self.op.request("/jobs", Submission(id=self.body.id, job=plan("butane")))
        claims = [Claim(worker=f"win{i}", attempt=uid()) for i in range(5)]
        with ThreadPoolExecutor(5) as pool:
            tickets = list(pool.map(lambda c: self.node.request("/claim", c), claims))
        self.assertEqual(sum(bool(t) for t in tickets), 1)
        winner = next(i for i, t in enumerate(tickets) if t)
        claim = claims[winner]
        self.assertEqual(self.node.request("/claim", claim), tickets[winner])
        with self.assertRaises(Rejected):
            self.node.request(self.url + "/heartbeat", claims[winner - 1])
        db = sqlite3.connect(self.db)
        with db:
            db.execute("UPDATE jobs SET updated=0")
        db.close()
        self.assertTrue(self.op.request(self.url)["stale"])
        self.assertIsNone(self.node.request("/claim", claims[winner - 1]))
        self.node.request(self.url + "/heartbeat", claim)
        self.assertFalse(self.op.request(self.url)["stale"])
        self.op.request(self.url + "/cancel", Strict())
        self.assertEqual(
            self.node.request(self.url + "/heartbeat", claim)["state"], "cancelled"
        )
        delivery = Delivery(**claim.model_dump(), result=Result(error="timeout"))
        with self.assertRaises(Rejected):
            self.node.request(self.url + "/finish", delivery)

    def test_lost_ack_and_restart(self):
        request = self.node.request

        def lose_response(path, body):
            response = request(path, body)
            if path.endswith("/finish"):
                raise ConnectionResetError
            return response

        with (
            patch.object(self.node, "request", side_effect=lose_response),
            self.assertRaises(ConnectionResetError),
        ):
            cycle(self.node, self.root, "win")
        self.assertTrue((self.root / "pending.json").is_file())
        with patch("molrelay.worker.execute", side_effect=AssertionError("duplicated")):
            self.assertEqual(cycle(self.node, self.root, "win"), "succeeded")
        self.assertFalse((self.root / "pending.json").exists())
        result = Result.model_validate(self.op.request(self.url + "/result"))
        target = self.root / "output"
        export(result, target)
        with self.assertRaises(FileExistsError):
            export(result, target)
        self.assertEqual(json.loads((target / "summary.json").read_bytes())["formula"], "C2H6O")
        self.assertIsNone(cycle(self.node, self.root, "win"))

    def test_persisted_queue_after_restart(self):
        db = self.root / "second.sqlite"
        with local_queue(db) as (op, _):
            op.request("/jobs", self.body)
        with local_queue(db) as (op, node):
            self.assertEqual(op.request(self.url)["state"], "queued")
            self.assertEqual(cycle(node, self.root, "win"), "succeeded")
            self.assertEqual(op.request(self.url)["state"], "succeeded")

    def test_offline_before_upload(self):
        request = self.node.request

        def offline(path, body):
            if path.endswith("/finish"):
                raise TimeoutError
            return request(path, body)

        with (
            patch.object(self.node, "request", side_effect=offline),
            self.assertRaises(TimeoutError),
        ):
            cycle(self.node, self.root, "win")
        self.assertEqual(self.op.request(self.url)["state"], "running")
        with patch("molrelay.worker.execute", side_effect=AssertionError("duplicated")):
            self.assertEqual(cycle(self.node, self.root, "win"), "succeeded")

    def test_crash_after_claim_and_after_journal(self):
        request = self.node.request

        def lost(path, body):
            request(path, body)
            raise TimeoutError

        with (
            patch.object(self.node, "request", side_effect=lost),
            self.assertRaises(TimeoutError),
        ):
            cycle(self.node, self.root, "win")
        with (
            patch("molrelay.worker.execute", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            cycle(self.node, self.root, "win")
        self.assertEqual(cycle(self.node, self.root, "win"), "failed")
        self.assertEqual(self.op.request(self.url)["error"], "interrupted")

    def test_node_presence_and_idle(self):
        self.assertEqual(self.op.request("/nodes"), [])
        self.op.request(self.url + "/cancel", Strict())
        self.assertIsNone(cycle(self.node, self.root, "worker_01"))
        node = self.op.request("/nodes")[0]
        self.assertEqual(node["name"], "worker_01")
        self.assertEqual(node["running"], [])
        self.assertTrue(node["seen_within_60s"])
        with self.assertRaises(Rejected):
            self.node.request("/nodes")

    def test_wrong_result(self):
        from molrelay.chemistry import screen

        claim = Claim(worker="node", attempt=uid())
        self.node.request("/claim", claim)
        payload = Delivery(**claim.model_dump(), result=screen(plan("butane", 2)))
        with self.assertRaises(Rejected) as ctx:
            self.node.request(self.url + "/finish", payload)
        self.assertEqual(ctx.exception.status, 422)
        self.assertEqual(self.op.request(self.url)["state"], "running")

    def test_timeout(self):
        from molrelay.contracts import Ticket
        from molrelay.worker import execute, save

        ticket = Ticket.model_validate(
            self.node.request("/claim", Claim(worker="win", attempt=uid()))
        )
        save(self.root / "ticket.json", ticket)
        self.assertEqual(execute(self.node, ticket, self.root, 0).error, "timeout")

    def test_recover_fails_unfinished_job_and_requeues_identical_work(self):
        claim = Claim(worker="win", attempt=uid())
        self.assertEqual(self.node.request("/claim", claim)["id"], self.body.id)
        reply = self.op.request(self.url + "/recover", Recovery())
        self.assertEqual(reply["old"], self.body.id)
        self.assertEqual(reply["state"], "queued")
        self.assertIsNone(reply["batch"])
        new_id = reply["id"]
        self.assertEqual(len(new_id), 32)
        self.assertNotEqual(new_id, self.body.id)
        old = self.op.request(self.url)
        self.assertEqual(old["state"], "failed")
        self.assertEqual(old["error"], "recovered")
        self.assertIsNone(old["recovered_from"])
        new = self.op.request("/jobs/" + new_id)
        self.assertEqual(new["state"], "queued")
        self.assertEqual(new["recovered_from"], self.body.id)
        self.assertIsNone(new["batch"])
        self.assertEqual(new["job"], old["job"])
        self.assertEqual(self.node.request(self.url + "/heartbeat", claim)["state"], "failed")
        self.assertEqual(self.op.request(self.url + "/recover", Recovery()), reply)
        self.assertEqual(len(self.op.request("/jobs")), 2)
        ticket = self.node.request("/claim", Claim(worker="win", attempt=uid()))
        self.assertEqual(ticket["id"], new_id)
        self.assertEqual(ticket["job"], new["job"])

    def test_completed_job_cannot_be_recovered(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE jobs SET state='succeeded' WHERE id=?", (self.body.id,))
        with self.assertRaises(Rejected) as caught:
            self.op.request(self.url + "/recover", Recovery())
        self.assertEqual(caught.exception.status, 409)

    def test_recover_all_selects_stale_running_and_interrupted_only(self):
        self.assertEqual(
            self.op.request("/recover-all", RecoveryAll()), {"count": 0, "recovered": []}
        )
        claim = Claim(worker="win", attempt=uid())
        self.node.request("/claim", claim)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE jobs SET updated=0 WHERE id=?", (self.body.id,))
        reply = self.op.request("/recover-all", RecoveryAll())
        self.assertEqual(reply["count"], 1)
        self.assertEqual(reply["recovered"][0]["old"], self.body.id)
        self.assertEqual(self.op.request(self.url)["state"], "failed")
        self.assertEqual(self.op.request("/recover-all", RecoveryAll())["count"], 0)

    def test_recover_all_recovers_interrupted_failure(self):
        claim = Claim(worker="win", attempt=uid())
        self.node.request("/claim", claim)
        self.node.request(
            self.url + "/finish",
            Delivery(**claim.model_dump(), result=Result(error="interrupted")),
        )
        self.assertEqual(self.op.request(self.url)["error"], "interrupted")
        reply = self.op.request("/recover-all", RecoveryAll())
        self.assertEqual(reply["count"], 1)
        self.assertEqual(self.op.request(self.url)["state"], "failed")
        self.assertEqual(self.op.request("/recover-all", RecoveryAll())["count"], 0)

    def test_cancel_removes_uploaded_chunks_and_result(self):
        claim = Claim(worker="win", attempt=uid())
        self.node.request("/claim", claim)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(
                "INSERT INTO chunks VALUES(?,?,?,?,?,?)",
                (self.body.id, "job.log", 0, 4, "0" * 64, b"data"),
            )
        reply = self.op.request(self.url + "/cancel", Strict())
        self.assertEqual(reply["state"], "cancelled")
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM chunks").fetchone()[0], 0)
