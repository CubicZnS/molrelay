"""Read-only controller probe, executed from stdin on the Mac mini."""

import json
import sqlite3
import time
from collections import Counter
from contextlib import closing
from http.client import HTTPConnection, HTTPException
from pathlib import Path

CLOSED_LIMIT = 200


def api_ready() -> bool:
    # The deployed controller challenges an unauthenticated nodes request.
    try:
        with closing(HTTPConnection("127.0.0.1", 8731, timeout=2)) as http:
            http.request("GET", "/nodes")
            return http.getresponse().status == 401
    except (OSError, HTTPException):
        return False


def summarize(row: sqlite3.Row, now: float) -> dict:
    job = json.loads(row["job"])
    item = {k: row[k] for k in ("id", "state", "worker", "created", "updated", "error")}
    item.update(batch=row["batch"], step=row["step"])
    if "recovered_from" in row.keys():  # noqa: SIM118 - sqlite3.Row iteration yields values
        item["recovered_from"] = row["recovered_from"]
    item["age"] = max(0, int(now - row["updated"]))
    if item["state"] == "running":
        item["attempt"] = row["attempt"]
    if job["version"] == "screen-v1":
        return dict(item, name="RDKit · MMFF", model=f"{job['samples']} conformers")
    item["cubes"] = job.get("cubes", "none")
    counts = Counter(atom[0] for atom in job["atoms"])
    elements = sorted(counts)
    if "C" in counts:
        elements = sorted(elements, key=lambda e: {"C": 0, "H": 1}.get(e, 2))
    formula = "".join(e + (str(counts[e]) if counts[e] > 1 else "") for e in elements)
    task = job["task"]
    label = {"optfreq": "Opt+Freq", "opt": "Opt", "freq": "Freq"}.get(task, task.upper())
    model = f"{job['method']}/{job['basis']}"
    if job.get("final_basis"):
        model += " -> " + job["final_basis"]
    if job.get("solvent"):
        model += " (SMD " + job["solvent"] + ")"
    item.update(
        name=f"{formula} · {label}",
        model=model,
        resources=f"{job['cores']} CPU / {job['memory_gb']} GB",
    )
    if row["state"] == "succeeded":
        item["completed_attempt"] = row["attempt"]
        result = json.loads(row["result"])
        summary = json.loads(result["files"]["summary.json"]["text"])
        analysis = summary["analysis"]
        execution = summary.get("execution") or {}
        item.update(
            science=analysis["status"],
            seconds=execution.get("elapsed_s"),
            started=execution.get("started_at"),
            finished=execution.get("finished_at"),
            events=execution.get("scf_events"),
        )
        for section in reversed(analysis.get("sections", [])):
            if section.get("scf_hartree") and "energy" not in item:
                item["energy"] = section["scf_hartree"][-1]
            if section.get("frequencies_cm_inverse") and "imaginary" not in item:
                item["imaginary"] = section["imaginary_modes"]
    return item


def queue(path: Path) -> dict:
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        now = time.time()
        workers = {
            name: max(0, int(now - seen))
            for name, seen in db.execute(
                "SELECT name,last_seen FROM nodes WHERE name IN ('win01','win02') "
                "AND engine='gaussian-v1'"
            )
        }
        jobs = [
            summarize(row, now)
            for row in db.execute(
                """SELECT * FROM jobs WHERE state IN ('running','queued','waiting')
               ORDER BY state DESC, rowid"""
            )
        ]
        closed = db.execute(
            """SELECT rowid AS position, * FROM jobs WHERE state NOT IN ('running','queued','waiting')
               ORDER BY updated DESC, rowid DESC LIMIT ?""",
            (CLOSED_LIMIT + 1,),
        )
        for _ in range(CLOSED_LIMIT):
            row = closed.fetchone()
            if row is None:
                break
            jobs.append(summarize(row, now))
        boundary = closed.fetchone()
        visible = Counter(job["batch"] for job in jobs if job.get("batch"))
        batches = []
        for batch_id in sorted(visible):
            row = db.execute(
                "SELECT body, cancelled FROM batches WHERE id=?", (batch_id,)
            ).fetchone()
            if row is None:
                continue
            try:
                body = json.loads(row["body"])
                budget = body.get("budget") or {}
                label = str(body.get("label") or "")
                parallel = int(budget.get("max_parallel") or 0)
            except (ValueError, TypeError, AttributeError):
                continue
            counts = {
                entry[0]: entry[1]
                for entry in db.execute(
                    "SELECT state, count(*) FROM jobs WHERE batch=? GROUP BY state", (batch_id,)
                )
            }
            # A history boundary must never split a visible research conversation.
            if boundary is not None and visible[batch_id] < sum(counts.values()):
                for extra in db.execute(
                    """SELECT * FROM jobs WHERE batch=? AND state NOT IN ('running','queued','waiting')
                       AND (updated, rowid) <= (?, ?)""",
                    (batch_id, boundary["updated"], boundary["position"]),
                ):
                    jobs.append(summarize(extra, now))
            batches.append(
                {
                    "id": batch_id,
                    "label": label,
                    "total": sum(counts.values()),
                    "counts": counts,
                    "max_parallel": parallel,
                    "cancelled": bool(row["cancelled"]),
                }
            )
        return {
            "jobs": jobs,
            "batches": batches,
            "seen": workers.get("win01"),
            "workers": workers,
            "truncated": boundary is not None,
        }


if __name__ == "__main__":
    data = {"api": api_ready()}
    try:
        data.update(queue(Path.home() / "Library/Application Support/MolRelay/queue.sqlite"))
    except (sqlite3.Error, ValueError, TypeError, KeyError, IndexError):
        pass
    print(json.dumps(data, allow_nan=False))
