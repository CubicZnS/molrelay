"""One panel-v1 refresh. Only local code selects SSH hosts, programs and probes."""

import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Progress(Strict):
    started: str | None = None
    finished: str | None = None
    events: int | None = None
    seconds: float | None = None
    energy: float | None = None
    phase: str | None = None
    cycle: int | None = None
    step: int | None = None


class Identity(Progress):
    id: str = Field(pattern="^[0-9a-f]{32}$")
    worker: str | None
    attempt: str | None = Field(default=None, pattern="^[0-9a-f]{32}$")


class Job(Identity):
    state: Literal[
        "queued", "waiting", "blocked", "running", "failed", "cancelled", "succeeded"
    ]
    name: str
    model: str
    resources: str | None = None
    error: str | None
    created: float
    updated: float
    age: int
    science: Literal["normal", "review", "error"] | None = None
    imaginary: int | None = None
    completed_attempt: str | None = Field(default=None, pattern="^[0-9a-f]{32}$")
    batch: str | None = None
    step: str | None = None
    recovered_from: str | None = Field(default=None, pattern="^[0-9a-f]{32}$")
    cubes: Literal["none", "density", "frontier", "density+frontier"] | None = None


class Attempt(Identity):
    state: Literal["running", "returning"]
    worker: Literal["win01", "win02"]
    attempt: str = Field(pattern="^[0-9a-f]{32}$")


class BatchSummary(Strict):
    id: str = Field(pattern="^[0-9a-f]{32}$")
    label: str = ""
    total: int = Field(ge=1)
    counts: dict[str, int] = Field(default_factory=dict)
    max_parallel: int = Field(ge=1, le=8)
    cancelled: bool = False


class Mini(Strict):
    api: bool
    jobs: list[Job] | None = None
    batches: list[BatchSummary] | None = None
    seen: int | None = None
    workers: dict[Literal["win01", "win02"], int] = Field(default_factory=dict)
    truncated: bool = False


class Windows(Strict):
    attempts: list[Attempt]


def merge(mini: Mini | None, win: Windows | None) -> dict:
    data = mini.model_dump() if mini else None
    attempts = win.attempts if win else []
    if data and data["jobs"] is not None:
        data["busy"] = False
        for job in data["jobs"]:
            attempt = job.pop("attempt")
            if job["state"] != "running":
                continue
            if job["worker"] in ("win01", "win02"):
                data["busy"] = True
            job["state"] = "stale" if job["age"] > 60 else "claimed"
            for live in attempts:
                if (live.worker, live.id, live.attempt) == (job["worker"], job["id"], attempt):
                    # Batch step names and Gaussian optimization steps are independent.
                    job.update(live.model_dump(exclude={"attempt", "step"}))
                    job["optimization_step"] = live.step
                    break
    return {
        "version": "panel-v1",
        "mini": data,
        "win": {"active": sum(a.state == "running" for a in attempts)} if win else None,
    }


def mini_options() -> list[str]:
    # The panel starts a fresh Python process on every refresh.
    folder = Path.home() / ".cache" / "molrelay-ssh"
    options = [
        "-C",
        "-oConnectTimeout=20",
        "-oServerAliveInterval=10",
        "-oServerAliveCountMax=3",
    ]
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if folder.is_symlink() or folder.stat().st_mode & 0o077 or len(bytes(folder)) > 52:
            return options
    except OSError:
        return options
    return options + ["-oControlMaster=auto", "-oControlPersist=90", "-S", str(folder / "%C")]


def probe[T: Strict](
    host: str, program: str, script: str, schema: type[T]
) -> tuple[T | None, str | None, float]:
    started = time.monotonic()
    mini = host == "mac-mini"
    options = mini_options() if mini else ["-oConnectTimeout=8"]
    try:
        reply = subprocess.run(
            [
                "/usr/bin/ssh",
                "-T",
                "-oBatchMode=yes",
                "-oStrictHostKeyChecking=yes",
                "-oClearAllForwardings=yes",
                *options,
                host,
                program,
            ],
            input=Path(__file__).with_name(script).read_bytes(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=60 if mini else 25,
        )
        return schema.model_validate_json(reply.stdout), None, time.monotonic() - started
    except subprocess.TimeoutExpired:
        error = "timeout"
    except subprocess.CalledProcessError as exc:
        error = "ssh" if exc.returncode == 255 else "command"
    except ValidationError:
        error = "invalid"
    except OSError:
        error = "local"
    return None, error, time.monotonic() - started


def snapshot() -> dict:
    with ThreadPoolExecutor(2) as pool:
        mac = pool.submit(
            probe,
            "mac-mini",
            '"$HOME/Library/Application Support/MolRelay/venv/bin/python" -IB -',
            "mini.py",
            Mini,
        )
        pc = pool.submit(
            probe, "win", r"D:\MolRelay\.venv\Scripts\python.exe -IB -", "windows.py", Windows
        )
        mini, error, elapsed = mac.result()
        if mini is not None and mini.jobs is None:
            error = "queue"
        return {
            **merge(mini, pc.result()[0]),
            "mini_error": error,
            "mini_seconds": round(elapsed, 2),
        }


if __name__ == "__main__":
    print(json.dumps(snapshot(), allow_nan=False))
