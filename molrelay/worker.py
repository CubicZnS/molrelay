"""Pull and run one bounded calculation. Disk state survives a lost acknowledgement."""

import os
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel

from .client import Client, Rejected
from .contracts import Claim, Delivery, Result, Ticket, digest, uid


def save(path: Path, data: BaseModel):
    tmp = path.with_suffix(".tmp")
    with tmp.open("wb") as out:
        out.write(data.model_dump_json().encode())
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(path)


def child(folder: Path):
    from .chemistry import screen

    ticket = Ticket.model_validate_json((folder / "ticket.json").read_bytes())
    from .contracts import Job

    if not isinstance(ticket.job, Job):
        raise TypeError("Wrong engine")
    result = screen(ticket.job)
    save(folder / "result.json", result)


def execute(api: Client, ticket: Ticket, folder: Path, timeout: float = 300) -> Result:
    claim = Claim(worker=ticket.worker, attempt=ticket.attempt)
    started = time.monotonic()
    next_heartbeat = started + 5
    # No secrets in command arguments. The child reads a validated local ticket.
    with subprocess.Popen(
        [sys.executable, "-m", "molrelay.worker", str(folder.resolve())],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as proc:
        try:
            while proc.poll() is None:
                now = time.monotonic()
                if now - started >= timeout:
                    return Result(error="timeout")
                if now >= next_heartbeat:
                    next_heartbeat = now + 5
                    try:
                        state = api.request(f"/jobs/{ticket.id}/heartbeat", claim)
                        if state["state"] != "running":
                            return Result(error="interrupted")
                    except OSError:
                        pass
                time.sleep(0.15)
            result = folder / "result.json"
            if proc.returncode or not result.exists():
                return Result(error="engine_failed")
            return Result.model_validate_json(result.read_bytes())
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def cycle(api: Client, root: Path, worker: str) -> str | None:
    pending = root / "pending.json"
    if not pending.exists() and shutil.disk_usage(root).free < 100_000_000:
        raise RuntimeError("Less than 100 MB available. Worker stopped before claiming.")
    if not pending.exists():
        save(pending, Claim(worker=worker, attempt=uid()))
    claim = Claim.model_validate_json(pending.read_bytes())
    folder = root / claim.attempt
    record = folder / "ticket.json"
    output = folder / "result.json"
    if record.exists():
        ticket = Ticket.model_validate_json(record.read_bytes())
        if not output.exists():
            # A crash after launch leaves uncertain process state. Do not relaunch.
            save(output, Result(error="interrupted"))
    else:
        try:
            response = api.request("/claim", claim)
        except Rejected as exc:
            if exc.status != 409:
                raise
            pending.unlink()
            return "closed"
        if response is None:
            # Reuse the same attempt while idle to avoid constant disk writes.
            if shutil.disk_usage(root).free < 100_000_000:
                pending.unlink()
                raise RuntimeError("Less than 100 MB available. Worker stopped while idle.")
            return None
        ticket = Ticket.model_validate(response)
        if (ticket.worker, ticket.attempt) != (claim.worker, claim.attempt):
            raise ValueError("Claim mismatch")
        folder.mkdir(mode=0o700, exist_ok=True)
        save(record, ticket)
        result = execute(api, ticket, folder)
        save(output, result)
    payload = Delivery(
        **claim.model_dump(), result=Result.model_validate_json(output.read_bytes())
    )
    try:
        state = api.request(f"/jobs/{ticket.id}/finish", payload)["state"]
    except Rejected as exc:
        if exc.status != 409:
            raise
        # A cancellation or fenced attempt must never overwrite the controller.
        state = "closed"
    pending.unlink()
    return state


def work(api: Client, base: Path, worker: str, once: bool = False):
    Claim(worker=worker, attempt=uid())
    identity = f"{api.host}:{api.port}:{worker}"
    root = base / digest(identity)[:20]
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    # The OS releases SQLite's lock on crash. Never share this directory via sync.
    with closing(sqlite3.connect(root / "worker.sqlite", timeout=0)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            raise RuntimeError("Worker directory is in use or inaccessible") from exc
        delay = 2
        while True:
            try:
                state = cycle(api, root, worker)
                if state:
                    print(f"Attempt: {state}", file=sys.stderr, flush=True)
                if once:
                    return state
                delay = 2
                if not state:
                    time.sleep(5)
            except OSError as exc:
                if once:
                    raise
                print(
                    f"Transport or disk unavailable ({type(exc).__name__}). Retry in {delay}s.",
                    file=sys.stderr,
                    flush=True,
                )
                time.sleep(delay)
                delay = min(delay * 2, 60)


if __name__ == "__main__":
    child(Path(sys.argv[1]))
