"""One panel-v1 refresh. Only local code selects SSH hosts, programs and probes."""

import json
import subprocess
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
    worker: Literal["win01"]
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
            if job["worker"] == "win01":
                data["busy"] = True
            job["state"] = "stale" if job["age"] > 60 else "claimed"
            for live in attempts:
                if (live.worker, live.id, live.attempt) == (job["worker"], job["id"], attempt):
                    job.update(live.model_dump(exclude={"attempt"}))
                    break
    return {
        "version": "panel-v1",
        "mini": data,
        "win": {"active": sum(a.state == "running" for a in attempts)} if win else None,
    }


def probe[T: Strict](host: str, program: str, script: str, schema: type[T]) -> T | None:
    try:
        reply = subprocess.run(
            [
                "/usr/bin/ssh",
                "-T",
                "-oBatchMode=yes",
                "-oStrictHostKeyChecking=yes",
                "-oClearAllForwardings=yes",
                "-oConnectTimeout=8",
                host,
                program,
            ],
            input=Path(__file__).with_name(script).read_bytes(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=25,
        )
        return schema.model_validate_json(reply.stdout)
    except (OSError, subprocess.SubprocessError, ValidationError):
        return None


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
        return merge(mac.result(), pc.result())


if __name__ == "__main__":
    print(json.dumps(snapshot(), allow_nan=False))
