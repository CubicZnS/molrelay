"""Synthetic batch-reading tests; no network, real model or research data."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_conformers import (
    BASE_GEOMETRY,
    GEOMETRY_B,
    GEOMETRY_C,
    write_batch,
    write_candidate,
)

from molrelay import explain


class ExplainTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(
            patch.dict(os.environ, {"MOLRELAY_SETTINGS_DIR": str(self.root / "settings")})
        )
        os.environ.pop("MOLRELAY_LLM_API_KEY", None)

    def make_batch(self, entries, name="batch"):
        root = self.root / name
        root.mkdir()
        write_batch(root, entries)
        for entry in entries:
            write_candidate(
                root,
                entry["key"],
                entry["g"],
                entry["geom"],
                write=entry.get("write", True),
            )
            summary_path = root / entry["key"] / "summary.json"
            if entry.get("scientific_status") == "review" and summary_path.exists():
                summary = json.loads(summary_path.read_text())
                summary["analysis"]["status"] = "review"
                summary["analysis"]["issues"] = ["电子结构 · density.cube: synthetic issue"]
                summary_path.write_text(json.dumps(summary))
        return root

    def partial(self):
        return self.make_batch(
            [
                {"key": "c001", "g": -75.9, "geom": BASE_GEOMETRY},
                {"key": "c002", "g": -75.899, "geom": GEOMETRY_B},
                {
                    "key": "c003",
                    "g": -75.898,
                    "geom": GEOMETRY_C,
                    "scientific_status": "review",
                },
                {
                    "key": "c004",
                    "state": "failed",
                    "g": -75.9,
                    "geom": BASE_GEOMETRY,
                    "write": False,
                },
            ]
        )

    def test_partial_batch_digest_reports_coverage_and_subset(self):
        digest = explain.digest_from_folder(self.partial())
        self.assertEqual(digest["version"], explain.VERSION)
        self.assertEqual(digest["coverage"]["total"], 4)
        self.assertEqual(digest["coverage"]["state_counts"], {"succeeded": 3, "failed": 1})
        self.assertEqual(digest["coverage"]["scientific_counts"], {"normal": 2, "review": 1})
        self.assertEqual(digest["coverage"]["gibbs_available"], 3)
        self.assertEqual(digest["conformer_v1"]["status"], "incomplete")
        self.assertEqual(digest["conformer_v1"]["ranking"], [])
        self.assertEqual(digest["eligible_subset"]["status"], "complete")
        self.assertEqual(digest["eligible_subset"]["eligible_count"], 2)
        rows = {step["key"]: step for step in digest["steps"]}
        self.assertEqual(rows["c001"]["delta_g_kj_mol"], 0.0)
        self.assertGreater(rows["c002"]["delta_g_kj_mol"], 0.0)
        self.assertIn("synthetic issue", rows["c003"]["issues"][0])
        self.assertNotIn("gibbs_hartree", rows["c004"])
        self.assertEqual(digest["reading_guide"], explain.READING_GUIDE)
        json.dumps(digest, allow_nan=False)

    def test_complete_batch_uses_conformer_ranking_without_subset(self):
        root = self.make_batch(
            [
                {"key": "c001", "g": -75.9, "geom": BASE_GEOMETRY},
                {"key": "c002", "g": -75.899, "geom": GEOMETRY_B},
            ]
        )
        digest = explain.digest_from_folder(root)
        self.assertEqual(digest["conformer_v1"]["status"], "complete")
        self.assertIsNone(digest["eligible_subset"])
        self.assertTrue(digest["conformer_v1"]["ranking"])

    def test_messages_put_the_evidence_behind_the_contract(self):
        digest = explain.digest_from_folder(self.partial())
        messages = explain.build_messages(digest)
        self.assertEqual([item["role"] for item in messages], ["system", "user"])
        self.assertIn("conformer_v1.status=complete", messages[0]["content"])
        self.assertIn("## 结论", messages[0]["content"])
        self.assertNotIn("## 怎么看这批结果", messages[0]["content"])
        self.assertNotIn("## 一句话结论", messages[0]["content"])
        self.assertIn("<evidence>", messages[1]["content"])
        self.assertIn('"c001"', messages[1]["content"])

    def test_settings_validation_and_load(self):
        self.assertEqual(explain.load_llm_settings()["endpoint"], explain.DEFAULT_ENDPOINT)
        self.assertEqual(explain.load_llm_settings()["model"], explain.DEFAULT_MODEL)
        with patch.object(explain, "api_key_exists", return_value=False):
            reply = explain.save_llm_settings(
                "https://api.example.com/chat/completions", "test-model"
            )
        self.assertFalse(reply["key_present"])
        saved = json.loads((self.root / "settings" / "llm.json").read_text())
        self.assertEqual(saved["model"], "test-model")
        self.assertEqual(
            explain.load_llm_settings()["endpoint"], "https://api.example.com/chat/completions"
        )
        with self.assertRaises(explain.ExplainError):
            explain.save_llm_settings("http://api.example.com", "test-model")
        with self.assertRaises(explain.ExplainError):
            explain.save_llm_settings("https://api.example.com", "bad model")
        with (
            patch.object(explain, "_store_api_key") as store,
            patch.object(explain, "api_key_exists", return_value=True),
        ):
            reply = explain.save_llm_settings(
                "https://api.example.com/chat/completions", "m", "sk-test"
            )
            store.assert_called_once_with("sk-test")
        self.assertTrue(reply["key_present"])

    def test_environment_api_key_override(self):
        with patch.dict(os.environ, {"MOLRELAY_LLM_API_KEY": "sk-env"}):
            self.assertEqual(explain.read_api_key(), "sk-env")

    def test_chat_completion_request_and_parse(self):
        seen = {}

        def fake(url, payload, headers, timeout):
            seen.update(url=url, payload=payload, headers=headers, timeout=timeout)
            return json.dumps(
                {
                    "model": "returned-model",
                    "choices": [
                        {
                            "message": {
                                "content": "## 一句话结论\nok",
                                "reasoning_content": "先看证据。",
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"total_tokens": 20},
                },
                ensure_ascii=False,
            ).encode()

        with patch.object(explain, "_post_json", side_effect=fake):
            reply = explain.chat_completion(
                [{"role": "user", "content": "hi"}],
                endpoint="https://api.example.com/chat/completions",
                model="m",
                api_key="secret",
            )
        self.assertEqual(reply["text"], "## 一句话结论\nok")
        self.assertEqual(reply["reasoning_text"], "先看证据。")
        self.assertEqual(reply["model"], "returned-model")
        self.assertEqual(reply["usage"], {"total_tokens": 20})
        self.assertEqual(seen["payload"]["model"], "m")
        self.assertEqual(seen["headers"]["Authorization"], "Bearer secret")
        self.assertEqual(seen["timeout"], 180)
        with (
            patch.object(explain, "_post_json", return_value=b'{"oops": true}'),
            self.assertRaises(explain.ExplainError),
        ):
            explain.chat_completion([], endpoint="https://x", model="m", api_key="k")

    def test_chat_completion_stream_emits_reasoning_and_text_deltas(self):
        class Response:
            def __init__(self):
                self.headers = {"Content-Type": "text/event-stream; charset=utf-8"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def __iter__(self):
                return iter(self.lines)

        def chunk(delta, finish=None, **extra):
            body = {
                "model": "streamed-model",
                "choices": [{"delta": delta, "finish_reason": finish}],
            }
            body.update(extra)
            return ("data: " + json.dumps(body, ensure_ascii=False) + "\n").encode()

        response = Response()
        response.lines = [
            chunk({"reasoning_content": "先看"}),
            chunk({"reasoning_content": "证据。"}),
            chunk({"content": "## 一句话结论\n"}),
            chunk({"content": "OK"}, finish="stop"),
            chunk({}, usage={"total_tokens": 20}),
            b"data: [DONE]\n",
        ]
        deltas = []
        with patch.object(explain.urllib.request, "urlopen", return_value=response) as opened:
            reply = explain.chat_completion_stream(
                [{"role": "user", "content": "hi"}],
                endpoint="https://api.example.com/chat/completions",
                model="m",
                api_key="secret",
                on_delta=lambda field, text: deltas.append((field, text)),
            )
        self.assertEqual(
            deltas,
            [
                ("reasoning", "先看"),
                ("reasoning", "证据。"),
                ("text", "## 一句话结论\n"),
                ("text", "OK"),
            ],
        )
        self.assertEqual(reply["text"], "## 一句话结论\nOK")
        self.assertEqual(reply["reasoning_text"], "先看证据。")
        self.assertEqual(reply["usage"], {"total_tokens": 20})
        self.assertEqual(reply["finish_reason"], "stop")
        request = opened.call_args.args[0]
        payload = json.loads(request.data)
        self.assertTrue(payload["stream"])
        self.assertEqual(reply["model"], "streamed-model")

    def test_restricted_digest_streams_only_the_local_report(self):
        digest = explain.digest_from_folder(self.partial())
        deltas = []
        with patch.object(
            explain,
            "chat_completion_stream",
            return_value={
                "text": "最终",
                "reasoning_text": "先想",
                "model": "m",
                "usage": {},
                "finish_reason": "stop",
            },
        ) as stream:
            record = explain.analyze_digest(
                digest,
                {"endpoint": "https://api.example.com", "model": "m"},
                "k",
                on_delta=lambda field, text: deltas.append((field, text)),
            )
        stream.assert_not_called()
        self.assertEqual(deltas, [("text", record["text"])])
        self.assertTrue(record["text"].startswith("**证据冲突**"))
        self.assertNotIn("最终", record["text"])
        self.assertFalse(record["reasoning_text"])

    def test_analysis_record_binds_prompt_and_digest(self):
        digest = explain.digest_from_folder(self.partial())
        messages = explain.build_messages(digest)
        with patch.object(
            explain,
            "chat_completion",
            return_value={
                "text": "结果 OK",
                "model": "m",
                "usage": {},
                "finish_reason": "stop",
                "reasoning_text": "先看证据。",
            },
        ):
            record = explain.analyze_digest(
                digest, {"endpoint": "https://api.example.com", "model": "m"}, "k"
            )
        self.assertTrue(record["text"].startswith("**证据冲突**"))
        self.assertNotIn("结果 OK", record["text"])
        self.assertFalse(record["reasoning_text"])
        self.assertIsInstance(record["elapsed_seconds"], float)
        self.assertEqual(
            record["prompt_sha256"],
            hashlib.sha256(
                json.dumps(messages, ensure_ascii=False, sort_keys=True).encode()
            ).hexdigest(),
        )
        self.assertEqual(len(record["digest_sha256"]), 64)
        exported = explain.analysis_markdown(digest, record)
        self.assertIn(record["text"], exported)
        self.assertNotIn("结果 OK", exported)
        self.assertNotIn("先看证据。", exported)

    def test_cli_digest_only_does_not_need_a_key(self):
        root = self.partial()
        out = self.root / "cli-out"
        done = subprocess.run(
            [
                sys.executable,
                "-m",
                "molrelay",
                "batch",
                "explain",
                str(root),
                "--out",
                str(out),
                "--digest-only",
            ],
            cwd=Path(__file__).resolve().parents[1],
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((out / "digest.json").is_file())
        self.assertIn('"conformer_v1": "incomplete"', done.stdout)
        self.assertIn('"eligible_subset": "complete"', done.stdout)


if __name__ == "__main__":
    unittest.main()
