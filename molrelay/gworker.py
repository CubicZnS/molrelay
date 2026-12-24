"""Pull-based Gaussian worker. Durable attempts mirror the screening worker."""

from __future__ import annotations

import shutil
import sqlite3
import sys
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Literal

from .client import Client, Rejected
from .contracts import Claim, Delivery, Result, Ticket, digest, uid
from .deck import Quantum
from .quantum import deliver, prepare, run_local
from .worker import save

Runner = Callable[[Path, Path, str, int, Callable[[], bool] | None], str]
ErrorCode = Literal["invalid_molecule", "no_minimum", "engine_failed", "timeout", "interrupted"]


def _finish(api: Client, ticket: Ticket, body: Delivery) -> str:
    try:
        return api.request(f"/jobs/{ticket.id}/finish", body)["state"]
    except Rejected as exc:
        if exc.status == 409:
            return "closed"
        raise


def _error(ticket: Ticket, claim: Claim, code: ErrorCode) -> Delivery:
    return Delivery(**claim.model_dump(), result=Result(error=code))


def _deliver(api: Client, ticket: Ticket, claim: Claim, folder: Path) -> str:
    """Deliver an already executed attempt. ValueError becomes engine_failed."""
    try:
        reply = deliver(api, folder)
    except Rejected as exc:
        if exc.status == 409:
            return "closed"
        raise
    except ValueError:
        body = _error(ticket, claim, "engine_failed")
        save(folder / "delivery.json", body)
        return _finish(api, ticket, body)
    return str(reply.get("state", "succeeded"))


def cycle(
    api: Client,
    root: Path,
    worker: str,
    exe: Path,
    mode: str = "files",
    timeout: int = 604800,
    runner: Runner = run_local,
) -> str | None:
    """Claim and execute at most one gaussian-v1 job.

    Every claim is an attempt record on disk. A restart after the process may have
    started never launches it again: it either delivers completed files or reports
    interrupted. An outbox entry is retried before any new claim.
    """
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    pending = root / "pending.json"
    if not pending.exists():
        if shutil.disk_usage(root).free < 100_000_000:
            raise RuntimeError("Less than 100 MB available. Worker stopped before claiming.")
        save(
            pending,
            Claim(
                engine="gaussian-v1",
                worker=worker,
                attempt=uid(),
                capabilities=["electronic-v1"],
            ),
        )
    claim = Claim.model_validate_json(pending.read_bytes())
    if "electronic-v1" not in claim.capabilities:
        claim = claim.model_copy(update={"capabilities": ["electronic-v1"]})
        save(pending, claim)
    folder = root / claim.attempt
    ticket_path = folder / "ticket.json"
    assignment = folder / "assignment.json"
    outbox = folder / "delivery.json"
    fresh = not ticket_path.exists()

    if fresh:
        try:
            response = api.request("/claim", claim)
        except Rejected as exc:
            if exc.status != 409:
                raise
            pending.unlink()
            return "closed"
        if response is None:
            return None
        ticket = Ticket.model_validate(response)
        if (ticket.worker, ticket.attempt, ticket.engine) != (
            claim.worker,
            claim.attempt,
            claim.engine,
        ):
            raise ValueError("Claim mismatch")
        if not isinstance(ticket.job, Quantum):
            raise ValueError("Not a Gaussian assignment")
        folder.mkdir(mode=0o700, exist_ok=True)
        save(ticket_path, ticket)
        save(assignment, claim)
        run = folder / "run"
        if not run.exists():
            prepare(ticket.job, run)
    else:
        ticket = Ticket.model_validate_json(ticket_path.read_bytes())
        if not assignment.exists():
            save(assignment, claim)

    if outbox.exists():
        state = _finish(api, ticket, Delivery.model_validate_json(outbox.read_bytes()))
        pending.unlink()
        return state

    run = folder / "run"
    if not fresh:
        # The process may have started before the previous worker died. Never
        # launch it again: deliver finished files, otherwise report interrupted.
        if (run / "execution.json").exists():
            state = _deliver(api, ticket, claim, folder)
            pending.unlink()
            return state
        body = _error(ticket, claim, "interrupted")
        save(outbox, body)
        state = _finish(api, ticket, body)
        pending.unlink()
        return state

    def heartbeat() -> bool:
        try:
            return api.request(f"/jobs/{ticket.id}/heartbeat", claim)["state"] == "running"
        except Rejected as exc:
            if exc.status == 409:
                return False
            raise

    try:
        runner(run, exe, mode, timeout, heartbeat)
    except RuntimeError as exc:
        process = str(exc)
        if process == "cancelled":
            pending.unlink()
            return "closed"
        body = _error(ticket, claim, "timeout" if process == "timeout" else "engine_failed")
        save(outbox, body)
        state = _finish(api, ticket, body)
        pending.unlink()
        return state
    except ValueError:
        body = _error(ticket, claim, "engine_failed")
        save(outbox, body)
        state = _finish(api, ticket, body)
        pending.unlink()
        return state

    state = _deliver(api, ticket, claim, folder)
    pending.unlink()
    return state


def work(
    api: Client,
    base: Path,
    worker: str,
    exe: Path,
    mode: str = "files",
    timeout: int = 604800,
    once: bool = False,
) -> None:
    Claim(engine="gaussian-v1", worker=worker, attempt=uid())
    identity = f"{api.host}:{api.port}:{worker}:gaussian-v1"
    root = base / digest(identity)[:20]
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(root / "worker.sqlite", timeout=0)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            raise RuntimeError("Worker directory is in use or inaccessible") from exc
        print(f"Gaussian worker {worker}: timeout_s={timeout}", file=sys.stderr, flush=True)
        delay = 2
        while True:
            try:
                state = cycle(api, root, worker, exe, mode, timeout)
                if state:
                    print(f"Attempt: {state}", file=sys.stderr, flush=True)
                if once:
                    return
                delay = 2
                if not state:
                    time.sleep(5)
            except OSError:
                if once:
                    raise
                print(
                    f"Transport or disk unavailable. Retry in {delay}s.",
                    file=sys.stderr,
                    flush=True,
                )
                time.sleep(delay)
                delay = min(delay * 2, 60)
