"""Synthetic telemetry and a temporary, real MolRelay controller."""

import json
import os
import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from molrelay.batches import Batch, BatchStep, Budget
from molrelay.contracts import Claim, Submission, uid
from molrelay.deck import Quantum
from molrelay.local import local_queue
from panel.mini import CLOSED_LIMIT, queue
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
        self.assertEqual(self.snapshot()["cubes"], "none")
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

    def test_snapshot_groups_batch_metadata(self):
        batch = Batch(
            label="构象筛选",
            budget=Budget(max_jobs=2, max_parallel=1),
            steps=[
                BatchStep(key="c001", job=self.body.job),
                BatchStep(
                    key="c001-sp",
                    job=self.body.job.model_copy(update={"task": "sp"}),
                    after=["c001"],
                    geometry_from="c001",
                ),
            ],
        )
        self.op.request("/batches", batch)
        raw = queue(self.db)
        mini = Mini.model_validate({"api": True, **raw})
        self.assertEqual(len(mini.batches or []), 1)
        summary = mini.batches[0]
        self.assertEqual(summary.id, batch.id)
        self.assertEqual(summary.label, "构象筛选")
        self.assertEqual((summary.total, summary.max_parallel), (2, 1))
        self.assertEqual(summary.counts, {"queued": 1, "waiting": 1})
        self.assertEqual(raw["batches"][0]["id"], batch.id)

    def test_history_includes_older_steps_of_visible_batches(self):
        batch = Batch(
            label="History test",
            budget=Budget(max_jobs=2, max_parallel=1),
            steps=[BatchStep(key=key, job=self.body.job) for key in ("first", "second")],
        )
        self.op.request("/batches", batch)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE jobs SET state='cancelled', updated=0 WHERE step='first'")
            for i in range(CLOSED_LIMIT):
                db.execute(
                    "INSERT INTO jobs(id, job, state, created, updated) VALUES(?,?,?,?,?)",
                    (uid(), self.body.job.model_dump_json(), "cancelled", i + 1, i + 1),
                )
        raw = queue(self.db)
        self.assertTrue(raw["truncated"])
        self.assertEqual(len(raw["jobs"]), CLOSED_LIMIT + 3)
        self.assertEqual(
            {j["step"] for j in raw["jobs"] if j["batch"] == batch.id}, {"first", "second"}
        )
        Mini.model_validate({"api": True, **raw})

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
            mini = Mini.model_validate({"api": True, **queue(self.db)})
            mini.jobs[0].step = "water-opt"
            live.attempts[0].step = 7
            merged = merge(mini, live)["mini"]["jobs"][0]
            self.assertEqual((merged["step"], merged["optimization_step"]), ("water-opt", 7))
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
            for i in range(CLOSED_LIMIT + 1):
                db.execute(
                    "INSERT INTO jobs(id, job, state, created, updated) VALUES(?,?,?,?,?)",
                    (uid(), self.body.job.model_dump_json(), "cancelled", i, i),
                )
        snapshot = queue(self.db)
        self.assertTrue(snapshot["truncated"])
        self.assertEqual(len(snapshot["jobs"]), CLOSED_LIMIT + 1)
        self.assertEqual(snapshot["jobs"][0]["id"], self.body.id)

    def test_panel_language_and_math_assets(self):
        root = Path("panel")
        html = (root / "index.html").read_text(encoding="utf-8")
        i18n = (root / "i18n.js").read_text(encoding="utf-8")
        block = i18n.split("const EN = {", 1)[1].split("\n};", 1)[0]
        english = set(re.findall(r'^\s*"((?:[^"\\]|\\.)+)"\s*:', block, re.MULTILINE))
        labels = set(re.findall(r'data-i18n(?:-placeholder|-aria|-title)?="([^"]+)"', html))
        self.assertGreater(len(labels), 80)
        self.assertLessEqual(labels, english)
        self.assertIn("优化 + 频率", english)
        self.assertIn('id="language"', html)
        self.assertIn('src="vendor/katex/katex.min.js"', html)
        for name in ("i18n.js", "vendor/katex/katex.min.js", "vendor/katex/katex.min.css"):
            self.assertGreater((root / name).stat().st_size, 0)
        self.assertIn('id="download-progress-track"', html)
        actions = (root / "actions.js").read_text(encoding="utf-8")
        self.assertIn("window.downloadProgress", actions)
        self.assertIn("beginDownloadProgress", actions)
        self.assertIn(
            "正在连接 Mac mini，等待下载数据…",
            (root / "i18n.js").read_text(encoding="utf-8"),
        )

    def test_research_details_in_initial_and_saved_followups(self):
        js = Path("panel/insight.js").read_text(encoding="utf-8")
        self.assertEqual(js.count("renderResearchAnswer("), 2)
        artifacts = Path("panel/artifacts.js").read_text(encoding="utf-8")
        self.assertIn("appendResearchDetails(", artifacts)
        self.assertIn("artifacts: turn.artifacts", js)
        self.assertIn(
            "artifacts.js", Path("scripts/build-panel.sh").read_text(encoding="utf-8")
        )
        self.assertIn("research_results: turn.research_results", js)
        self.assertIn("source_version", Path("panel/answers.js").read_text(encoding="utf-8"))

    def test_panel_motion_stays_restrained(self):
        root = Path("panel")
        css = (root / "panel.css").read_text(encoding="utf-8")
        script = (root / "panel.js").read_text(encoding="utf-8")
        self.assertIn("dialog[open] { animation: rise .2s ease-out; }", css)
        self.assertIn("translateY(8px) scale(.985)", css)
        self.assertIn("--dialog-origin-x", css)
        self.assertIn("HTMLDialogElement.prototype.showModal = function(...args)", script)
        self.assertIn('style.setProperty("--dialog-origin-x"', script)
        self.assertIn(
            ".batch-group.stagger-steps .batch-steps > .grid:nth-child(-n+6) "
            "{ animation: batch-step-in .05s ease-out both; "
            "animation-delay: calc(var(--step-order) * 40ms); }",
            css,
        )
        self.assertIn('if (index < 6) step.style.setProperty("--step-order"', script)
        self.assertIn(
            'if (detail.open && !wasOpen) detail.classList.add("stagger-steps");', script
        )
        reduced = css.split("@media (prefers-reduced-motion: reduce)", 1)[1]
        self.assertIn("animation: none !important; transition: none !important;", reduced)
        self.assertIn(
            "dialog[open] { animation: dialog-fade .12s linear !important; }", reduced
        )
        fade = css.split("@keyframes dialog-fade", 1)[1].split("}", 1)[0]
        self.assertIn("opacity", fade)
        self.assertNotIn("transform", fade)

    def test_studio_is_a_two_pane_workspace_not_a_task_dialog(self):
        root = Path("panel")
        html = (root / "index.html").read_text(encoding="utf-8")
        script = (root / "panel.js").read_text(encoding="utf-8")
        studio = (root / "studio.js").read_text(encoding="utf-8")
        self.assertIn('id="studio"', html)
        self.assertIn('id="studioTaskView"', html)
        self.assertIn('id="studioPlanView"', html)
        self.assertIn('id="studioList"', html)
        for label in ("eyebrow", "colophon", "studio-list-label", "insight-disclaimer"):
            self.assertNotIn(label, html)
        self.assertNotIn("LLM · ", studio)
        self.assertNotIn("LLM · ", (root / "insight.js").read_text(encoding="utf-8"))
        self.assertIn('id="agentThread"', html)
        ledger, workspace = html.split('<section id="studio"', 1)
        self.assertIn('id="returnStudio"', ledger)
        self.assertIn('id="recoverAll"', ledger)
        self.assertIn('id="enterLedger"', workspace)
        self.assertNotIn("studio-actions", html)
        self.assertNotIn('id="recoverAll"', workspace)
        sidebar, main = workspace.split('<section class="studio-main">', 1)
        self.assertIn('id="studioNewPlan"', sidebar)
        self.assertLess(sidebar.index('id="studioNewPlan"'), sidebar.index('id="newBatch"'))
        self.assertLess(sidebar.index('id="studioNewPlan"'), sidebar.index('id="new"'))
        for action in ("newBatch", "new"):
            self.assertNotIn(f'id="{action}"', ledger)
            self.assertEqual(workspace.count(f'id="{action}"'), 1)
            self.assertNotIn(f'id="{action}"', main)
        self.assertIn('src="studio.js"', html)
        self.assertIn("window.studioOpenTask(job.id)", script)
        self.assertNotIn("dialog.showModal();", script.replace("HTMLDialogElement", ""))
        self.assertIn("window.studioOperatorResult", studio)
        self.assertIn("window.agentProgress", studio)
        self.assertIn("function studioConversationId(job)", script)
        self.assertIn("function studioConversationMembers(id)", script)
        self.assertIn("studioRecoveryBatch(job)", script)
        self.assertIn("const liveJobs = jobs.filter(job => !replaced.has(job.id));", script)
        self.assertIn("const members = studioConversationMembers(summary.id);", script)
        self.assertNotIn("studioExpandedBatches", studio)
        self.assertNotIn("studio-batch-head", studio)
        insight = (root / "insight.js").read_text(encoding="utf-8")
        self.assertIn("studioSelectStep(job.id)", insight)
        self.assertIn("studioConversationMembers(insightTarget.id)", insight)
        self.assertIn("insightBatchCancelQueue", insight)
        self.assertIn("insightDigestStale", insight)
        self.assertIn("resultRefresh", insight)
        self.assertIn("resultRefresh", (root / "main.swift").read_text(encoding="utf-8"))
        self.assertIn("studioConversationId(item) === insightTarget.id", studio)
        self.assertIn('row.setAttribute("aria-pressed"', insight)
        css = (root / "panel.css").read_text(encoding="utf-8")
        self.assertNotIn("linear-gradient(180deg, rgba(31,69,201,.07), transparent 34%)", css)
        self.assertIn("window.studioOpenInsight", studio)
        for control in ("agentToBottom", "insightToBottom"):
            self.assertEqual(html.count(f'id="{control}"'), 1)
        self.assertIn('class="chat-to-bottom"', html)
        self.assertIn('data-i18n-aria="回到底端"', html)
        self.assertIn("const chatScrollState", studio)
        self.assertIn(
            "chatSyncBottom(chatScrollState.insight)",
            (root / "insight.js").read_text(encoding="utf-8"),
        )
        self.assertIn('id="insightActivity"', html)
        self.assertLess(html.index('id="insightReasoning"'), html.index('id="insightActivity"'))
        self.assertIn('id="insightReasoningRow"', html)
        self.assertNotIn('id="insightSources"', html)
        self.assertNotIn("renderAnswerSources", insight)
        self.assertIn(
            "function renderInsightActivity", (root / "answers.js").read_text(encoding="utf-8")
        )
        answers_source = (root / "answers.js").read_text(encoding="utf-8")
        self.assertIn("function answerGroupedPlot", answers_source)
        self.assertIn(r"\d+(?:\s*,\s*\d+)*", answers_source)
        self.assertIn("insightActivityFromPayload", insight)
        self.assertIn(".insight-activity-row", css)
        self.assertIn('studioShow("plan");', studio)
        self.assertIn('id="structureDialog"', html)
        self.assertIn('id="structureDialogConfirm"', html)
        self.assertNotIn('id="agentChangeStructure"', html)
        self.assertNotIn('id="studioContext"', html)
        self.assertNotIn('id="studioSessionList"', html)
        self.assertIn('id="themeToggle"', html)
        self.assertNotIn('data-plan-tab="chat"', html)
        self.assertNotIn('class="plan-tabs"', html)
        self.assertNotIn("planTracePanel", html)
        self.assertNotIn("STUDIO_SESSIONS_KEY", studio)
        self.assertIn('html[data-theme="dark"]', css)
        self.assertNotIn('<header class="studio-head">', html)
        self.assertNotIn('id="agentNewThread"', html)
        self.assertNotIn('id="agentModelSettings"', html)
        self.assertNotIn('<section class="agent-source"', html)
        self.assertNotIn('<div class="agent-intro"', html)
        self.assertNotIn("frag.append(agentIntroNode())", studio)
        self.assertIn('studioNoticeNode.classList.add("notice-fade")', studio)
        self.assertIn("function agentWelcomeNode()", studio)
        self.assertIn('studioPlanView.classList.toggle("is-welcome", welcome);', studio)
        self.assertIn("#studioPlanView.is-welcome .plan-topbar { display: none; }", css)
        self.assertNotIn(
            "if (!agentStructure && !structureDialog.open) agentOpenStructureDialog();", studio
        )
        self.assertIn("#studioNotice.notice-fade { opacity: 0; }", css)
        self.assertNotIn('id="insightDone"', html)
        self.assertNotIn('id="insightAgain"', html)
        self.assertNotIn('id="insightConfig"', html)
        self.assertNotIn("AI reading · evidence-bound", html)
        self.assertIn('id="insightCancel"', html)
        self.assertNotIn('id="insightClose"', html)
        self.assertIn('id="insightScroll"', html)
        self.assertIn('id="insightDock"', html)
        self.assertNotIn("继续与 AI 讨论", html)
        self.assertIn('id="insightSidebar"', html)
        self.assertIn('id="insightSidebarToggle"', html)
        self.assertIn('id="insightSidebarBody"', html)
        self.assertIn("setInsightSidebar", (root / "insight.js").read_text(encoding="utf-8"))
        self.assertIn("#studioInsight.is-sidebar-open .insight-sidebar-toggle", css)
        self.assertIn("overflow-anchor: none", css)
        self.assertIn(
            "function scrollInsightTop()", (root / "insight.js").read_text(encoding="utf-8")
        )
        self.assertIn("function studioClearSelection()", studio)
        self.assertIn("selected = null;", studio)


