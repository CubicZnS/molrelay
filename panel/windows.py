"""Observe Windows Gaussian slots without opening logs or changing attempts."""

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

import psutil


def progress(path: Path) -> dict:
    if not path.is_file():
        return {}
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - 32768))
        for line in reversed(stream.read(32768).splitlines()):
            try:
                record = json.loads(line)
            except ValueError:  # The worker may still be appending the newest line.
                continue
            return {
                "phase": record.get("phase"),
                "step": record.get("optimization_step"),
                "energy": record.get("scf_energy_hartree"),
                "cycle": record.get("scf_cycle"),
            }
    return {}


def observe(pending: Path) -> dict | None:
    claim = json.loads(pending.read_bytes())
    attempt = claim["attempt"]
    if (
        claim["worker"] not in ("win01", "win02")
        or claim["engine"] != "gaussian-v1"
        or not re.fullmatch("[a-f0-9]{32}", attempt)
    ):
        return None
    folder = pending.parent / attempt
    if not (folder / "ticket.json").is_file():
        return None  # Workers retain a pending ID while polling an empty queue.
    ticket = json.loads((folder / "ticket.json").read_bytes())
    if ticket["attempt"] != attempt or ticket["worker"] != claim["worker"]:
        return None
    run = folder / "run"
    record = {"id": ticket["id"], "attempt": attempt, "worker": claim["worker"]}
    if (run / "execution.json").is_file():
        execution = json.loads((run / "execution.json").read_bytes())
        record.update(
            state="returning",
            seconds=execution.get("elapsed_s"),
            started=execution.get("started_at"),
            finished=execution.get("finished_at"),
            events=execution.get("scf_events"),
        )
    else:
        started = json.loads((run / "started.json").read_bytes())
        process = psutil.Process(started["pid"])
        start = datetime.fromisoformat(started["started_at"]).timestamp()
        # Never infer a live calculation from an old PID or a growing file alone.
        if (
            process.name().lower() != "g16.exe"
            or abs(process.create_time() - start) > 10
            or Path(process.cwd()) != run
            or not process.is_running()
        ):
            return None
        record.update(
            state="running",
            started=started["started_at"],
            seconds=max(0, int(time.time() - start)),
        )
    return {**record, **progress(run / "progress.jsonl")}


def inspect_worker(root: Path) -> list[dict]:
    records = []
    for pending in root.glob("*/pending.json"):
        try:
            record = observe(pending)
            if record:
                records.append(record)
        except (psutil.Error, OSError, KeyError, ValueError, TypeError):
            continue
    return records


if __name__ == "__main__":
    root = Path(os.environ["LOCALAPPDATA"]) / "MolRelay" / "worker"
    print(json.dumps({"attempts": inspect_worker(root)}, allow_nan=False))
