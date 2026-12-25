"""Read-only Bark completion notification tests."""

import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from molrelay.controller import create_app
from molrelay.notify import (
    BarkError,
    Notification,
    parse_bark_key,
    send_bark,
    terminal_notifications,
    watch_once,
)


def ident(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()[:32]


def science(status: str) -> str:
    text = json.dumps({"analysis": {"status": status}})
    return json.dumps({"files": {"summary.json": {"text": text}}})


class NotifyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "queue.sqlite"
        create_app(self.db, "o" * 24, "w" * 24)
        self.state = self.root / "notify-state.json"
        self.sent: list[Notification] = []

    def deliver(self, note: Notification) -> None:
        self.sent.append(note)

    def add_job(
        self,
        name: str,
        state: str = "queued",
        batch: str | None = None,
        status: str | None = None,
    ) -> str:
        job_id = ident(name)
        result = science(status) if status is not None else None
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(
                "INSERT INTO jobs(id,job,state,created,updated,result,batch,step) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    job_id,
                    json.dumps({"version": "gaussian-v1"}),
                    state,
                    1.0,
                    1.0,
                    result,
                    batch,
                    name if batch else None,
                ),
            )
        return job_id

    def set_terminal(self, job_id: str, state: str, status: str | None = None) -> None:
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(
                "UPDATE jobs SET state=?, result=? WHERE id=?",
                (state, science(status) if status is not None else None, job_id),
            )

    def add_batch(self, name: str, cancelled: int = 0) -> str:
        batch_id = ident(name)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(
                "INSERT INTO batches(id,body,created,updated,cancelled) VALUES (?,?,?,?,?)",
                (batch_id, "{}", 1.0, 1.0, cancelled),
            )
        return batch_id

    def test_terminal_jobs_have_science_aware_wording(self):
        ok = self.add_job("ok", "succeeded", status="normal")
        review = self.add_job("review", "succeeded", status="review")
        failed = self.add_job("failed", "failed")
        cancelled = self.add_job("cancelled", "cancelled")
        self.add_job("still-active", "running")
        notes = {note.key: note for note in terminal_notifications(self.db)}
        self.assertEqual(set(notes), {f"job:{x}" for x in (ok, review, failed, cancelled)})
        self.assertEqual(notes["job:" + ok].title, "MolRelay · 计算完成")
        self.assertIn("通过科学检查", notes["job:" + ok].body)
        self.assertEqual(notes["job:" + review].title, "MolRelay · 已回传，待复核")
        self.assertIn("需复核", notes["job:" + review].body)
        self.assertEqual(notes["job:" + failed].title, "MolRelay · 计算失败")
        self.assertEqual(notes["job:" + cancelled].title, "MolRelay · 任务已取消")

    def test_batches_announce_once_when_the_last_step_ends(self):
        batch = self.add_batch("batch")
        self.add_job("step-a", "succeeded", batch=batch, status="normal")
        step_b = self.add_job("step-b", "running", batch=batch)
        self.assertEqual(terminal_notifications(self.db), [])
        self.set_terminal(step_b, "succeeded", "review")
        notes = terminal_notifications(self.db)
        self.assertEqual([note.key for note in notes], ["batch:" + batch])
        self.assertEqual(notes[0].state, "incomplete")
        self.assertEqual(notes[0].title, "MolRelay · 批次已结束")
        self.assertIn("通过 1", notes[0].body)
        self.assertIn("待复核 1", notes[0].body)

    def test_complete_and_cancelled_batches(self):
        complete = self.add_batch("complete")
        self.add_job("c1", "succeeded", batch=complete, status="normal")
        cancelled = self.add_batch("cancelled", cancelled=1)
        self.add_job("c2", "cancelled", batch=cancelled)
        notes = {note.key: note for note in terminal_notifications(self.db)}
        self.assertEqual(notes["batch:" + complete].state, "complete")
        self.assertEqual(notes["batch:" + complete].title, "MolRelay · 批次完成")
        self.assertEqual(notes["batch:" + cancelled].state, "cancelled")
        self.assertEqual(notes["batch:" + cancelled].title, "MolRelay · 批次已取消")

    def test_first_run_records_existing_terminal_items_without_sending(self):
        old_ok = self.add_job("old-ok", "succeeded", status="normal")
        self.add_job("old-failed", "failed")
        batch = self.add_batch("old-batch")
        self.add_job("old-step", "succeeded", batch=batch, status="normal")
        active = self.add_job("active", "queued")
        result = watch_once(self.db, self.state, self.deliver)
        self.assertEqual(result["baseline"], 3)
        self.assertEqual(self.sent, [])
        seen = json.loads(self.state.read_text(encoding="utf-8"))["seen"]
        self.assertIn("job:" + old_ok, seen)
        self.assertIn("batch:" + batch, seen)
        self.assertNotIn("job:" + active, seen)
        again = watch_once(self.db, self.state, self.deliver)
        self.assertEqual(again["sent"], [])
        self.assertEqual(self.sent, [])

    def test_new_terminal_reported_once_and_survives_restart(self):
        job = self.add_job("new", "running")
        first = watch_once(self.db, self.state, self.deliver)
        self.assertEqual(first["baseline"], 0)
        self.set_terminal(job, "succeeded", "normal")
        second = watch_once(self.db, self.state, self.deliver)
        self.assertEqual(second["sent"], ["job:" + job])
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0].title, "MolRelay · 计算完成")
        third = watch_once(self.db, self.state, self.deliver)
        self.assertEqual(third["sent"], [])
        self.assertEqual(len(self.sent), 1)

    def test_failed_delivery_is_retried_and_not_marked_seen(self):
        watch_once(self.db, self.state, self.deliver)
        job = self.add_job("retry", "failed")

        def unavailable(note: Notification) -> None:
            raise BarkError("offline")

        with self.assertLogs("molrelay.notify", level="WARNING") as captured:
            first = watch_once(self.db, self.state, unavailable)
        self.assertIn("Bark delivery failed", "\n".join(captured.output))
        self.assertEqual(first["failed"], ["job:" + job])
        seen = json.loads(self.state.read_text(encoding="utf-8"))["seen"]
        self.assertNotIn("job:" + job, seen)
        second = watch_once(self.db, self.state, self.deliver)
        self.assertEqual(second["sent"], ["job:" + job])
        self.assertEqual(len(self.sent), 1)

    def test_parse_bark_key(self):
        self.assertEqual(parse_bark_key(" abc123 "), "abc123")
        self.assertEqual(
            parse_bark_key("https://api.day.app/abc123/%E6%B5%8B%E8%AF%95"), "abc123"
        )
        for bad in ("https://example.com/abc123", "abc/def", "  "):
            with self.assertRaises(ValueError):
                parse_bark_key(bad)

    def test_send_bark_posts_json_to_push(self):
        note = Notification("job:" + "a" * 32, "succeeded", "Title", "Body")

        class Response:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, limit: int) -> bytes:
                return b'{"code":200,"message":"success"}'

        with patch("molrelay.notify.request.urlopen", return_value=Response()) as opener:
            send_bark("device-key", note)
        http_request = opener.call_args.args[0]
        self.assertEqual(http_request.full_url, "https://api.day.app/push")
        self.assertEqual(http_request.get_method(), "POST")
        payload = json.loads(http_request.data)
        self.assertEqual(payload["device_key"], "device-key")
        self.assertEqual(payload["title"], "Title")
        self.assertEqual(payload["body"], "Body")
        self.assertEqual(payload["group"], "MolRelay")
        self.assertEqual(payload["level"], "timeSensitive")
        self.assertEqual(payload["id"], "molrelay-job-" + "a" * 32)

    def test_send_bark_rejects_unsuccessful_response(self):
        class Response:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, limit: int) -> bytes:
                return b'{"code":400,"message":"bad key"}'

        note = Notification("job:test", "failed", "Title", "Body")
        with (
            patch("molrelay.notify.request.urlopen", return_value=Response()),
            self.assertRaises(BarkError),
        ):
            send_bark("device-key", note)


if __name__ == "__main__":
    unittest.main()