class QueueProbeTests(unittest.TestCase):
    def test_mini_reuse_and_deadline(self):
        from panel.snapshot import probe

        with (
            tempfile.TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as root,
            patch("panel.snapshot.Path.home", return_value=Path(root)),
            patch("panel.snapshot.subprocess.run") as run,
        ):
            run.return_value.stdout = b'{"api":true,"jobs":[]}'
            mini, error, _ = probe("mac-mini", "python", "mini.py", Mini)
            self.assertIsNone(error)
            self.assertEqual(mini.jobs, [])
            self.assertEqual(run.call_args.kwargs["timeout"], 60)
            # Windows directory mode bits cannot establish a private Unix socket path.
            if os.name == "nt":
                self.assertNotIn("-S", run.call_args.args[0])
            else:
                self.assertIn("-oControlPersist=90", run.call_args.args[0])
            self.assertIn("-oStrictHostKeyChecking=yes", run.call_args.args[0])
            run.return_value.stdout = b'{"attempts":[]}'
            probe("win", "python", "windows.py", Windows)
            self.assertEqual(run.call_args.kwargs["timeout"], 25)
            self.assertNotIn("-S", run.call_args.args[0])

    def test_errors_are_distinct(self):
        import subprocess

        from panel.snapshot import probe

        with (
            patch("panel.snapshot.mini_options", return_value=[]),
            patch("panel.snapshot.subprocess.run") as run,
        ):
            for exception, code in [
                (subprocess.TimeoutExpired("ssh", 60), "timeout"),
                (subprocess.CalledProcessError(255, "ssh"), "ssh"),
                (subprocess.CalledProcessError(1, "ssh"), "command"),
                (OSError(), "local"),
                (None, "invalid"),
            ]:
                run.side_effect = exception
                run.return_value.stdout = b"bad data"
                self.assertEqual(probe("mac-mini", "python", "mini.py", Mini)[1], code)
