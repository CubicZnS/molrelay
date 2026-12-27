"""Batch-v1 contract, dependency gating and recovery tests. Synthetic only."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path

from test_research import synthetic, water

from molrelay import batchcli
from molrelay.batchcli import (
    build_batch,
    choose_records,
    fetch_batch,
    from_conformers,
    from_sdf,
    mol_block,
    split_sdf,
)
from molrelay.batches import Batch, BatchStep, Budget, step_id
from molrelay.client import Rejected
from molrelay.contracts import Claim, Delivery, Recovery, RecoveryAll, Result, Strict, uid
from molrelay.deck import ELEMENTS, Quantum
from molrelay.gworker import cycle
from molrelay.local import local_queue
from molrelay.planner import PlanError

OLD_GEOMETRY = " 1 8 0 0 0 0\n 2 1 0 0 0 1\n 3 1 0 0 1 0"
SHIFT_ATOMS = (("O", 1.0, 0.0, 0.0), ("H", 1.0, 0.0, 1.0), ("H", 1.0, 1.0, 0.0))


def rows(atoms):
    return "\n".join(
        f"{i:2d} {ELEMENTS.index(symbol):2d} 0 {x:10.6f} {y:10.6f} {z:10.6f}"
        for i, (symbol, x, y, z) in enumerate(atoms, 1)
    )


def log_for(q, real_atoms=None):
    return synthetic(q).replace(OLD_GEOMETRY, rows(real_atoms or [a for a in q.atoms]))


def fake_runner(run, exe, mode, timeout, heartbeat):
    q = Quantum.model_validate_json((run / "request.json").read_bytes())
    (run / "job.log").write_text(log_for(q), encoding="latin1")
    (run / "job.chk").write_bytes(b"CHK")
    (run / "execution.json").write_text(
        json.dumps({"process": "exited", "returncode": 0, "elapsed_s": 0.1}),
        encoding="ascii",
    )
    return "normal"


class BatchContractTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.q = water("optfreq")

    def test_graph_validation(self):
        good = Batch(
            budget=Budget(max_jobs=2, max_parallel=1),
            steps=[
                BatchStep(key="a", job=self.q),
                BatchStep(key="b", job=water("sp"), after=["a"], geometry_from="a"),
            ],
        )
        self.assertEqual(len(good.steps), 2)
        for change in (
            {"steps": [BatchStep(key="a", job=self.q), BatchStep(key="a", job=self.q)]},
            {"steps": [BatchStep(key="a", job=self.q, after=["z"])]},
            {"steps": [BatchStep(key="a", job=self.q, after=["a"])]},
            {
                "steps": [
                    BatchStep(key="a", job=self.q, after=["b"]),
                    BatchStep(key="b", job=self.q, after=["a"]),
                ]
            },
            {"steps": [BatchStep(key="a", job=self.q, geometry_from="a")]},
            {"budget": Budget(max_jobs=1, max_parallel=1)},
            {
                "steps": [
                    BatchStep(key="a", job=self.q),
                    BatchStep(
                        key="b",
                        job=water("sp").model_copy(
                            update={
                                "atoms": (self.q.atoms[1], self.q.atoms[0], self.q.atoms[2])
                            }
                        ),
                        after=["a"],
                        geometry_from="a",
                    ),
                ]
            },
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                Batch.model_validate({**good.model_dump(), **change})

    def test_step_ids_are_deterministic(self):
        first = step_id("a" * 32, "root")
        self.assertEqual(first, step_id("a" * 32, "root"))
        self.assertRegex(first, r"^[0-9a-f]{32}$")
        self.assertNotEqual(first, step_id("b" * 32, "root"))

    def test_choose_records(self):
        self.assertEqual(choose_records(None, 5), [1, 2, 3, 4, 5])
        self.assertEqual(choose_records("1,3-5", 6), [1, 3, 4, 5])
        for bad in ("0", "7", "5-3", "1,1", "x", ""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                choose_records(bad, 6)

    def test_sdf_selection_and_embedded_conformer(self):
        from rdkit import Chem
        from rdkit.Chem import rdDistGeom

        mol = Chem.AddHs(Chem.MolFromSmiles("CCO"))
        params = rdDistGeom.ETKDGv3()
        params.randomSeed = 17
        ids = list(rdDistGeom.EmbedMultipleConfs(mol, 2, params))
        text = "".join(Chem.MolToMolBlock(mol, confId=i) + "$$$$\n" for i in ids)
        self.assertEqual(len(split_sdf(text)), 2)
        path = self.root / "ethanol.sdf"
        path.write_text(text, encoding="utf-8")
        candidates = from_sdf(path, "2", False, {"task": "sp", "charge": 0})
        self.assertEqual([(key, q.task) for key, q in candidates], [("r002", "sp")])
        with self.assertRaises(PlanError):
            from_sdf(path, "1", False, {"task": "ts", "charge": 0})
        with self.assertRaises(ValueError):
            choose_records("3", 2)
        with self.assertRaises(PlanError):
            mol_block("no end marker")

    def test_conformers_are_distinct_and_reproducible(self):
        first = from_conformers("CCO", 2, 1729, {"task": "sp"})
        second = from_conformers("CCO", 2, 1729, {"task": "sp"})
        self.assertEqual(len(first), 2)
        self.assertEqual(
            [q.model_dump() for _, q in first], [q.model_dump() for _, q in second]
        )
        self.assertNotEqual(first[0][1].atoms, first[1][1].atoms)
        with self.assertRaises(ValueError):
            from_conformers("CCO", 0, 1729, {"task": "sp"})

    def test_following_sp_depends_on_geometry(self):
        candidates = from_conformers("CCO", 1, 1729, {"task": "optfreq"})
        batch = build_batch(candidates, max_parallel=1, follow_basis="6-31G(d)", label="test")
        self.assertEqual([step.key for step in batch.steps], ["c001", "c001-sp"])
        child = batch.steps[1]
        self.assertEqual(child.after, ["c001"])
        self.assertEqual(child.geometry_from, "c001")
        self.assertEqual(child.job.task, "sp")
        self.assertEqual(batch.budget.max_jobs, 2)
        with self.assertRaises(ValueError):
            build_batch(candidates, max_jobs=1, follow_basis="6-31G(d)")

    def test_cli_build_is_local_and_writes_a_batch(self):
        out = self.root / "batch.json"

        def never_prompt(_role):
            raise AssertionError("build must not contact the controller")

        with redirect_stdout(StringIO()):
            batchcli.cli(
                [
                    "build",
                    "--smiles",
                    "CCO",
                    "--conformers",
                    "1",
                    "--follow-basis",
                    "6-31G(d)",
                    "--out",
                    str(out),
                ],
                never_prompt,
            )
        batch = Batch.model_validate_json(out.read_bytes())
        self.assertEqual([step.key for step in batch.steps], ["c001", "c001-sp"])
        self.assertEqual(batch.steps[1].after, ["c001"])


class BatchQueueTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.op, self.node = self.enterContext(local_queue(self.root / "queue.sqlite"))
        self.worker = self.root / "worker"
        self.exe = Path(r"D:\\G16W\\g16.exe")

    def make(self, max_parallel=1, follow=False):
        steps = [BatchStep(key="opt", job=water("optfreq"))]
        if follow:
            steps.append(
                BatchStep(
                    key="sp",
                    job=water("sp"),
                    after=["opt"],
                    geometry_from="opt",
                )
            )
        batch = Batch(
            label="test",
            budget=Budget(max_jobs=len(steps), max_parallel=max_parallel),
            steps=steps,
        )
        return batch, self.op.request("/batches", batch)

    def run_cycle(self, runner=fake_runner):
        return cycle(self.node, self.worker, "win", self.exe, runner=runner)

    def test_dependency_and_geometry_promotion(self):
        batch, view = self.make(follow=True)
        self.assertEqual(view["state"], "open")
        self.assertEqual(view["counts"], {"queued": 1, "waiting": 1})
        self.assertNotIn("steps", self.op.request("/batches")[0])
        root_id = step_id(batch.id, "opt")
        child_id = step_id(batch.id, "sp")
        self.assertEqual(view["steps"][1]["state"], "waiting")

        def shifted(run, exe, mode, timeout, heartbeat):
            q = Quantum.model_validate_json((run / "request.json").read_bytes())
            (run / "job.log").write_text(
                log_for(q, SHIFT_ATOMS if q.task == "optfreq" else None),
                encoding="latin1",
            )
            (run / "job.chk").write_bytes(b"CHK")
            (run / "execution.json").write_text(
                json.dumps({"process": "exited", "returncode": 0, "elapsed_s": 0.1}),
                encoding="ascii",
            )
            return "normal"

        self.assertEqual(self.run_cycle(shifted), "succeeded")
        view = self.op.request(f"/batches/{batch.id}")
        self.assertEqual(view["steps"][0]["scientific_status"], "normal")
        self.assertEqual(view["steps"][1]["state"], "queued")
        child = self.op.request(f"/jobs/{child_id}")
        self.assertEqual(child["job"]["atoms"][0][1:], [1.0, 0.0, 0.0])
        self.assertEqual(child["state"], "queued")
        self.assertEqual(child["blocked_reason"], None)

        self.assertEqual(self.run_cycle(fake_runner), "succeeded")
        view = self.op.request(f"/batches/{batch.id}")
        self.assertEqual(view["state"], "complete")
        self.assertEqual(view["missing"], [])
        self.assertEqual(self.op.request(f"/jobs/{root_id}")["state"], "succeeded")
        self.assertEqual(self.op.request(f"/jobs/{child_id}")["state"], "succeeded")
        fetched = fetch_batch(self.op, batch.id, self.root / "downloaded")
        self.assertEqual(fetched["downloaded"], ["opt", "sp"])
        self.assertEqual(fetched["missing"], [])
        self.assertTrue((self.root / "downloaded" / "sp" / "job.log").is_file())
        self.assertTrue((self.root / "downloaded" / "batch.json").is_file())

    def test_panel_snapshot_accepts_batch_states(self):
        from panel.mini import queue
        from panel.snapshot import Mini

        self.make(follow=True)
        snapshot = Mini.model_validate({"api": True, **queue(self.root / "queue.sqlite")})
        states = {job.state for job in snapshot.jobs or []}
        self.assertEqual(states, {"queued", "waiting"})

    def test_review_dependency_blocks_child(self):
        batch, _ = self.make(follow=True)

        def review(run, exe, mode, timeout, heartbeat):
            q = Quantum.model_validate_json((run / "request.json").read_bytes())
            (run / "job.log").write_text(
                log_for(q).replace(" Optimization completed.\n", ""),
                encoding="latin1",
            )
            (run / "job.chk").write_bytes(b"CHK")
            (run / "execution.json").write_text(
                json.dumps({"process": "exited", "returncode": 0, "elapsed_s": 0.1}),
                encoding="ascii",
            )
            return "normal"

        self.assertEqual(self.run_cycle(review), "succeeded")
        view = self.op.request(f"/batches/{batch.id}")
        self.assertEqual(view["steps"][0]["scientific_status"], "review")
        self.assertEqual(view["steps"][1]["state"], "blocked")
        self.assertEqual(view["steps"][1]["blocked_reason"], "dependency_review:opt")
        self.assertEqual(view["state"], "incomplete")
        self.assertIsNone(
            self.node.request(
                "/claim", Claim(engine="gaussian-v1", worker="win", attempt=uid())
            )
        )

    def test_failure_blocks_only_dependent_branch(self):
        batch = Batch(
            budget=Budget(max_jobs=3, max_parallel=1),
            steps=[
                BatchStep(key="a", job=water("optfreq")),
                BatchStep(key="a-sp", job=water("sp"), after=["a"], geometry_from="a"),
                BatchStep(key="b", job=water("optfreq")),
            ],
        )
        self.op.request("/batches", batch)
        self.assertEqual(
            self.run_cycle(lambda *args: (_ for _ in ()).throw(RuntimeError("timeout"))),
            "failed",
        )
        view = self.op.request(f"/batches/{batch.id}")
        by_key = {step["key"]: step for step in view["steps"]}
        self.assertEqual(by_key["a"]["error"], "timeout")
        self.assertEqual(by_key["a-sp"]["state"], "blocked")
        self.assertEqual(by_key["a-sp"]["blocked_reason"], "dependency_failed:a")
        self.assertEqual(by_key["b"]["state"], "queued")
        self.assertEqual(self.run_cycle(fake_runner), "succeeded")
        view = self.op.request(f"/batches/{batch.id}")
        self.assertEqual(view["state"], "incomplete")
        self.assertEqual({row["key"] for row in view["missing"]}, {"a", "a-sp"})

    def test_parallel_cap_skips_to_other_work(self):
        batch = Batch(
            budget=Budget(max_jobs=2, max_parallel=1),
            steps=[
                BatchStep(key="a", job=water("optfreq")),
                BatchStep(key="b", job=water("optfreq")),
            ],
        )
        self.op.request("/batches", batch)
        first = Claim(engine="gaussian-v1", worker="win", attempt=uid())
        ticket = self.node.request("/claim", first)
        self.assertIsNotNone(ticket)
        self.assertEqual(ticket["id"], step_id(batch.id, "a"))
        self.assertIsNone(
            self.node.request(
                "/claim", Claim(engine="gaussian-v1", worker="win", attempt=uid())
            )
        )
        # A saturated batch must not block an ordinary queued job.
        from molrelay.contracts import Submission

        standalone = Submission(job=water("optfreq"))
        self.op.request("/jobs", standalone)
        other = self.node.request(
            "/claim", Claim(engine="gaussian-v1", worker="win", attempt=uid())
        )
        self.assertEqual(other["id"], standalone.id)
        # Cancel the running batch item and confirm the queued step returns.
        self.op.request(f"/jobs/{ticket['id']}/cancel", Strict())
        after = self.node.request(
            "/claim", Claim(engine="gaussian-v1", worker="win", attempt=uid())
        )
        self.assertIsNotNone(after)
        self.assertEqual(after["id"], step_id(batch.id, "b"))

    def test_cancel_batch_keeps_delivered_prefix_and_fences_workers(self):
        _, _ = self.make(follow=True)
        claim = Claim(engine="gaussian-v1", worker="win", attempt=uid())
        ticket = self.node.request("/claim", claim)
        self.op.request(f"/jobs/{ticket['id']}/cancel", Strict())
        # Recreate a fresh batch to test the batch-cancel endpoint itself.
        batch2, view = self.make(follow=True)
        self.assertEqual(self.run_cycle(fake_runner), "succeeded")
        view = self.op.request(f"/batches/{batch2.id}")
        self.assertEqual(view["steps"][1]["state"], "queued")
        claim2 = Claim(engine="gaussian-v1", worker="win", attempt=uid())
        ticket2 = self.node.request("/claim", claim2)
        self.assertIsNotNone(ticket2)
        view = self.op.request(f"/batches/{batch2.id}/cancel", Strict())
        self.assertEqual(view["state"], "cancelled")
        self.assertEqual(view["counts"], {"succeeded": 1, "cancelled": 1})
        self.assertEqual(
            self.node.request(f"/jobs/{ticket2['id']}/heartbeat", claim2)["state"],
            "cancelled",
        )
        delivery = Delivery(**claim2.model_dump(), result=Result(error="timeout"))
        with self.assertRaises(Rejected) as caught:
            self.node.request(f"/jobs/{ticket2['id']}/finish", delivery)
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(
            self.op.request(f"/batches/{batch2.id}/cancel", Strict())["state"], "cancelled"
        )

    def test_idempotent_submit_and_reject_changed_body(self):
        batch, view = self.make(follow=True)
        again = self.op.request("/batches", batch)
        self.assertEqual(again["id"], batch.id)
        self.assertEqual(again["counts"], view["counts"])
        changed = batch.model_copy(update={"label": "other"})
        with self.assertRaises(Rejected) as caught:
            self.op.request("/batches", changed)
        self.assertEqual(caught.exception.status, 409)
        jobs = self.op.request("/jobs")
        entries = {row["step"]: row for row in jobs if row["batch"] == batch.id}
        self.assertEqual(set(entries), {"opt", "sp"})
        self.assertEqual(entries["sp"]["after"], ["opt"])
        self.assertEqual(entries["sp"]["state"], "waiting")
        with self.assertRaises(Rejected) as caught:
            self.op.request("/jobs", self._submission_for(batch, "opt"))
        self.assertEqual(caught.exception.status, 409)

    def _submission_for(self, batch, key):
        from molrelay.contracts import Submission

        return Submission(id=step_id(batch.id, key), job=batch.steps[0].job)

    def test_restart_persists_waiting_steps(self):
        db = self.root / "restart.sqlite"
        with local_queue(db) as (op, _):
            batch = Batch(
                budget=Budget(max_jobs=2, max_parallel=1),
                steps=[
                    BatchStep(key="a", job=water("optfreq")),
                    BatchStep(key="b", job=water("sp"), after=["a"], geometry_from="a"),
                ],
            )
            op.request("/batches", batch)
        with local_queue(db) as (op, node):
            view = op.request(f"/batches/{batch.id}")
            self.assertEqual(view["counts"], {"queued": 1, "waiting": 1})
            ticket = node.request(
                "/claim", Claim(engine="gaussian-v1", worker="win", attempt=uid())
            )
            self.assertEqual(ticket["id"], step_id(batch.id, "a"))
            self.assertEqual(
                node.request(
                    "/claim", Claim(engine="gaussian-v1", worker="win", attempt=uid())
                ),
                None,
            )

    def test_recover_step_creates_same_name_one_step_batch(self):
        batch, _ = self.make()
        old_id = step_id(batch.id, "opt")
        reply = self.op.request(f"/jobs/{old_id}/recover", Recovery(label="多构象批次"))
        self.assertEqual(reply["old"], old_id)
        self.assertEqual(reply["state"], "queued")
        self.assertNotEqual(reply["batch"], batch.id)
        self.assertNotEqual(reply["id"], old_id)
        old = self.op.request(f"/jobs/{old_id}")
        self.assertEqual((old["state"], old["error"]), ("failed", "recovered"))
        lifted = self.op.request(f"/batches/{reply['batch']}")
        self.assertEqual(lifted["label"], "多构象批次")
        self.assertEqual(lifted["budget"], {"max_jobs": 1, "max_parallel": 1})
        self.assertEqual(lifted["counts"], {"queued": 1})
        self.assertEqual(lifted["steps"][0]["key"], "opt")
        new = self.op.request(f"/jobs/{reply['id']}")
        self.assertEqual(new["job"], old["job"])
        self.assertEqual(new["batch"], reply["batch"])
        self.assertEqual(new["step"], "opt")
        self.assertEqual(new["recovered_from"], old_id)
        self.assertEqual(self.op.request("/batches")[0]["id"], reply["batch"])
        self.assertEqual(len(self.op.request("/batches")), 2)
        again = self.op.request(f"/jobs/{old_id}/recover", Recovery(label="另一个名字"))
        self.assertEqual(again, reply)
        self.assertEqual(len(self.op.request("/batches")), 2)
        self.assertEqual(self.op.request(f"/batches/{batch.id}")["state"], "incomplete")

    def test_recover_step_keeps_original_label_by_default(self):
        batch, _ = self.make()
        reply = self.op.request(f"/jobs/{step_id(batch.id, 'opt')}/recover", Recovery())
        lifted = self.op.request(f"/batches/{reply['batch']}")
        self.assertEqual(lifted["label"], "test")

    def test_recover_all_applies_batch_project_label(self):
        batch, _ = self.make()
        claim = Claim(engine="gaussian-v1", worker="win", attempt=uid())
        self.assertEqual(self.node.request("/claim", claim)["id"], step_id(batch.id, "opt"))
        with closing(sqlite3.connect(self.root / "queue.sqlite")) as db, db:
            db.execute("UPDATE jobs SET updated=0")
        reply = self.op.request("/recover-all", RecoveryAll(labels={batch.id: "自定义项目"}))
        self.assertEqual(reply["count"], 1)
        self.assertEqual(reply["recovered"][0]["old"], step_id(batch.id, "opt"))
        lifted = self.op.request(f"/batches/{reply['recovered'][0]['batch']}")
        self.assertEqual(lifted["label"], "自定义项目")

    def test_recovered_step_exposes_replacement_state_for_digest(self):
        batch, _ = self.make()
        old_id = step_id(batch.id, "opt")
        reply = self.op.request(f"/jobs/{old_id}/recover", Recovery(label="测试"))
        view = self.op.request(f"/batches/{batch.id}")
        step = next(item for item in view["steps"] if item["key"] == "opt")
        self.assertEqual(view["state"], "incomplete")
        self.assertEqual(step["state"], "failed")
        self.assertEqual(step["recovered_by"]["job_id"], reply["id"])
        self.assertEqual(step["recovered_by"]["state"], "queued")


if __name__ == "__main__":
    unittest.main()
