"""Local operator actions. No production endpoint or Gaussian process is used."""

import io
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from test_quantum import FIXTURE

from molrelay import operator_ui
from molrelay.batches import Batch
from molrelay.contracts import Submission
from molrelay.local import local_queue
from molrelay.operator_ui import (
    BatchDraft,
    Draft,
    batch_preview,
    download,
    handle,
    preview,
    submit,
)
from molrelay.planner import COMPOUNDS, PlanError, interpret, lookup, valid_cas
from molrelay.quantum import claim_job, deliver


class OperatorTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.catalog = self.root / "catalog.sqlite"
        self.enterContext(
            patch.dict(os.environ, {"MOLRELAY_SETTINGS_DIR": str(self.root / "settings")})
        )

    def test_scientific_request(self):
        reply = preview(
            Draft(
                mode="text",
                text="请帮我用 B3LYP/6-31+G(d,p) 计算乙醇在水中的结构优化和振动频率，4 核，8 GB",
            ),
            self.catalog,
        )
        self.assertIn("64-17-5", reply["identity"])
        self.assertEqual(reply["atoms"], 9)
        self.assertIn("B3LYP/6-31+G(d,p) Opt Freq", reply["deck"])
        self.assertIn("SMD,Solvent=Water", reply["deck"])
        self.assertIn("%mem=8GB", reply["deck"])
        self.assertIn("%nprocshared=4", reply["deck"])
        self.assertEqual(
            interpret("帮我算一下 CAS 123-86-4 的单点能"), ("123-86-4", {"task": "sp"})
        )
        for cas, (name, _, _) in COMPOUNDS.items():
            self.assertTrue(valid_cas(cas))
            self.assertEqual(interpret(name)[0], cas)

    def test_reject_unknown_or_conflicting(self):
        for text in (
            "不要计算乙醇",
            "计算水和乙醇",
            "计算乙醇+",
            "计算苯苯",
            "阿司匹林的最佳构象",
            "乙醇 PBE0",
            "乙醇4核8核",
            "64-17-6",
            "乙醇单点加优化",
            "水32核",
            "水;uname",
            "乙醇 HF B3LYP",
        ):
            with self.subTest(text=text), self.assertRaises(PlanError):
                preview(Draft(mode="text", text=text), self.catalog)
        for mode, value in (
            ("xyz", "broken"),
            ("smiles", "CC.O"),
            ("smiles", "[13CH4]"),
            ("smiles", "[NH4+]"),
            ("smiles", "CC(O)CCl"),
        ):
            with self.subTest(value=value), self.assertRaises(PlanError):
                preview(Draft(mode=mode, text=value), self.catalog)
        with self.assertRaises(PlanError):
            preview(Draft(mode="cas", text="64-17-5", options={"exe": "x"}), self.catalog)

    def test_offline_index(self):
        with closing(sqlite3.connect(self.catalog)) as db, db:
            db.execute("CREATE TABLE molecules (cas,name,smiles,inchi_key)")
            db.execute(
                "INSERT INTO molecules VALUES (?,?,?,?)",
                ("123-86-4", "butyl acetate", "CCCCOC(=O)C", "DKPFZGUDAPQIHT-UHFFFAOYSA-N"),
            )
        self.assertEqual(lookup("123-86-4", self.catalog)[0], "CCCCOC(=O)C")
        with closing(sqlite3.connect(self.catalog)) as db, db:
            db.execute("UPDATE molecules SET smiles='C'")
        with self.assertRaises(PlanError):
            lookup("123-86-4", self.catalog)

    def test_preview_duplicate_submit_and_verified_download(self):
        op, node = self.enterContext(local_queue(self.root / "temp.sqlite"))
        response = handle(
            {
                "action": "preview",
                "draft": {"mode": "xyz", "text": "3\nH2O\nO 0 0 0\nH 0 0 1\nH 0 1 0"},
            },
            self.root,
        )
        body = Submission.model_validate_json(response["submission"])
        self.assertEqual(op.request("/jobs"), [])
        self.assertEqual(submit(op, body), {"id": response["id"], "state": "queued"})
        self.assertEqual(submit(op, body)["id"], response["id"])
        self.assertEqual(len(op.request("/jobs")), 1)
        assignment = self.root / "assignment"
        self.assertEqual(claim_job(node, assignment, "win01"), body.id)
        run = assignment / "run"
        self.assertEqual(response["deck"], (run / "job.gjf").read_text())
        (run / "job.log").write_bytes(
            (response["deck"].splitlines()[5] + "\n" + FIXTURE).encode()
        )
        (run / "job.chk").write_bytes(b"synthetic-checkpoint")
        deliver(node, assignment)
        target = self.root / "Downloads"
        target.mkdir()
        with (
            patch("molrelay.transfer.fetch_files", side_effect=TimeoutError),
            self.assertRaises(TimeoutError),
        ):
            download(op, body.id, target)
        self.assertEqual(list(target.iterdir()), [])
        first = Path(download(op, body.id, target)["saved"])
        from molrelay import local_results

        self.assertEqual(local_results.local_path(body.id), first)
        second = Path(download(op, body.id, target)["saved"])
        self.assertNotEqual(first, second)
        self.assertEqual((first / "job.chk").read_bytes(), b"synthetic-checkpoint")
        self.assertTrue((second / "analysis/report.md").is_file())
        with self.assertRaises(ValueError):
            download(op, "../bad", target)

    def test_error_messages(self):
        (self.root / "controller.txt").write_text("https://mini.placeholder.ts.net:8443")
        op, node = self.enterContext(local_queue(self.root / "temp.sqlite"))
        response = preview(
            Draft(mode="smiles", text="CCO", options={"task": "sp"}), self.catalog
        )
        request = {"action": "submit", "submission": response["submission"], "passphrase": None}
        with patch("molrelay.operator_ui.Client", return_value=node):
            self.assertIn("口令", handle(request, self.root)["error"])
        with patch("molrelay.operator_ui.Client", return_value=op):
            self.assertEqual(handle(request, self.root)["id"], response["id"])
        with (
            patch("molrelay.operator_ui.Client", return_value=op),
            patch.object(op, "request", side_effect=TimeoutError),
        ):
            self.assertIn("同一任务 ID", handle(request, self.root)["error"])

    def test_batch_preview_is_local_and_bounded(self):
        reply = batch_preview(
            BatchDraft(
                kind="smiles",
                text="CCO",
                conformers=1,
                options={"task": "sp"},
                follow_basis="Def2TZVP",
                parallel=1,
            )
        )
        self.assertEqual(reply["summary"]["steps"], 2)
        self.assertEqual(reply["summary"]["dependencies"], 1)
        self.assertEqual([p["key"] for p in reply["summary"]["preview"]], ["c001", "c001-sp"])
        batch = Batch.model_validate_json(reply["batch"])
        self.assertEqual(batch.id, reply["id"])
        self.assertEqual(batch.steps[1].after, ["c001"])
        self.assertEqual(batch.steps[1].geometry_from, "c001")
        self.assertEqual(batch.steps[1].job.basis, "Def2TZVP")
        with self.assertRaises(PlanError):
            batch_preview(
                BatchDraft(
                    kind="smiles",
                    text="CCO",
                    conformers=1,
                    options={"command": "shell"},
                )
            )

    def test_batch_preview_from_cdxml_makes_conformers(self):
        text = Path("examples/chemdraw/ethanol.cdxml").read_text(encoding="utf-8")
        reply = batch_preview(
            BatchDraft(kind="cdxml", text=text, conformers=2, options={"task": "sp"})
        )
        self.assertEqual(reply["structure"]["format"], "CDXML")
        self.assertEqual(reply["structure"]["formula"], "C2H6O")
        self.assertEqual(reply["summary"]["steps"], 2)
        self.assertEqual(reply["summary"]["dependencies"], 0)
        self.assertTrue(reply["deck"].startswith("%chk=job.chk"))
        self.assertEqual(reply["template"]["steps"], ["SP"])
        batch = Batch.model_validate_json(reply["batch"])
        self.assertEqual([step.key for step in batch.steps], ["c001", "c002"])
        self.assertEqual(
            [[atom[0] for atom in step.job.atoms] for step in batch.steps],
            [["C"] * 2 + ["O"] + ["H"] * 6] * 2,
        )
        self.assertNotEqual(batch.steps[0].job.atoms, batch.steps[1].job.atoms)
        again = batch_preview(
            BatchDraft(kind="cdxml", text=text, conformers=2, options={"task": "sp"})
        )
        self.assertEqual(
            Batch.model_validate_json(again["batch"]).steps[0].job.atoms,
            batch.steps[0].job.atoms,
        )
        with self.assertRaises(PlanError):
            batch_preview(BatchDraft(kind="cdxml", text="<CDXML/>", conformers=1))

    def test_download_progress_lines_precede_result(self):
        out = io.StringIO()
        seen = []

        def fake_handle(request, resources, progress=None):
            seen.append(request.get("progress"))
            progress(10, 20, "job.chk")
            return {"saved": "/tmp/example"}

        request = {"action": "download", "progress": True}
        with (
            patch.object(operator_ui, "handle", side_effect=fake_handle),
            patch("sys.stdin", io.StringIO(json.dumps(request))),
            patch("sys.stdout", out),
        ):
            operator_ui.main(self.root)
        lines = out.getvalue().splitlines()
        self.assertEqual(
            json.loads(lines[0]),
            {"progress": {"done": 10, "total": 20, "file": "job.chk"}},
        )
        self.assertEqual(json.loads(lines[-1]), {"saved": "/tmp/example"})
        self.assertEqual(seen, [True])

    def test_recover_action_operator_path_is_idempotent(self):
        (self.root / "controller.txt").write_text("https://mini.placeholder.ts.net:8443")
        op, _node = self.enterContext(local_queue(self.root / "recover.sqlite"))
        from molrelay.contracts import Submission
        from molrelay.deck import Quantum

        body = Submission(
            job=Quantum.model_validate_json(Path("examples/quantum/water.json").read_bytes())
        )
        op.request("/jobs", body)
        request = {
            "action": "recover",
            "id": body.id,
            "label": "多构象批次",
            "passphrase": "x" * 24,
        }
        with patch("molrelay.operator_ui.Client", return_value=op):
            reply = handle(request, self.root)
            again = handle(request, self.root)
        self.assertEqual(reply, again)
        self.assertEqual(reply["old"], body.id)
        self.assertEqual(reply["state"], "queued")
        self.assertEqual(op.request("/jobs/" + reply["id"])["recovered_from"], body.id)
        self.assertEqual(op.request("/jobs/" + body.id)["state"], "failed")

    def test_recover_all_action_recovers_stale_and_reports_online_worker(self):
        (self.root / "controller.txt").write_text("https://mini.placeholder.ts.net:8443")
        op, node = self.enterContext(local_queue(self.root / "recoverall.sqlite"))
        from molrelay.contracts import Claim, Submission, uid
        from molrelay.deck import Quantum

        body = Submission(
            job=Quantum.model_validate_json(Path("examples/quantum/water.json").read_bytes())
        )
        op.request("/jobs", body)
        claim = Claim(worker="win01", engine="gaussian-v1", attempt=uid())
        self.assertIsNotNone(node.request("/claim", claim))
        with closing(sqlite3.connect(self.root / "recoverall.sqlite")) as db, db:
            db.execute("UPDATE jobs SET updated=0 WHERE id=?", (body.id,))
        request = {"action": "recoverAll", "labels": {}, "passphrase": "x" * 24}
        with patch("molrelay.operator_ui.Client", return_value=op):
            reply = handle(request, self.root)
            again = handle(request, self.root)
        self.assertEqual(reply["count"], 1)
        self.assertEqual(reply["worker"], "online")
        self.assertEqual(op.request("/jobs/" + body.id)["state"], "failed")
        self.assertEqual(again["count"], 0)
        self.assertEqual(again["worker"], "online")

    def test_worker_state_can_restart_stale_logon_task(self):
        import time as clock

        class Fake:
            calls = 0

            def request(self, path):
                assert path == "/nodes"
                self.calls += 1
                return [{"name": "win01", "last_seen": 0 if self.calls == 1 else clock.time()}]

        fake = Fake()
        with (
            patch.object(
                operator_ui, "_start_windows_worker", return_value=(True, "")
            ) as start,
            patch.object(operator_ui.time, "sleep"),
        ):
            self.assertEqual(operator_ui._worker_state(fake), "started")
        start.assert_called_once()

    def test_cancel_action_stops_worker_and_cleans_win01_attempt(self):
        (self.root / "controller.txt").write_text("https://mini.placeholder.ts.net:8443")
        op, node = self.enterContext(local_queue(self.root / "cancel.sqlite"))
        from molrelay.contracts import Claim, Submission, uid
        from molrelay.deck import Quantum

        body = Submission(
            job=Quantum.model_validate_json(Path("examples/quantum/water.json").read_bytes())
        )
        op.request("/jobs", body)
        claim = Claim(worker="win01", engine="gaussian-v1", attempt=uid())
        self.assertIsNotNone(node.request("/claim", claim))
        cleanup = {
            "ok": True,
            "attempts": 1,
            "removed": 1,
            "killed": 0,
            "pending": 0,
            "errors": [],
        }
        with (
            patch("molrelay.operator_ui.Client", return_value=op),
            patch("molrelay.operator_ui._windows_cleanup", return_value=cleanup) as helper,
        ):
            reply = handle(
                {"action": "cancel", "id": body.id, "passphrase": "x" * 24}, self.root
            )
        helper.assert_called_once_with(body.id)
        self.assertEqual(reply["state"], "cancelled")
        self.assertEqual(reply["cleanup"], cleanup)
        self.assertEqual(op.request("/jobs/" + body.id)["state"], "cancelled")

    def test_batch_cancel_action_cancels_all_unfinished_steps_and_cleans_win01(self):
        (self.root / "controller.txt").write_text("https://mini.placeholder.ts.net:8443")
        op, node = self.enterContext(local_queue(self.root / "batch-cancel.sqlite"))
        from molrelay.batches import BatchStep, Budget
        from molrelay.contracts import Claim, uid
        from molrelay.deck import Quantum

        q = Quantum.model_validate_json(Path("examples/quantum/water.json").read_bytes())
        batch = Batch(
            label="stop this batch",
            budget=Budget(max_jobs=2, max_parallel=1),
            steps=[BatchStep(key="a", job=q), BatchStep(key="b", job=q)],
        )
        op.request("/batches", batch)
        claim = Claim(worker="win01", engine="gaussian-v1", attempt=uid())
        ticket = node.request("/claim", claim)
        self.assertIsNotNone(ticket)
        cleanup = {
            "ok": True,
            "attempts": 1,
            "removed": 1,
            "killed": 0,
            "pending": 0,
            "errors": [],
        }
        with (
            patch("molrelay.operator_ui.Client", return_value=op),
            patch("molrelay.operator_ui._windows_cleanup", return_value=cleanup) as helper,
        ):
            reply = handle(
                {"action": "batchCancel", "id": batch.id, "passphrase": "x" * 24},
                self.root,
            )
        helper.assert_called_once_with(ticket["id"])
        self.assertEqual(reply["state"], "cancelled")
        self.assertEqual(reply["cancelled_steps"], 2)
        self.assertEqual(reply["cleanup"], cleanup)
        view = op.request(f"/batches/{batch.id}")
        self.assertEqual(view["state"], "cancelled")
        self.assertEqual([step["state"] for step in view["steps"]], ["cancelled", "cancelled"])
        with self.assertRaises(PlanError):
            operator_ui.cancel_batch(op, batch.id)

    def test_batch_explain_action_and_llm_settings(self):
        import os

        from test_conformers import (
            BASE_GEOMETRY,
            GEOMETRY_B,
            GEOMETRY_C,
            write_batch,
            write_candidate,
        )

        batch_root = self.root / "llm-batch"
        batch_root.mkdir()
        entries = [
            {"key": "c001", "g": -75.9, "geom": BASE_GEOMETRY},
            {"key": "c002", "g": -75.899, "geom": GEOMETRY_B},
            {"key": "c003", "g": -75.898, "geom": GEOMETRY_C, "scientific_status": "review"},
            {
                "key": "c004",
                "state": "failed",
                "g": -75.9,
                "geom": BASE_GEOMETRY,
                "write": False,
            },
        ]
        write_batch(batch_root, entries)
        for entry in entries:
            write_candidate(
                batch_root,
                entry["key"],
                entry["g"],
                entry["geom"],
                write=entry.get("write", True),
            )
        view = json.loads((batch_root / "batch.json").read_text())
        summaries = {}
        for step in view["steps"]:
            path = batch_root / step["key"] / "summary.json"
            if path.exists():
                summaries[step["job_id"]] = json.loads(path.read_text())

        class Fake:
            def request(self, path):
                if path == "/batches/" + view["id"]:
                    return view
                if path.startswith("/jobs/") and path.endswith("/result"):
                    job = path.split("/")[2]
                    return {"files": {"summary.json": {"text": json.dumps(summaries[job])}}}
                raise AssertionError(path)

        (self.root / "controller.txt").write_text("https://mini.placeholder.ts.net:8443")
        request = {"action": "batchExplain", "id": view["id"], "passphrase": "x" * 24}
        with (
            patch.object(operator_ui, "Client", return_value=Fake()),
            patch.object(operator_ui.explain, "read_api_key", return_value=None),
        ):
            missing = handle(request, self.root)
        self.assertEqual(missing["code"], "llm_config_required")
        record = {
            "version": "batch-explain-v1",
            "created": "2026-12-25T00:00:00Z",
            "model": "test-model",
            "endpoint": "https://api.example.com/chat/completions",
            "prompt_sha256": "a" * 64,
            "digest_sha256": "b" * 64,
            "usage": {},
            "finish_reason": "stop",
            "text": "## 一句话结论\n测试解读",
        }
        with (
            patch.dict(os.environ, {"MOLRELAY_SETTINGS_DIR": str(self.root / "settings")}),
            patch.object(operator_ui, "Client", return_value=Fake()),
            patch.object(operator_ui.explain, "read_api_key", return_value="k"),
            patch.object(operator_ui.explain, "analyze_digest", return_value=record) as run,
        ):
            reply = handle(request, self.root)
        self.assertEqual(
            reply["digest"]["coverage"]["scientific_counts"], {"normal": 2, "review": 1}
        )
        self.assertEqual(reply["analysis"]["text"], record["text"])
        self.assertTrue((Path(reply["saved"]) / "digest.json").is_file())
        self.assertTrue((Path(reply["saved"]) / "analysis.md").is_file())
        run.assert_called_once()
        self.assertEqual(run.call_args.args[2], "k")
        with (
            patch.dict(os.environ, {"MOLRELAY_SETTINGS_DIR": str(self.root / "llm-settings")}),
            patch.object(operator_ui.explain, "api_key_exists", return_value=False),
        ):
            initial = handle({"action": "llmSettings"}, self.root)
            self.assertEqual(initial["endpoint"], operator_ui.explain.DEFAULT_ENDPOINT)
            stored = handle(
                {
                    "action": "llmConfig",
                    "endpoint": "https://api.example.com/chat/completions",
                    "model": "test-model",
                },
                self.root,
            )
            self.assertEqual(stored["model"], "test-model")
            invalid = handle(
                {"action": "llmConfig", "endpoint": "http://api.example.com", "model": "m"},
                self.root,
            )
            self.assertIn("https://", invalid["error"])

    def test_batch_explain_streams_progress_events(self):
        import os

        from test_conformers import BASE_GEOMETRY, GEOMETRY_B, write_batch, write_candidate

        batch_root = self.root / "stream-batch"
        batch_root.mkdir()
        entries = [
            {"key": "c001", "g": -75.9, "geom": BASE_GEOMETRY},
            {"key": "c002", "g": -75.899, "geom": GEOMETRY_B},
        ]
        write_batch(batch_root, entries)
        for entry in entries:
            write_candidate(batch_root, entry["key"], entry["g"], entry["geom"])
        view = json.loads((batch_root / "batch.json").read_text())
        summaries = {
            step["job_id"]: json.loads((batch_root / step["key"] / "summary.json").read_text())
            for step in view["steps"]
        }

        class Fake:
            def request(self, path):
                if path == "/batches/" + view["id"]:
                    return view
                if path.startswith("/jobs/") and path.endswith("/result"):
                    return {
                        "files": {
                            "summary.json": {"text": json.dumps(summaries[path.split("/")[2]])}
                        }
                    }
                raise AssertionError(path)

        record = {
            "version": "batch-explain-v1",
            "created": "2026-12-26T00:00:00Z",
            "model": "test-model",
            "endpoint": "https://api.example.com/chat/completions",
            "prompt_sha256": "a" * 64,
            "digest_sha256": "b" * 64,
            "usage": {},
            "finish_reason": "stop",
            "elapsed_seconds": 1.0,
            "reasoning_text": "先看证据",
            "text": "结论",
        }
        events = []

        def fake_analyze(digest, settings, api_key, on_delta=None, retrieval=None):
            self.assertTrue(callable(retrieval))
            self.assertIsNotNone(on_delta)
            on_delta("reasoning", "先看")
            on_delta("reasoning", "证据")
            on_delta("text", "结论")
            return record

        with (
            patch.dict(
                os.environ, {"MOLRELAY_SETTINGS_DIR": str(self.root / "stream-settings")}
            ),
            patch.object(operator_ui.explain, "read_api_key", return_value="k"),
            patch.object(operator_ui.explain, "analyze_digest", side_effect=fake_analyze),
        ):
            reply = operator_ui.batch_explain(Fake(), view["id"], events.append)
        self.assertEqual(reply["analysis"]["text"], "结论")
        phases = [event["phase"] for event in events]
        self.assertEqual(phases[0], "digest")
        self.assertIn("reasoning", phases)
        self.assertIn("text", phases)
        self.assertEqual(phases[-1], "done")
        self.assertTrue(
            any(
                event["phase"] == "reasoning" and event["text"] == "先看证据"
                for event in events
            )
        )
        self.assertTrue(
            any(event["phase"] == "text" and event["text"] == "结论" for event in events)
        )
        self.assertEqual(events[0]["digest"]["coverage"]["total"], 2)

    def test_windows_relay_can_be_disabled_or_skipped(self):
        import os

        with (
            patch.dict(os.environ, {"MOLRELAY_DISABLE_WINDOWS_RELAY": "1"}),
            operator_ui._windows_relay("https://mac-mini.tailbe3bf4.ts.net:8443") as relay,
        ):
            self.assertIsNone(relay)
