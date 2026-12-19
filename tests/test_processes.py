"""Separate processes, fresh imports and real HTTP, including the Windows spawn model."""

import json
import multiprocessing
import tempfile
import unittest
from pathlib import Path

from molrelay.client import Client
from molrelay.contracts import Result, Submission, plan
from molrelay.local import local_queue
from molrelay.worker import work


def remote_worker(port, worker_role, base):
    api = Client(f"http://127.0.0.1:{port}", worker_role)
    if work(api, base, "windows", once=True) != "succeeded":
        raise RuntimeError("No result")


def remote_controller(path, pipe):
    with local_queue(path) as (op, node):
        pipe.send((op.port, op.secret, node.secret))
        pipe.poll(90)
    pipe.close()


class ProcessTest(unittest.TestCase):
    def test_three_roles(self):
        ctx = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote, local = ctx.Pipe()
            controller = ctx.Process(
                target=remote_controller, args=(root / "queue.sqlite", remote)
            )
            controller.start()
            remote.close()
            try:
                self.assertTrue(local.poll(30))
                port, operator_role, worker_role = local.recv()
                op = Client(f"http://127.0.0.1:{port}", operator_role)
                body = Submission(job=plan("aspirin", 16))
                op.request("/jobs", body)
                worker = ctx.Process(
                    target=remote_worker, args=(port, worker_role, root / "scratch")
                )
                worker.start()
                worker.join(50)
                if worker.is_alive():
                    worker.terminate()
                    worker.join()
                self.assertEqual(worker.exitcode, 0)
                result = Result.model_validate(op.request(f"/jobs/{body.id}/result"))
                self.assertEqual(
                    json.loads(result.files["summary.json"].text)["formula"], "C9H8O4"
                )
                self.assertEqual(op.request("/nodes")[0]["name"], "windows")
            finally:
                local.close()
                controller.join(10)
                if controller.is_alive():
                    controller.terminate()
                    controller.join()
            self.assertEqual(controller.exitcode, 0)
