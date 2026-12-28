"""Bundled, read-only Mac mini probe. Runs over stdin without project imports."""

import json
import sqlite3
import sys
from pathlib import Path


def snapshot(db, kind, target):
    if kind == "job":
        rows = db.execute("SELECT * FROM jobs WHERE id=?", (target,)).fetchall()
        view = {}
        geometry = {}
    else:
        batch = db.execute("SELECT * FROM batches WHERE id=?", (target,)).fetchone()
        spec = json.loads(batch["body"])
        geometry = {s["key"]: s.get("geometry_from") for s in spec["steps"]}
        view = {k: batch[k] for k in ("id", "created", "updated", "cancelled")}
        view.update(version="batch-v1", label=spec["label"], budget=spec["budget"])
        rows = db.execute(
            "SELECT * FROM jobs WHERE batch=? ORDER BY rowid", (target,)
        ).fetchall()
    steps, summaries = [], {}
    for original in rows:
        row = original
        if kind == "batch":
            for _ in range(16):
                child = db.execute(
                    "SELECT * FROM jobs WHERE recovered_from=? ORDER BY rowid DESC LIMIT 1",
                    (row["id"],),
                ).fetchone()
                if not child:
                    break
                row = child
        q = json.loads(row["job"])
        key = original["step"] if kind == "batch" else "job"
        status = None
        if row["state"] == "succeeded":
            file = json.loads(row["result"])["files"]["summary.json"]
            summaries[key] = file
            status = json.loads(file["text"]).get("analysis", {}).get("status")
        step = {k: row[k] for k in ("state", "error", "worker", "updated")}
        step.update({k: q.get(k) for k in ("task", "method", "basis", "final_basis")})
        step.update(
            key=key,
            job_id=row["id"],
            scientific_status=status,
            blocked_reason=row["blocked"],
            after=json.loads(original["deps"] or "[]"),
            geometry_from=geometry.get(key),
        )
        steps.append(step)
        if kind == "job":
            view.update(
                id=target,
                created=row["created"],
                updated=row["updated"],
                version="batch-v1",
                label="单任务 · " + target[:8],
                cancelled=False,
                budget={"max_jobs": 1, "max_parallel": 1},
            )
    view["expected_ids"] = list(geometry) if kind == "batch" else ["job"]
    view["steps"] = steps
    return {"view": view, "summaries": summaries}


def emit(db, kind, target, out):
    if kind in ("job", "batch"):
        out.write(json.dumps(snapshot(db, kind, target), ensure_ascii=False).encode())
        return
    row = db.execute(
        "SELECT result FROM jobs WHERE id=? AND state='succeeded'", (target,)
    ).fetchone()
    files = json.loads(row["result"])["files"]
    if kind in ("summary.json", "job.gjf", "report.md"):
        file = files[kind]
        raw = file["text"].encode()
        out.write((file["sha256"] + "\n").encode() + raw)
        return
    meta = json.loads(files["summary.json"]["text"])["artifacts"][kind]
    if not 0 < meta["size"] <= 128_000_000:
        raise ValueError("Unsupported size")
    out.write((meta["sha256"] + "\n").encode())
    size = 0
    for part in db.execute(
        "SELECT content FROM chunks WHERE job=? AND name=? ORDER BY idx", (target, kind)
    ):
        size += len(part[0])
        if size > meta["size"]:
            raise ValueError("Oversized artifact")
        out.write(part[0])
    if size != meta["size"]:
        raise ValueError("Incomplete artifact")


if __name__ == "__main__":
    path = Path.home() / "Library/Application Support/MolRelay/queue.sqlite"
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=3) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN")
        emit(connection, sys.argv[1], sys.argv[2], sys.stdout.buffer)
