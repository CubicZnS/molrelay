"""Synthetic-only fixtures for read-only Gaussian evidence retrieval."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from molrelay import evidence_files as files
from molrelay import (
    explain,
    local_results,
    operator_ui,
)
from molrelay import log_tools as tools

JOB = "a" * 32
STEP = {"key": "calc", "job_id": JOB, "state": "succeeded", "task": "td"}
DIGEST = {"steps": [STEP, {"key": "bad", "state": "failed", "job_id": "b" * 32}]}
LOG = b"Header\nExcited State   1:  test\n  1 -> 2  0.4\nEnd\n"
HASH = hashlib.sha256(LOG).hexdigest()


def completion(name=None, args=None):
    msg = {"role": "assistant", "content": "DONE"}
    if name:
        msg["tool_calls"] = [
            {
                "type": "function",
                "id": "mock",
                "function": {"name": name, "arguments": json.dumps(args)},
            }
        ]
    return json.dumps({"choices": [{"message": msg}], "usage": {"total_tokens": 3}}).encode()


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(local_results, "_root", return_value=root))
        self.enterContext(patch.object(local_results, "local_path", return_value=None))
        self.session = tools.Session(DIGEST, None)

    def test_target_and_path_boundaries(self):
        with patch.object(files, "fetch") as fetch:
            for name, args in [
                ("read_log", {"step": "bad", "start": 1}),
                ("read_log", {"step": "other", "start": 1}),
                ("read_log", {"step": "calc", "start": 1, "file": "../job.log"}),
                ("shell", {}),
            ]:
                self.assertIn("error", self.session.execute(name, json.dumps(args)))
            with self.assertRaises(ValueError):
                self.session.execute("read_log", '{"step":"calc","start":0}')
            with self.assertRaises(ValueError):
                files.read_file("../", "job.log")
            fetch.assert_not_called()

    def test_verified_cache_and_tampering(self):
        with patch.object(files, "fetch", return_value=HASH.encode() + b"\n" + LOG) as fetch:
            path, sha = files.read_file(JOB, "job.log")
            self.assertEqual(sha, HASH)
            self.assertEqual(files.read_file(JOB, "job.log")[0], path)
            self.assertEqual(fetch.call_count, 1)
            path.write_bytes(b"changed")
            fetch.return_value = HASH.encode() + b"\ninvalid"
            with self.assertRaises(ValueError):
                files.read_file(JOB, "job.log")
            self.assertEqual(fetch.call_count, 2)

    def test_search_and_offsets(self):
        with patch.object(files, "fetch", return_value=HASH.encode() + b"\n" + LOG):
            self.session.execute(
                "search_logs", '{"steps":["calc"],"query":"excited state 1","after":1}'
            )
            source = self.session.sources[0]
            self.assertEqual(
                (source["start"], source["end"], source["text"]),
                (2, 3, "Excited State   1:  test\n  1 -> 2  0.4"),
            )
            self.session.execute("get_section", '{"steps":["calc"],"section":"excited_states"}')
            self.assertEqual(self.session.sources[-1]["start"], 2)
            again = self.session.execute("read_log", '{"step":"calc","start":2}')["results"][0]
            self.assertEqual(again["excerpts"][0]["start"], 2)

    def test_multiple_rounds_and_fallback(self):
        events = []
        messages = [{"content": "rules"}, {"content": "summary"}, {"content": "verify"}]
        settings = {"model": "test", "endpoint": "https://example.invalid"}
        calls = [
            completion("search_logs", {"steps": ["calc"], "query": "test"}),
            completion("read_log", {"step": "calc", "start": 3}),
            completion(),
        ]
        with (
            patch.object(files, "fetch", return_value=HASH.encode() + b"\n" + LOG),
            patch.object(explain, "_post_json", side_effect=calls),
        ):
            audit = tools.augment(messages, DIGEST, settings, "", events.append)
        self.assertEqual(audit["retrieval"]["tokens"], 9)
        self.assertEqual(len(audit["sources"]), 2)
        self.assertIn("G2", messages[1]["content"])
        self.assertTrue(events[-1]["done"])
        kinds = [event["kind"] for event in audit["retrieval"]["events"]]
        self.assertEqual(kinds.count("tool"), 2)
        self.assertEqual(kinds.count("file"), 1)
        self.assertEqual(kinds[-1], "done")
        detail = next(e["detail"] for e in audit["retrieval"]["events"] if e["kind"] == "tool")
        self.assertIn("test", detail)
        self.assertIn("主动调用只读工具", messages[0]["content"])
        self.assertIn("不要否认本轮已完成的检索", messages[0]["content"])
        with patch.object(
            explain, "_post_json", side_effect=explain.ExplainError("unsupported")
        ):
            audit = tools.augment(messages, DIGEST, settings, "", None)
            self.assertTrue(audit["retrieval"]["notice"])
            self.assertFalse(audit["sources"])

    def test_no_operator_prompt_for_refresh(self):
        with (
            patch.object(
                files,
                "snapshot",
                return_value=({"steps": [STEP], "id": JOB}, {"calc": {"analysis": {}}}),
            ),
            patch.object(local_results, "replace_digest") as replace,
        ):
            result = operator_ui.handle({"action": "resultRefresh", "id": JOB}, Path("."))
            self.assertEqual(result["digest"]["batch"]["counts"], {"succeeded": 1})
            replace.assert_called_once()

    def test_ssh_rejects_input_before_launch(self):
        with patch.object(files.subprocess, "run") as run:
            for name, job in [("job.chk", JOB), ("job.log", "xyz"), ("job.log;echo", JOB)]:
                with self.assertRaises(ValueError):
                    files.fetch(name, job)
            run.assert_not_called()

    def test_panel_uses_saved_roster_instead_of_client_job_ids(self):
        target = {"kind": "batch", "id": "c" * 32}
        saved = {
            **DIGEST,
            "version": explain.VERSION,
            "batch": {"id": target["id"]},
            "target": target,
        }
        local_results.save_initial(saved, {"text": "previous"})
        forged = {**saved, "steps": [{**STEP, "job_id": "d" * 32}]}
        record = {"text": "result [G1]", "sources": [{"ref": "G1", "text": "test"}]}
        with (
            patch.object(explain, "read_api_key", return_value="synthetic"),
            patch.object(explain, "analyze_discussion", return_value=record) as analyze,
            patch.object(operator_ui, "_save_explanation", return_value=Path(".")),
        ):
            operator_ui.result_followup(
                {"digest": forged, "history": [{"role": "user", "content": "test"}]}
            )
        self.assertEqual(analyze.call_args.args[0]["steps"], saved["steps"])
        state = local_results.load_discussion(target)
        self.assertEqual(state["turns"][0]["sources"], record["sources"])
        self.assertEqual(state["digest"], saved)

    def test_model_decides_when_to_stop_after_many_rounds(self):
        messages = [{"content": "system"}, {"content": "digest"}, {"content": "test"}]
        replies = [completion("get_research_context", {}) for _ in range(5)] + [completion()]
        with patch.object(explain, "_post_json", side_effect=replies) as request:
            audit = tools.augment(
                messages,
                DIGEST,
                {"model": "demo", "endpoint": "https://example.invalid"},
                "",
                None,
            )
        self.assertEqual(request.call_count, 6)
        self.assertEqual(len(audit["retrieval"]["trace"]), 5)
        self.assertEqual(audit["retrieval"]["notice"], "")
        self.assertNotIn("轮数上限", messages[1]["content"])
