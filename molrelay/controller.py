"""Single-user queue. A timeout changes visibility, never ownership."""

import hmac
import json
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .contracts import ARTIFACTS, Claim, Delivery, Id, Result, Submission, Ticket, task_model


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
            result TEXT, error TEXT)""")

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

    def info(row):
        science = None
        if row["state"] == "succeeded" and '"gaussian-v1"' in row["job"]:
            science = json.loads(json.loads(row["result"])["files"]["summary.json"]["text"])[
                "analysis"
            ]["status"]
        fields = ("id", "state", "worker", "created", "updated", "error")
        return {
            **{k: row[k] for k in fields},
            "job": task_model.validate_json(row["job"]),
            "scientific_status": science,
            "stale": row["state"] == "running" and time.time() - row["updated"] > 60,
        }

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
            return info(row)

    @app.get("/jobs", dependencies=op)
    def recent():
        with transaction(False) as db:
            return [
                info(r)
                for r in db.execute(
                    "SELECT id,state,worker,created,updated,error,job,result FROM jobs ORDER BY rowid DESC LIMIT 50"
                )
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
                "UPDATE jobs SET state='cancelled',updated=? WHERE id=?", (time.time(), id)
            )
            return info(lookup(db, id))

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

    @app.post("/claim", dependencies=node)
    def claim(body: Claim) -> Ticket | None:
        with transaction() as db:
            touch(db, body.worker, body.engine)
            row = db.execute("SELECT * FROM jobs WHERE attempt=?", (body.attempt,)).fetchone()
            if row is not None:
                if row["worker"] != body.worker or row["state"] != "running":
                    raise HTTPException(409, "Attempt closed")
            else:
                row = db.execute(
                    "SELECT * FROM jobs WHERE state='queued' AND json_extract(job,'$.version')=? ORDER BY rowid LIMIT 1",
                    (body.engine,),
                ).fetchone()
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
            state = "failed" if error else "succeeded"
            db.execute(
                "UPDATE jobs SET state=?,result=?,error=?,updated=? WHERE id=?",
                (state, body.result.model_dump_json(), error, time.time(), id),
            )
            return {
                "state": state,
                "scientific_status": info(lookup(db, id))["scientific_status"],
            }

    from .transfer import register

    register(app, transaction, owner, lookup, node, op)
    return app
