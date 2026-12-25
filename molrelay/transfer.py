"""Fixed-name, resumable Gaussian artifact delivery for a trusted worker."""

import base64
import binascii
import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from .client import Client
from .contracts import Claim, Id, Strict

CHUNK = 512 * 1024
Name = Literal[
    "job.log",
    "job.chk",
    "job.fchk",
    "density.cube",
    "homo.cube",
    "lumo.cube",
    "alpha_homo.cube",
    "alpha_lumo.cube",
    "beta_homo.cube",
    "beta_lumo.cube",
]
NAMES: tuple[Name, ...] = (
    "job.log",
    "job.chk",
    "job.fchk",
    "density.cube",
    "homo.cube",
    "lumo.cube",
    "alpha_homo.cube",
    "alpha_lumo.cube",
    "beta_homo.cube",
    "beta_lumo.cube",
)


class Part(Strict):
    claim: Claim
    name: Name
    index: int = Field(ge=0, lt=8192)
    size: int = Field(gt=0, le=CHUNK * 8192)
    sha256: str = Field(pattern="^[a-f0-9]{64}$")
    content: str = Field(max_length=700000)


def register(app, transaction, owner, lookup, node, op):
    with transaction() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS chunks(
          job TEXT, name TEXT, idx INTEGER, size INTEGER, sha TEXT, content BLOB,
          PRIMARY KEY(job,name,idx))""")

    @app.post("/jobs/{id}/parts", dependencies=node)
    def put(id: Id, body: Part):
        try:
            raw = base64.b64decode(body.content, validate=True)
        except binascii.Error as exc:
            raise HTTPException(422, "Bad encoding") from exc
        if not raw or len(raw) != min(CHUNK, body.size - body.index * CHUNK):
            raise HTTPException(422, "Bad chunk size")
        with transaction() as db:
            row = owner(db, id, body.claim)
            if row["state"] != "running" or '"gaussian-v1"' not in row["job"]:
                raise HTTPException(409, "Inactive job")
            key = (id, body.name)
            info = db.execute(
                "SELECT size,sha FROM chunks WHERE job=? AND name=? LIMIT 1", key
            ).fetchone()
            if info and tuple(info) != (body.size, body.sha256):
                raise HTTPException(409, "File changed")
            db.execute(
                "INSERT OR IGNORE INTO chunks VALUES(?,?,?,?,?,?)",
                (*key, body.index, body.size, body.sha256, raw),
            )
            old = db.execute(
                "SELECT content FROM chunks WHERE job=? AND name=? AND idx=?",
                (*key, body.index),
            ).fetchone()
            if old[0] != raw:
                raise HTTPException(409, "Conflicting chunk")
            return {"index": body.index}

    @app.post("/jobs/{id}/parts/{name}/resume", dependencies=node)
    def resume(id: Id, name: Name, body: Claim):
        with transaction(False) as db:
            if owner(db, id, body)["state"] != "running":
                raise HTTPException(409, "Inactive job")
            return [
                r[0]
                for r in db.execute("SELECT idx FROM chunks WHERE job=? AND name=?", (id, name))
            ]

    @app.get("/jobs/{id}/parts/{name}/{index}", dependencies=op)
    def download(id: Id, name: Name, index: int):
        with transaction(False) as db:
            if lookup(db, id)["state"] != "succeeded":
                raise HTTPException(409, "Job not delivered")
            row = db.execute(
                "SELECT content FROM chunks WHERE job=? AND name=? AND idx=?", (id, name, index)
            ).fetchone()
            if not row:
                raise HTTPException(404, "Missing chunk")
            return {"content": base64.b64encode(row[0]).decode()}


def validate_manifest(db, id, manifest):
    if (
        not isinstance(manifest, dict)
        or "job.log" not in manifest
        or not set(manifest) <= set(NAMES)
    ):
        raise HTTPException(422, "Invalid manifest")
    for name, meta in manifest.items():
        sha = hashlib.sha256()
        size = 0
        for i, row in enumerate(
            db.execute("SELECT * FROM chunks WHERE job=? AND name=? ORDER BY idx", (id, name))
        ):
            if row["idx"] != i:
                raise HTTPException(409, "Missing chunk")
            size += len(row["content"])
            sha.update(row["content"])
        if (
            not size
            or meta != {"size": size, "sha256": sha.hexdigest()}
            or row["sha"] != sha.hexdigest()
            or row["size"] != size
        ):
            raise HTTPException(409, "Incomplete or damaged file")


def upload(api: Client, id: str, claim: Claim, folder: Path) -> dict:
    manifest = {}
    for name in NAMES:
        path = folder / name
        if not path.exists():
            continue
        if path.is_symlink() or not path.is_file():
            raise ValueError("Expected regular file")
        size = path.stat().st_size
        if not 0 < size <= 8192 * CHUNK:
            raise ValueError("Invalid file size")
        with path.open("rb") as f:
            sha = hashlib.file_digest(f, "sha256").hexdigest()
        manifest[name] = {"sha256": sha, "size": size}
        sent = set(api.request(f"/jobs/{id}/parts/{name}/resume", claim))
        with path.open("rb") as f:
            for i in range((size + CHUNK - 1) // CHUNK):
                if i in sent:
                    continue
                f.seek(CHUNK * i)
                api.request(
                    f"/jobs/{id}/parts",
                    Part(
                        claim=claim,
                        name=name,
                        index=i,
                        size=size,
                        sha256=sha,
                        content=base64.b64encode(f.read(CHUNK)).decode(),
                    ),
                )
    return manifest


def fetch_files(
    api: Client,
    id: str,
    folder: Path,
    manifest: dict,
    progress: Callable[[int, int, str], None] | None = None,
):
    checked = []
    total = 0
    for name, meta in manifest.items():
        if name not in NAMES or not 0 < meta["size"] <= 8192 * CHUNK:
            raise ValueError("Unexpected file")
        checked.append((name, meta))
        total += meta["size"]
    done = 0
    for name, meta in checked:
        path = folder / name
        tmp = folder / (name + ".partial")
        with tmp.open("xb") as f:
            for i in range((meta["size"] + CHUNK - 1) // CHUNK):
                reply = api.request(f"/jobs/{id}/parts/{name}/{i}")
                content = base64.b64decode(reply["content"], validate=True)
                f.write(content)
                done += len(content)
                if progress is not None:
                    progress(done, total, name)
        with tmp.open("rb") as f:
            if (
                tmp.stat().st_size != meta["size"]
                or hashlib.file_digest(f, "sha256").hexdigest() != meta["sha256"]
            ):
                raise ValueError("Artifact integrity failure")
        tmp.rename(path)
