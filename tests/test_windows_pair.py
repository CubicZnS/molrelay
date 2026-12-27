"""Synthetic slots only. Real loopback HTTP, no Windows, SSH or Gaussian."""

import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import Mock, call, patch

from molrelay import operator_ui
from molrelay.__main__ import parser
from molrelay.batches import Batch, BatchStep, Budget
from molrelay.client import Rejected
from molrelay.contracts import (
    BALANCED_CLAIM_PATH,
    WINDOWS_CLAIM_PATH,
    BalancedClaim,
    Claim,
    Submission,
    WindowsClaim,
    uid,
)
from molrelay.deck import Quantum
from molrelay.gworker import cycle
from molrelay.local import local_queue
from molrelay.quantum import _terminate_tree
from panel.mini import queue
from panel.snapshot import Mini, Windows, merge
from panel.windows import inspect_worker

GIB = 1024**3
CAPACITY = {
    "logical_cpu": 16,
    "total_memory_bytes": 32 * GIB,
    "available_bytes": 28 * GIB,
    "free_disk_bytes": 50 * GIB,
}


def poll(name, **changes):
    claim = Claim(worker=name, engine="gaussian-v1", attempt=uid())
    return WindowsClaim(claim=claim, **(CAPACITY | changes))


class WindowsPairTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch("molrelay.gworker.commit_snapshot", return_value=(48 * GIB, None, 0))
        )
        self.db = self.root / "queue.sqlite"
        self.op, self.node = self.enterContext(local_queue(self.db))
        self.job = Quantum.model_validate_json(
            Path("examples/quantum/water.json").read_bytes()
        ).model_copy(update={"cores": 8, "memory_gb": 12})

    def submit(self, **changes):
        body = Submission(job=self.job.model_copy(update=changes))
        self.op.request("/jobs", body)
        return body.id

    def batch(self, limit):
        batch = Batch(
            label="Synthetic pair",
            budget=Budget(max_jobs=2, max_parallel=limit),
            steps=[BatchStep(key=k, job=self.job) for k in ("a", "b")],
        )
        self.op.request("/batches", batch)
        return batch.id

    def test_balanced_masks_keep_siblings_together_and_restore(self):
        from molrelay.winpair import partition, slot_affinity

        cpus = list(range(16))
        layout = [(i, i // 2 if i < 12 else i, int(i < 12)) for i in cpus]
        left = partition(layout, cpus, "win01", 8)
        right = partition(layout, cpus, "win02", 8)
        self.assertEqual(left, [0, 1, 4, 5, 8, 9, 12, 14])
        self.assertEqual(sorted(left + right), cpus)
        self.assertEqual(partition(layout, cpus, "win01", 9), cpus)
        self.assertEqual(partition(layout, cpus[:12], "win02", 8), cpus[:12])
        self.assertEqual(partition(layout[:-1], cpus[:-1], "win01", 4), cpus[:-1])
        with (
            patch("molrelay.winpair.topology", return_value=layout),
            patch("molrelay.winpair.psutil.Process") as process,
        ):
            affinity = process.return_value.cpu_affinity
            affinity.return_value = cpus
            with self.assertRaises(TimeoutError), slot_affinity("win01", 8):
                raise TimeoutError
            self.assertEqual(affinity.call_args_list, [call(), call(left), call(cpus)])

    def test_cross_session_peer_requires_fresh_identity_and_live_memory(self):
        import os

        import psutil

        from molrelay.winpair import peer_usage

        claim = poll("win01").claim
        slot = self.root / "primary"
        slot.mkdir()
        (slot / "pending.json").write_text(claim.model_dump_json())
        proof = slot / "handover-processes.json"
        proc = Mock(pid=42, info={"name": "l502.exe"})
        proc.cwd.side_effect = psutil.AccessDenied()
        proc.create_time.return_value = 123.5
        proc.memory_info.return_value.private = 10 * GIB
        with patch("molrelay.winpair.psutil.process_iter", return_value=[proc]):

            def used():
                return peer_usage(self.root / "secondary", "win02")[1]

            self.assertEqual(used(), 0)
            for attempt, born, expected in [
                (uid(), 123.5, 0),
                (claim.attempt, 123.4, 0),
                (claim.attempt, 123.5, 10 * GIB),
            ]:
                proof.write_text(json.dumps({"attempt": attempt, "processes": {"42": born}}))
                self.assertEqual(used(), expected)
            os.utime(proof, (0, 0))
            self.assertEqual(used(), 0)
            proc.cwd.side_effect = None
            proc.cwd.return_value = str(self.root / "wrong")
            self.assertEqual(used(), 0)

    def test_managed_pagefile_credit_is_bounded_by_previous_peak_and_disk(self):
        from molrelay.winpair import commit_budget, managed_volume

        managed_volume.cache_clear()
        self.addCleanup(managed_volume.cache_clear)
        with patch("molrelay.winpair.subprocess.run") as probe:
            probe.return_value.stdout = b"C:\\\r\n"
            self.assertEqual(managed_volume(), "C:\\")
        free = 12 * GIB
        self.assertEqual(commit_budget(free, 3 * GIB, 100 * GIB), 15 * GIB)
        self.assertEqual(commit_budget(free, 10 * GIB, 100 * GIB), free + 3328 * 1024**2)
        self.assertEqual(commit_budget(free, 3 * GIB, 8 * GIB), free)
        self.assertEqual(commit_budget(free, -2 * GIB, 100 * GIB), free)
        self.assertEqual(commit_budget(GIB, 3 * GIB, 100 * GIB), GIB)

    def test_commit_guard_counts_reserved_peer_only_once(self):
        self.submit()
        self.submit()
        a, b = [
            BalancedClaim(**poll(name).model_dump(), commit_free_bytes=24 * GIB)
            for name in ("win01", "win02")
        ]
        self.assertIsNotNone(self.node.request(BALANCED_CLAIM_PATH, a))
        self.assertIsNone(self.node.request(BALANCED_CLAIM_PATH, b))
        b.commit_free_bytes = 15 * GIB
        b.peer_private_bytes = 14 * GIB
        b.peer_attempt = uid()
        self.assertIsNone(self.node.request(BALANCED_CLAIM_PATH, b))
        b.peer_attempt = a.claim.attempt
        self.assertIsNotNone(self.node.request(BALANCED_CLAIM_PATH, b))
        b.commit_free_bytes = 0
        self.assertIsNotNone(self.node.request(BALANCED_CLAIM_PATH, b))

    def test_observed_pair_can_overlap_but_pressure_defers_assignment(self):
        self.submit()
        self.submit()
        primary = BalancedClaim(**poll("win01").model_dump(), commit_free_bytes=28 * GIB)
        self.node.request(BALANCED_CLAIM_PATH, primary)
        peer = BalancedClaim(
            **poll("win02").model_dump(),
            commit_free_bytes=14 * GIB,
            peer_attempt=primary.claim.attempt,
            peer_private_bytes=int(13.74 * GIB),
        )
        self.assertIsNone(self.node.request(BALANCED_CLAIM_PATH, peer))
        peer.commit_free_bytes = int(14.90 * GIB)
        self.assertIsNotNone(self.node.request(BALANCED_CLAIM_PATH, peer))

    def test_upgrade_drains_only_new_legacy_polls(self):
        self.submit()
        old = poll("win01")
        ticket = self.node.request("/claim", old.claim)
        self.db.with_name("windows-v2.required").touch()
        self.assertEqual(self.node.request("/claim", old.claim), ticket)
        self.assertEqual(
            self.node.request("/jobs/" + ticket["id"] + "/heartbeat", old.claim)["state"],
            "running",
        )
        for path, body in [
            ("/claim", poll("win01").claim),
            (WINDOWS_CLAIM_PATH, poll("win02")),
        ]:
            with self.assertRaises(Rejected) as refused:
                self.node.request(path, body)
            self.assertEqual(refused.exception.status, 426)
        self.submit()
        b = BalancedClaim(**poll("win02").model_dump(), commit_free_bytes=40 * GIB)
        self.assertIsNotNone(self.node.request(BALANCED_CLAIM_PATH, b))

    def test_concurrent_claims_and_independent_cancellation(self):
        batch = self.batch(2)
        gate = Barrier(2)
        requests = [poll(name) for name in ("win01", "win02")]

        def claim(body):
            gate.wait(timeout=5)
            return self.node.request(WINDOWS_CLAIM_PATH, body)

        with ThreadPoolExecutor(2) as pool:
            left, right = pool.map(claim, requests)
        self.assertNotEqual(left["id"], right["id"])
        self.assertEqual(self.op.request(f"/batches/{batch}")["counts"], {"running": 2})
        # A lost response must replay the exact ticket even under memory pressure.
        replay = requests[1].model_copy(update={"available_bytes": 0})
        self.assertEqual(self.node.request(WINDOWS_CLAIM_PATH, replay), right)
        with (
            patch.object(operator_ui, "_windows_cleanup", return_value={"ok": True}) as clean,
            patch.object(Path, "home", return_value=self.root),
        ):
            operator_ui.cancel_job(self.op, right["id"])
            clean.assert_called_once_with(right["id"])
        for ticket, request, state in zip((left, right), requests, ("running", "cancelled")):
            self.assertEqual(
                self.node.request(f"/jobs/{ticket['id']}/heartbeat", request.claim)["state"],
                state,
            )

    def test_late_helper_cleanup_does_not_match_peer_pid_prefix(self):
        parent = Mock(pid=123)
        own, peer = Mock(pid=111), Mock(pid=222)
        own.info = {"name": "l502.exe", "cmdline": [r"C:\scratch\Gau-123.inp"]}
        peer.info = {"name": "l502.exe", "cmdline": ["Gau-1234.inp"]}
        peer.cwd.return_value = str(self.root / "other")
        with (
            patch("molrelay.quantum.psutil.Process") as process,
            patch("molrelay.quantum.psutil.process_iter", side_effect=[[own, peer], [peer]]),
            patch("molrelay.quantum.time.sleep"),
        ):
            process.return_value.children.return_value = []
            _terminate_tree(parent, self.root / "attempt")
        own.kill.assert_called_once()
        peer.kill.assert_not_called()

    def test_no_fallback_to_unguarded_claim_on_old_controller(self):
        with (
            patch("molrelay.gworker.resources", return_value=CAPACITY),
            patch.object(self.node, "request", side_effect=Rejected(404)) as request,
            self.assertRaises(Rejected),
        ):
            cycle(
                self.node,
                self.root / "second",
                "win02",
                Path("unused"),
                dual=True,
                runner=self.fail,
            )
        request.assert_called_once()
        self.assertEqual(request.call_args.args[0], BALANCED_CLAIM_PATH)

    def test_stale_peer_keeps_reservation_until_fenced(self):
        import sqlite3
        from contextlib import closing

        self.submit(memory_gb=16)
        second = self.submit(memory_gb=16)
        first = self.node.request(WINDOWS_CLAIM_PATH, poll("win02"))
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE jobs SET updated=0 WHERE state='running'")
        self.assertIsNone(self.node.request(WINDOWS_CLAIM_PATH, poll("win01")))
        with patch.object(operator_ui, "_start_windows_worker") as start:
            # The node itself remains fresh. Recovery must never start win02.
            result = operator_ui.recover_all(self.op)
            self.assertEqual(result["count"], 1)
            start.assert_not_called()
        self.assertEqual(self.node.request(WINDOWS_CLAIM_PATH, poll("win01"))["id"], second)
        self.assertEqual(self.op.request("/jobs/" + first["id"])["state"], "failed")

    def test_batch_cleanup_targets_both_slots(self):
        batch = self.batch(2)
        ids = [
            self.node.request(WINDOWS_CLAIM_PATH, poll(name))["id"]
            for name in ("win01", "win02")
        ]
        with (
            patch.object(
                operator_ui, "_windows_cleanup", return_value={"ok": True, "removed": 1}
            ) as clean,
            patch.object(Path, "home", return_value=self.root),
        ):
            result = operator_ui.cancel_batch(self.op, batch)
        self.assertEqual(clean.call_args_list, [call(job_id) for job_id in ids])
        self.assertEqual(result["cleanup"]["removed"], 2)

    def test_legacy_primary_and_secondary_share_limits(self):
        first = self.submit(memory_gb=16)
        oversized = self.submit(memory_gb=16)
        too_many = self.submit(cores=9, memory_gb=8)
        fits = self.submit(memory_gb=8)
        self.assertEqual(self.node.request("/claim", poll("win01").claim)["id"], first)
        self.assertIsNone(self.node.request("/claim", poll("win01").claim))
        self.assertEqual(self.node.request(WINDOWS_CLAIM_PATH, poll("win02"))["id"], fits)
        for job in (oversized, too_many):
            self.assertEqual(self.op.request(f"/jobs/{job}")["state"], "queued")

    def test_secondary_first_blocks_oversubscribed_legacy_primary(self):
        self.submit(memory_gb=16)
        self.submit(memory_gb=16)
        self.node.request(WINDOWS_CLAIM_PATH, poll("win02"))
        self.assertIsNone(self.node.request("/claim", poll("win01").claim))

    def test_batch_limit_survives_dual_mode(self):
        self.batch(1)
        self.node.request(WINDOWS_CLAIM_PATH, poll("win01"))
        self.assertIsNone(self.node.request(WINDOWS_CLAIM_PATH, poll("win02")))

    def test_guard_before_assignment_and_explicit_opt_in(self):
        job = self.submit()
        self.assertFalse(parser().parse_args(["worker"]).dual)
        with self.assertRaises(ValueError):
            cycle(self.node, self.root / "idle", "win02", Path("unused"))
        with self.assertRaises(Rejected) as refused:
            self.node.request("/claim", poll("win02").claim)
        self.assertEqual(refused.exception.status, 422)
        for limit in (
            {"available_bytes": 15 * GIB},
            {"free_disk_bytes": 3 * GIB},
            {"logical_cpu": 7},
            {"total_memory_bytes": 17 * GIB, "available_bytes": 17 * GIB},
        ):
            with (
                self.subTest(limit=limit),
                patch("molrelay.gworker.resources", return_value=CAPACITY | limit),
            ):
                self.assertIsNone(
                    cycle(
                        self.node,
                        self.root / "idle",
                        "win02",
                        Path("unused"),
                        dual=True,
                        runner=self.fail,
                    )
                )
                self.assertEqual(self.op.request(f"/jobs/{job}")["state"], "queued")

    def test_probe_matches_both_slots_and_rejects_crossed_attempts(self):
        self.batch(2)
        for name in ("win01", "win02"):
            request = poll(name)
            ticket = self.node.request(WINDOWS_CLAIM_PATH, request)
            folder = self.root / name / request.claim.attempt
            (folder / "run").mkdir(parents=True)
            (folder.parent / "pending.json").write_text(request.claim.model_dump_json())
            (folder / "ticket.json").write_text(json.dumps(ticket))
            (folder / "run/execution.json").write_text('{"elapsed_s":10}')
        mini = Mini.model_validate({"api": True, **queue(self.db)})
        self.assertEqual(set(mini.workers), {"win01", "win02"})
        win = Windows.model_validate({"attempts": inspect_worker(self.root)})
        self.assertEqual(len(win.attempts), 2)
        self.assertEqual(
            [j["state"] for j in merge(mini, win)["mini"]["jobs"]], ["returning"] * 2
        )
        for entry in win.attempts:
            entry.worker = "win02" if entry.worker == "win01" else "win01"
        self.assertEqual(
            [j["state"] for j in merge(mini, win)["mini"]["jobs"]], ["claimed"] * 2
        )
