"""Ephemeral loopback deployment for demos and integration tests."""

import secrets
import socket
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import uvicorn

from .client import Client
from .contracts import Job, Result, Submission
from .controller import create_app
from .worker import work


@contextmanager
def local_queue(db: Path):
    roles = [secrets.token_urlsafe(32) for _ in range(2)]
    app = create_app(db, *roles)
    server = uvicorn.Server(
        uvicorn.Config(app, access_log=False, log_level="error", proxy_headers=False, ws="none")
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("Local controller did not start")
                time.sleep(0.01)
            yield Client(url, roles[0]), Client(url, roles[1])
        finally:
            server.should_exit = True
            thread.join(10)


def calculate(job: Job) -> tuple[str, Result]:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        with local_queue(base / "queue.sqlite") as (op, node):
            submission = Submission(job=job)
            op.request("/jobs", submission)
            work(node, base / "worker", "demo", True)
            return submission.id, Result.model_validate(
                op.request(f"/jobs/{submission.id}/result")
            )
