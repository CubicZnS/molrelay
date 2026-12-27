"""Single-user queue. A timeout changes visibility, never ownership."""

import hmac
import json
import sqlite3
import time
from collections import Counter
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .batches import Batch as BatchSpec
from .batches import BatchStep, Budget, geometry_atoms, step_id, topological
from .contracts import (
    ARTIFACTS,
    BALANCED_CLAIM_PATH,
    WINDOWS_CLAIM_PATH,
    WINDOWS_SLOTS,
    BalancedClaim,
    Claim,
    Delivery,
    Id,
    Recovery,
    RecoveryAll,
    Result,
    Submission,
    Ticket,
    WindowsClaim,
    digest,
    task_model,
)
from .deck import Quantum


def windows_capacity(
    db: sqlite3.Connection, worker: str, host: WindowsClaim | None
) -> tuple[int, int]:
    """Reserve declared resources atomically, even across independent batches."""
    cores, memory = 16, 24
    gib = 1024**3
    # Reserve helper overhead for each slot, plus some system headroom.
    overhead = 2 * gib
    commit = None
    if isinstance(host, BalancedClaim):
        commit = host.commit_free_bytes - overhead - 512 * 1024**2
    if host is not None:
        if host.free_disk_bytes < 4 * gib:
            return 0, 0
        cores = min(cores, host.logical_cpu)
        memory = min(memory, host.total_memory_bytes // gib - 6)
    for name, payload, attempt in db.execute(
        "SELECT worker,job,attempt FROM jobs WHERE state='running' AND worker IN (?,?) "
        "AND json_extract(job,'$.version')='gaussian-v1'",
        WINDOWS_SLOTS,
    ):
        if name == worker:
            return 0, 0
        job = Quantum.model_validate_json(payload)
        cores -= job.cores
        memory -= job.memory_gb
        if commit is not None and isinstance(host, BalancedClaim):
            # A simultaneous claim may predate the peer's first allocation.
            used = host.peer_private_bytes if attempt and attempt == host.peer_attempt else 0
            commit -= max(0, job.memory_gb * gib + overhead - used)
    if commit is not None:
        memory = min(memory, commit // gib)
    if host is not None:
        # Available memory already reflects the peer's actual use.
        memory = min(memory, host.available_bytes // gib - 4)
    return cores, memory


def create_app(database: Path, operator: str, worker: str) -> FastAPI:
    if operator == worker or min(len(operator), len(worker)) < 24:
        raise ValueError("Use two distinct random credentials of at least 24 characters.")
    database.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)

    @contextmanager
    def transaction(write=True):
        with closing(sqlite3.connect(database, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    with transaction() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS jobs(
            id TEXT PRIMARY KEY, job TEXT NOT NULL, state TEXT NOT NULL,
            created REAL NOT NULL, updated REAL NOT NULL, worker TEXT, attempt TEXT UNIQUE,
            result TEXT, error TEXT, batch TEXT, step TEXT, deps TEXT, blocked TEXT,
            recovered_from TEXT)""")

        columns = [row[1] for row in db.execute("PRAGMA table_info(jobs)")]
        for column in ("batch", "step", "deps", "blocked", "recovered_from"):
            if column not in columns:
                db.execute(f"ALTER TABLE jobs ADD COLUMN {column} TEXT")

        db.execute("""CREATE TABLE IF NOT EXISTS batches(
            id TEXT PRIMARY KEY, body TEXT NOT NULL, created REAL NOT NULL,
            updated REAL NOT NULL, cancelled INTEGER NOT NULL DEFAULT 0)""")

        db.execute(
            "CREATE TABLE IF NOT EXISTS nodes(name TEXT PRIMARY KEY, last_seen REAL NOT NULL, engine TEXT)"
        )
        columns = [row[1] for row in db.execute("PRAGMA table_info(nodes)")]
        if "engine" not in columns:
            db.execute("ALTER TABLE nodes ADD COLUMN engine TEXT")

    def touch(db, name, engine=None):
        db.execute(
            "INSERT INTO nodes(name,last_seen,engine) VALUES(?,?,?) ON CONFLICT(name) DO "
            "UPDATE SET last_seen=excluded.last_seen, "
            "engine=COALESCE(excluded.engine,nodes.engine)",
            (name, time.time(), engine),
        )

    def authorize(secret: str):
        expected = ("Bearer " + secret).encode()

        def check(authorization: Annotated[str, Header()] = ""):
            if not hmac.compare_digest(authorization.encode(), expected):
                raise HTTPException(401, "Authentication required")

        return [Depends(check)]

    op, node = authorize(operator), authorize(worker)

    @app.middleware("http")
    async def limit(request: Request, call_next):
        size = request.headers.get("content-length", "")
        if request.method == "POST" and (
            not size.isascii()
            or not size.isdigit()
            or len(size) > 7
            or int(size) > 2000000
            or "transfer-encoding" in request.headers
        ):
            return JSONResponse({"detail": "Missing or excessive request size"}, 413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "Invalid job or artifact"}, 422)

    def lookup(db, id):
        row = db.execute("SELECT * FROM jobs WHERE id=?", (id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Unknown job")
        return row

    def science(row):
        if row["state"] == "succeeded" and '"gaussian-v1"' in row["job"]:
            try:
                result = json.loads(row["result"])
                return json.loads(result["files"]["summary.json"]["text"])["analysis"]["status"]
            except (KeyError, TypeError, ValueError):
                return None
        return None

    def info(row):
        fields = ("id", "state", "worker", "created", "updated", "error")
        return {
            **{k: row[k] for k in fields},
            "job": task_model.validate_json(row["job"]),
            "scientific_status": science(row),
            "batch": row["batch"],
            "step": row["step"],
            "after": json.loads(row["deps"]) if row["deps"] else [],
            "blocked_reason": row["blocked"],
            "recovered_from": row["recovered_from"],
            "stale": row["state"] == "running" and time.time() - row["updated"] > 60,
        }

    def batch_row(db, id):
        row = db.execute("SELECT * FROM batches WHERE id=?", (id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Unknown batch")
        return row

    def batch_view(db, row, detail=True):
        spec = BatchSpec.model_validate_json(row["body"])
        rows = db.execute(
            "SELECT * FROM jobs WHERE batch=? ORDER BY rowid", (row["id"],)
        ).fetchall()
        spec_steps = {step.key: step for step in spec.steps}
        steps = []
        for item in rows:
            q = Quantum.model_validate_json(item["job"])
            step = spec_steps[item["step"]]
            steps.append(
                {
                    "key": item["step"],
                    "job_id": item["id"],
                    "state": item["state"],
                    "after": json.loads(item["deps"]) if item["deps"] else [],
                    "geometry_from": step.geometry_from,
                    "blocked_reason": item["blocked"],
                    "error": item["error"],
                    "worker": item["worker"],
                    "scientific_status": science(item),
                    "task": q.task,
                    "method": q.method,
                    "basis": q.basis,
                    "final_basis": q.final_basis,
                    "updated": item["updated"],
                }
            )
        if detail:
            # A recovered step stays a failed historical row in this batch, but
            # evidence readers need the current replacement state. Report the
            # latest recovery child without changing this view's own state or
            # counts (which describe the immutable original batch).
            children: dict[str, list[sqlite3.Row]] = {}
            for childrow in db.execute("SELECT * FROM jobs WHERE recovered_from IS NOT NULL"):
                children.setdefault(childrow["recovered_from"], []).append(childrow)
            for entry in steps:
                found = children.get(entry["job_id"])
                child: sqlite3.Row | None = found[-1] if found else None
                for _ in range(16):
                    if child is None:
                        break
                    next_children = children.get(child["id"])
                    entry["recovered_by"] = {
                        "job_id": child["id"],
                        "state": child["state"],
                        "scientific_status": science(child),
                        "error": child["error"],
                        "worker": child["worker"],
                        "updated": child["updated"],
                        "blocked_reason": child["blocked"],
                    }
                    child = next_children[-1] if next_children else None

        counts = dict(Counter(item["state"] for item in steps))
        missing = [
            {
                "key": item["key"],
                "state": item["state"],
                "reason": item["blocked_reason"]
                or item["error"]
                or item["scientific_status"]
                or "not delivered",
            }
            for item in steps
            if item["state"] != "succeeded" or item["scientific_status"] != "normal"
        ]
        if row["cancelled"]:
            state = "cancelled"
        elif any(item["state"] in ("waiting", "queued", "running") for item in steps):
            state = "open"
        elif not missing:
            state = "complete"
        else:
            state = "incomplete"
        view = {
            "id": row["id"],
            "version": "batch-v1",
            "label": spec.label,
            "state": state,
            "cancelled": bool(row["cancelled"]),
            "created": row["created"],
            "updated": max([row["updated"], *(item["updated"] for item in steps)]),
            "budget": spec.budget.model_dump(),
            "counts": counts,
            "missing": missing,
        }
        if detail:
            view["steps"] = steps
        return view

    def result_geometry(row):
        result = json.loads(row["result"])
        summary = json.loads(result["files"]["summary.json"]["text"])
        geometry = summary.get("final_geometry")
        if geometry is not None:
            return geometry
        for section in reversed(summary.get("analysis", {}).get("sections", [])):
            geometry = section.get("geometry_atomic_number_angstrom")
            if geometry:
                return geometry
        return None

    def resolve_batch(db, batch_id):
        """Promote waiting steps once every dependency is normally accepted."""
        batch = db.execute("SELECT * FROM batches WHERE id=?", (batch_id,)).fetchone()
        if batch is None or batch["cancelled"]:
            return
        spec = BatchSpec.model_validate_json(batch["body"])
        rows = {
            row["step"]: row
            for row in db.execute("SELECT * FROM jobs WHERE batch=?", (batch_id,))
        }
        states = {key: row["state"] for key, row in rows.items()}
        for step in topological(spec):
            if states.get(step.key) != "waiting":
                continue
            current = time.time()
            bad = [
                key for key in step.after if states[key] in ("failed", "cancelled", "blocked")
            ]
            if bad:
                db.execute(
                    "UPDATE jobs SET state='blocked', blocked=?, updated=? WHERE id=?",
                    ("dependency_failed:" + ",".join(bad), current, rows[step.key]["id"]),
                )
                states[step.key] = "blocked"
                continue
            if not all(states[key] == "succeeded" for key in step.after):
                continue
            review = [key for key in step.after if science(rows[key]) != "normal"]
            if review:
                db.execute(
                    "UPDATE jobs SET state='blocked', blocked=?, updated=? WHERE id=?",
                    (
                        "dependency_review:" + ",".join(review),
                        current,
                        rows[step.key]["id"],
                    ),
                )
                states[step.key] = "blocked"
                continue
            values = {}
            if step.geometry_from:
                try:
                    source = rows[step.geometry_from]
                    geometry = result_geometry(source)
                    if geometry is None:
                        raise ValueError("No final geometry")
                    values["job"] = Quantum.model_validate(
                        {**step.job.model_dump(), "atoms": geometry_atoms(step.job, geometry)}
                    ).model_dump_json()
                except (KeyError, TypeError, ValueError):
                    db.execute(
                        "UPDATE jobs SET state='blocked', blocked=?, updated=? WHERE id=?",
                        ("geometry_unavailable", current, rows[step.key]["id"]),
                    )
                    states[step.key] = "blocked"
                    continue
            if values:
                db.execute(
                    "UPDATE jobs SET job=?, state='queued', blocked=NULL, updated=? WHERE id=?",
                    (values["job"], current, rows[step.key]["id"]),
                )
            else:
                db.execute(
                    "UPDATE jobs SET state='queued', blocked=NULL, updated=? WHERE id=?",
                    (current, rows[step.key]["id"]),
                )
            states[step.key] = "queued"

    with transaction() as db:
        for batch in db.execute("SELECT id FROM batches WHERE cancelled=0").fetchall():
            resolve_batch(db, batch["id"])

    @app.post("/jobs", dependencies=op)
    def submit(body: Submission):
        with transaction() as db:
            now = time.time()
            db.execute(
                "INSERT OR IGNORE INTO jobs(id,job,state,created,updated) VALUES(?,?,'queued',?,?)",
                (body.id, body.job.model_dump_json(), now, now),
            )
            row = lookup(db, body.id)
            if task_model.validate_json(row["job"]) != body.job:
                raise HTTPException(409, "Job ID already used")
            if row["batch"] is not None:
                raise HTTPException(409, "This job belongs to a batch")
            return info(row)

    @app.get("/jobs", dependencies=op)
    def recent():
        with transaction(False) as db:
            return [
                info(r) for r in db.execute("SELECT * FROM jobs ORDER BY rowid DESC LIMIT 50")
            ]

    @app.get("/jobs/{id}", dependencies=op)
    def status(id: Id):
        with transaction(False) as db:
            return info(lookup(db, id))

    @app.get("/jobs/{id}/result", dependencies=op)
    def fetch(id: Id):
        with transaction(False) as db:
            row = lookup(db, id)
            if not row["result"]:
                raise HTTPException(409, "No result available")
            return Result.model_validate_json(row["result"])

    @app.post("/jobs/{id}/cancel", dependencies=op)
    def cancel(id: Id):
        with transaction() as db:
            row = lookup(db, id)
            if row["state"] in ("succeeded", "failed"):
                raise HTTPException(409, "Already finished")
            db.execute(
                "UPDATE jobs SET state='cancelled', result=NULL, error=NULL, updated=? "
                "WHERE id=?",
                (time.time(), id),
            )
            db.execute("DELETE FROM chunks WHERE job=?", (id,))
            if row["batch"] is not None:
                resolve_batch(db, row["batch"])
            return info(lookup(db, id))

    def recover_one(db, row, label: str) -> dict:
        """Fail an unfinished row and atomically queue byte-identical work."""
        id = row["id"]
        previous = db.execute(
            "SELECT * FROM jobs WHERE recovered_from=? ORDER BY rowid LIMIT 1", (id,)
        ).fetchone()
        if previous is not None:
            return {
                "id": previous["id"],
                "old": id,
                "state": previous["state"],
                "batch": previous["batch"],
            }
        if row["state"] == "succeeded":
            raise HTTPException(409, "Completed job cannot be recovered")
        now = time.time()
        new_id = digest("molrelay-recover-v1/" + id)[:32]
        if db.execute("SELECT 1 FROM jobs WHERE id=?", (new_id,)).fetchone():
            raise HTTPException(409, "Recovery ID already used")
        job = task_model.validate_json(row["job"])
        db.execute(
            "UPDATE jobs SET state='failed', error=COALESCE(error,'recovered'), "
            "updated=? WHERE id=?",
            (now, id),
        )
        batch_id = None
        if row["batch"] is not None:
            if not isinstance(job, Quantum):
                raise HTTPException(409, "Batch step is not a Gaussian job")
            parent = db.execute("SELECT * FROM batches WHERE id=?", (row["batch"],)).fetchone()
            if parent is None:
                raise HTTPException(409, "Missing source batch")
            source = BatchSpec.model_validate_json(parent["body"])
            label = label.strip()[:120] or source.label
            step_key = row["step"] or "c001"
            lifted = BatchSpec(
                id=new_id,
                label=label,
                budget=Budget(max_jobs=1, max_parallel=1),
                steps=[BatchStep(key=step_key, job=job)],
            )
            db.execute(
                "INSERT INTO batches(id,body,created,updated,cancelled) VALUES(?,?,?,?,0)",
                (lifted.id, lifted.model_dump_json(), now, now),
            )
            batch_id = lifted.id
            new_job_id = step_id(lifted.id, step_key)
            db.execute(
                "INSERT INTO jobs(id,job,state,created,updated,batch,step,deps,"
                "recovered_from) VALUES(?,?,'queued',?,?,?,?,?,?)",
                (new_job_id, row["job"], now, now, lifted.id, step_key, "[]", id),
            )
        else:
            new_job_id = new_id
            db.execute(
                "INSERT INTO jobs(id,job,state,created,updated,recovered_from) "
                "VALUES(?,?,'queued',?,?,?)",
                (new_job_id, row["job"], now, now, id),
            )
        if row["batch"] is not None:
            resolve_batch(db, row["batch"])
        return {"id": new_job_id, "old": id, "state": "queued", "batch": batch_id}

    @app.post("/jobs/{id}/recover", dependencies=op)
    def recover(id: Id, body: Recovery):
        """Fail the unfinished job, then atomically queue the same work again."""
        with transaction() as db:
            return recover_one(db, lookup(db, id), body.label)

    @app.post("/recover-all", dependencies=op)
    def recover_all(body: RecoveryAll):
        """Recover every outage-interrupted job: stale running and interrupted."""
        with transaction() as db:
            rows = db.execute(
                "SELECT * FROM jobs j WHERE ("
                "(j.state='running' AND j.updated < ?) OR "
                "(j.state='failed' AND j.error='interrupted')"
                ") AND NOT EXISTS ("
                "SELECT 1 FROM jobs n WHERE n.recovered_from = j.id"
                ") ORDER BY j.rowid",
                (time.time() - 60,),
            ).fetchall()
            recovered = []
            for row in rows:
                label = body.labels.get(row["batch"], "") if row["batch"] else ""
                recovered.append(recover_one(db, row, label))
            return {"count": len(recovered), "recovered": recovered}

    @app.post("/batches", dependencies=op)
    def submit_batch(body: BatchSpec):
        with transaction() as db:
            existing = db.execute("SELECT * FROM batches WHERE id=?", (body.id,)).fetchone()
            if existing is not None:
                if BatchSpec.model_validate_json(existing["body"]) != body:
                    raise HTTPException(409, "Batch ID already used")
                return batch_view(db, existing)
            for step in body.steps:
                id = step_id(body.id, step.key)
                if db.execute("SELECT 1 FROM jobs WHERE id=?", (id,)).fetchone():
                    raise HTTPException(409, "Batch step job IDs collide")
            now = time.time()
            db.execute(
                "INSERT INTO batches(id,body,created,updated,cancelled) VALUES(?,?,?,?,0)",
                (body.id, body.model_dump_json(), now, now),
            )
            for step in topological(body):
                db.execute(
                    "INSERT INTO jobs(id,job,state,created,updated,batch,step,deps) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (
                        step_id(body.id, step.key),
                        step.job.model_dump_json(),
                        "waiting" if step.after else "queued",
                        now,
                        now,
                        body.id,
                        step.key,
                        json.dumps(step.after),
                    ),
                )
            return batch_view(db, batch_row(db, body.id))

    @app.get("/batches", dependencies=op)
    def list_batches():
        with transaction(False) as db:
            return [
                batch_view(db, row, detail=False)
                for row in db.execute("SELECT * FROM batches ORDER BY rowid DESC LIMIT 20")
            ]

    @app.get("/batches/{id}", dependencies=op)
    def batch_status(id: Id):
        with transaction(False) as db:
            return batch_view(db, batch_row(db, id))

    @app.post("/batches/{id}/cancel", dependencies=op)
    def cancel_batch(id: Id):
        with transaction() as db:
            row = batch_row(db, id)
            if row["cancelled"]:
                return batch_view(db, row)
            active = db.execute(
                "SELECT count(*) FROM jobs WHERE batch=? AND state IN ('waiting','queued','running')",
                (id,),
            ).fetchone()[0]
            if not active:
                raise HTTPException(409, "Already finished")
            now = time.time()
            db.execute("UPDATE batches SET cancelled=1,updated=? WHERE id=?", (now, id))
            db.execute(
                "UPDATE jobs SET state='cancelled',updated=? "
                "WHERE batch=? AND state IN ('waiting','queued','running')",
                (now, id),
            )
            return batch_view(db, batch_row(db, id))

    @app.get("/nodes", dependencies=op)
    def nodes():
        with transaction(False) as db:
            now = time.time()
            return [
                {
                    "name": row["name"],
                    "last_seen": row["last_seen"],
                    "seen_within_60s": now - row["last_seen"] <= 60,
                    "engine": row["engine"],
                    "running": [
                        item[0]
                        for item in db.execute(
                            "SELECT id FROM jobs WHERE state='running' AND worker=?",
                            (row["name"],),
                        )
                    ],
                }
                for row in db.execute("SELECT * FROM nodes ORDER BY last_seen DESC LIMIT 50")
            ]

    @app.post(BALANCED_CLAIM_PATH, dependencies=node)
    def claim_balanced(body: BalancedClaim) -> Ticket | None:
        return assign(body.claim, body)

    @app.post(WINDOWS_CLAIM_PATH, dependencies=node)
    def claim_windows(body: WindowsClaim) -> Ticket | None:
        return assign(body.claim, body)

    @app.post("/claim", dependencies=node)
    def claim(body: Claim) -> Ticket | None:
        return assign(body, None)

    def assign(body: Claim, host: WindowsClaim | None) -> Ticket | None:
        with transaction() as db:
            touch(db, body.worker, body.engine)
            row = db.execute("SELECT * FROM jobs WHERE attempt=?", (body.attempt,)).fetchone()
            if row is not None:
                if row["worker"] != body.worker or row["state"] != "running":
                    raise HTTPException(409, "Attempt closed")
            else:
                capacity = None
                if body.engine == "gaussian-v1" and body.worker in WINDOWS_SLOTS:
                    if (
                        not isinstance(host, BalancedClaim)
                        and database.with_name("windows-v2.required").exists()
                    ):
                        raise HTTPException(426, "Windows worker upgrade required")
                    if body.worker == "win02" and host is None:
                        raise HTTPException(422, "Guarded Windows claim required")
                    capacity = windows_capacity(db, body.worker, host)
                candidates = db.execute(
                    "SELECT * FROM jobs WHERE state='queued' "
                    "AND json_extract(job,'$.version')=? ORDER BY rowid",
                    (body.engine,),
                ).fetchall()
                row = None
                for candidate in candidates:
                    job_data = task_model.validate_json(candidate["job"])
                    if (
                        isinstance(job_data, Quantum)
                        and job_data.cubes != "none"
                        and "electronic-v1" not in body.capabilities
                    ):
                        continue
                    if (
                        capacity is not None
                        and isinstance(job_data, Quantum)
                        and (job_data.cores > capacity[0] or job_data.memory_gb > capacity[1])
                    ):
                        continue
                    if candidate["batch"] is not None:
                        batch = db.execute(
                            "SELECT body,cancelled FROM batches WHERE id=?",
                            (candidate["batch"],),
                        ).fetchone()
                        if batch is None or batch["cancelled"]:
                            continue
                        budget = BatchSpec.model_validate_json(batch["body"]).budget
                        running = db.execute(
                            "SELECT count(*) FROM jobs WHERE batch=? AND state='running'",
                            (candidate["batch"],),
                        ).fetchone()[0]
                        if running >= budget.max_parallel:
                            continue
                    row = candidate
                    break
                if row is None:
                    return None
                db.execute(
                    "UPDATE jobs SET worker=?,attempt=?,state='running',updated=? WHERE id=?",
                    (body.worker, body.attempt, time.time(), row["id"]),
                )
            if task_model.validate_json(row["job"]).version != body.engine:
                raise HTTPException(409, "Wrong engine")
            return Ticket(
                **body.model_dump(), id=row["id"], job=task_model.validate_json(row["job"])
            )

    def owner(db, id, body):
        row = lookup(db, id)
        if row["worker"] != body.worker or row["attempt"] != body.attempt:
            raise HTTPException(409, "Wrong attempt")
        return row

    @app.post("/jobs/{id}/heartbeat", dependencies=node)
    def heartbeat(id: Id, body: Claim):
        with transaction() as db:
            row = owner(db, id, body)
            touch(db, body.worker, body.engine)
            if row["state"] == "running":
                db.execute("UPDATE jobs SET updated=? WHERE id=?", (time.time(), id))
            return {"state": row["state"]}

    @app.post("/jobs/{id}/finish", dependencies=node)
    def finish(id: Id, body: Delivery):
        with transaction() as db:
            row = owner(db, id, body)
            touch(db, body.worker, body.engine)
            if row["state"] != "running":
                if row["result"] and Result.model_validate_json(row["result"]) == body.result:
                    return {"state": row["state"]}
                raise HTTPException(409, "Attempt closed")
            error = body.result.error
            if not error:
                task = task_model.validate_json(row["job"])
                if (task.version == "screen-v1") != (set(body.result.files) == ARTIFACTS):
                    raise HTTPException(422, "Wrong artifact type")
                try:
                    record = json.loads(body.result.files["summary.json"].text)
                    if not isinstance(record, dict) or task_model.validate_python(
                        record.get("job")
                    ) != task_model.validate_json(row["job"]):
                        raise ValueError
                except (ValueError, RecursionError) as exc:
                    raise HTTPException(422, "Result does not match job") from exc
                if task.version == "gaussian-v1":
                    from .deck import deck
                    from .transfer import validate_manifest

                    if body.result.files["job.gjf"].text != deck(task):
                        raise HTTPException(422, "Deck mismatch")
                    if not isinstance(record.get("analysis"), dict) or record["analysis"].get(
                        "status"
                    ) not in ("normal", "review", "error"):
                        raise HTTPException(422, "Missing scientific status")
                    validate_manifest(db, id, record.get("artifacts"))
                    from .electronic import possible_names

                    manifest_names = set(record.get("artifacts") or {})
                    if not {
                        name for name in manifest_names if name.endswith(".cube")
                    } <= possible_names(task):
                        raise HTTPException(422, "Unexpected cube file")
                    if task.cubes != "none":
                        electronic = record.get("electronic")
                        if (
                            not isinstance(electronic, dict)
                            or electronic.get("requested") != task.cubes
                        ):
                            raise HTTPException(422, "Missing electronic record")
                        for name in electronic.get("files") or {}:
                            if name not in manifest_names:
                                raise HTTPException(422, "Missing cube file")
            state = "failed" if error else "succeeded"
            db.execute(
                "UPDATE jobs SET state=?,result=?,error=?,updated=? WHERE id=?",
                (state, body.result.model_dump_json(), error, time.time(), id),
            )
            if row["batch"] is not None:
                resolve_batch(db, row["batch"])
            return {
                "state": state,
                "scientific_status": info(lookup(db, id))["scientific_status"],
            }

    from .transfer import register

    register(app, transaction, owner, lookup, node, op)
    return app
