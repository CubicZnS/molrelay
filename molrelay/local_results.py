"""Persistent local result references and evidence-bound discussion history.

A downloaded result is a local artifact.  Once recorded here, result discussion
does not need the controller or an Operator passphrase.  Discussion records are
small JSON files under the MolRelay settings directory.
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path
from typing import Any
from uuid import uuid4

from . import explain, research_artifacts
from . import research_state as rs
from .discussion import ResearchContext

INDEX_VERSION = 1
STATE_VERSION = "result-discussion-state-v1"


def _root() -> Path:
    return explain.store_dir()


def _index_path() -> Path:
    return _root() / "local-results.json"


def _discussions_dir() -> Path:
    return _root() / "discussions"


def _read_json(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, prefix="." + path.name, delete=False
    ) as handle:
        json.dump(value, handle, ensure_ascii=False, allow_nan=False)
        handle.write("\n")
        temp = Path(handle.name)
    try:
        os.chmod(temp, 0o600)
        temp.replace(path)
    except OSError:
        try:
            temp.unlink()
        except OSError:
            pass
        raise


def load_index() -> dict:
    value = _read_json(_index_path())
    if not isinstance(value, dict) or value.get("version") != INDEX_VERSION:
        return {"version": INDEX_VERSION, "jobs": {}, "batches": {}}
    if not isinstance(value.get("jobs"), dict):
        value["jobs"] = {}
    if not isinstance(value.get("batches"), dict):
        value["batches"] = {}
    return value


def remember_download(
    job_id: str,
    path: Path,
    *,
    batch: str | None = None,
    step: str | None = None,
    view: dict | None = None,
) -> None:
    """Record the chosen download directory for a completed job (and its batch)."""
    index = load_index()
    index["jobs"][job_id] = {
        "path": str(path),
        "batch": batch,
        "step": step,
        "saved_at": int(time.time()),
    }
    if isinstance(view, dict) and isinstance(view.get("id"), str):
        index["batches"][view["id"]] = {
            "view": view,
            "saved_at": int(time.time()),
        }
    _write_json(_index_path(), index)


def _path_usable(path: Any) -> Path | None:
    if not isinstance(path, str) or not path:
        return None
    candidate = Path(path)
    if not candidate.is_absolute() or not candidate.is_dir():
        return None
    if not (candidate / "summary.json").is_file():
        return None
    return candidate


def local_path(job_id: str) -> Path | None:
    """Return the recorded (or conventional Downloads) directory for a job."""
    index = load_index()
    row = index["jobs"].get(job_id)
    if isinstance(row, dict):
        candidate = _path_usable(row.get("path"))
        if candidate is not None:
            return candidate
        # The recorded path may have been moved; fall back to conventional folders.
    for base in (Path.home() / "Downloads", Path.home() / "Desktop"):
        candidate = _path_usable(str(base / f"MolRelay-{job_id}"))
        if candidate is not None:
            return candidate
    return None


def _read_summary(path: Path) -> dict | None:
    value = _read_json(path / "summary.json")
    return value if isinstance(value, dict) and isinstance(value.get("job"), dict) else None


def _job_digest(job_id: str) -> tuple[dict, Path] | None:
    path = local_path(job_id)
    if path is None:
        return None
    summary = _read_summary(path)
    if summary is None:
        return None
    q = summary["job"]
    analysis = summary.get("analysis")
    scientific = analysis.get("status") if isinstance(analysis, dict) else None
    state = "complete" if scientific == "normal" else "incomplete"
    view = {
        "id": job_id,
        "version": "batch-v1",
        "label": f"单任务 · {job_id[:8]}",
        "state": state,
        "cancelled": False,
        "budget": {"max_jobs": 1, "max_parallel": 1},
        "counts": {"succeeded": 1},
        "missing": []
        if scientific == "normal"
        else [{"key": "job", "state": "succeeded", "reason": scientific or "not normal"}],
        "steps": [
            {
                "key": "job",
                "job_id": job_id,
                "state": "succeeded",
                "after": [],
                "geometry_from": None,
                "error": None,
                "scientific_status": scientific,
                "task": q.get("task"),
                "method": q.get("method"),
                "basis": q.get("basis"),
                "final_basis": q.get("final_basis"),
            }
        ],
    }
    digest = explain.build_digest(view, {"job": summary})
    digest["target"] = {"kind": "job", "id": job_id}
    return digest, path


def _batch_digest(batch_id: str) -> tuple[dict, list[Path]] | None:
    index = load_index()
    row = index["batches"].get(batch_id)
    if not isinstance(row, dict):
        return None
    view = row.get("view")
    if not isinstance(view, dict) or not isinstance(view.get("steps"), list):
        return None
    summaries: dict[str, dict] = {}
    paths: list[Path] = []
    for step in view["steps"]:
        if not isinstance(step, dict) or not isinstance(step.get("job_id"), str):
            continue
        path = local_path(step["job_id"])
        if path is None:
            continue
        summary = _read_summary(path)
        if summary is None:
            continue
        summaries[str(step.get("key"))] = summary
        paths.append(path)
    if not summaries:
        return None
    digest = explain.build_digest(view, summaries)
    digest["target"] = {"kind": "batch", "id": batch_id}
    return digest, paths


def local_digest(target: dict) -> tuple[dict, list[Path]] | None:
    """Build a deterministic digest from downloaded results only; never network."""
    kind, target_id = target.get("kind"), target.get("id")
    if not isinstance(target_id, str):
        return None
    if kind == "job":
        found = _job_digest(target_id)
        return (found[0], [found[1]]) if found else None
    if kind == "batch":
        return _batch_digest(target_id)
    return None


def _target_of(digest: dict) -> dict:
    target = digest.get("target")
    if isinstance(target, dict) and target.get("kind") in {"job", "batch"} and target.get("id"):
        return {"kind": target["kind"], "id": str(target["id"])}
    return {"kind": "batch", "id": str(digest.get("batch", {}).get("id", ""))}


def _discussion_path(target: dict) -> Path:
    kind = "job" if target.get("kind") == "job" else "batch"
    target_id = str(target.get("id") or "")
    if not target_id or any(c not in "0123456789abcdef" for c in target_id):
        raise ValueError("Invalid discussion target")
    return _discussions_dir() / f"{kind}-{target_id}.json"


class Changed(ValueError):
    """An older request cannot publish into a newer discussion."""


def memory_path(target: dict, revision: str) -> Path:
    if not revision or any(c not in "0123456789abcdef" for c in revision):
        raise ValueError("Invalid memory revision")
    return _root() / "research-state" / _discussion_path(target).stem / (revision + ".json")


def _commit(
    state: dict, expected: str | None, record: dict | None = None, change: dict | None = None
) -> dict:
    target = state["target"]
    path = _discussion_path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Each bridge is a separate process. Use a per-target SQLite writer lock,
    # including on Windows where flock is unavailable.
    with closing(sqlite3.connect(path.with_suffix(".lock.sqlite"))) as lock:
        lock.execute("BEGIN IMMEDIATE")
        prior = load_discussion(target)
        current = prior or {}
        if current.get("revision", "") != expected:
            raise Changed("讨论已更新，未保存过期请求。请重新打开讨论。")
        if current.get("memory_warning") or (not prior and path.exists()):
            raise Changed("研究记录无法读取，已保留原文件。")
        m = rs.Memory.model_validate(current.get("memory", {"target": target}))
        if change and change.get("action") in ("exclude", "acknowledge"):
            rs.record_review(m, state, rs.FieldEdit.model_validate(change))
            change = None
        if change:
            rs.edit(m, rs.Edit.model_validate(change))
        rs.bind_reviews(m, state["digest"])
        rs.refresh(m, state["digest"])
        rs.sync_notes(m, state.get("research", {}))
        if record:
            rs.apply_record(m, state["digest"], record)
        revision = uuid4().hex
        side = memory_path(target, revision)
        state["revision"] = revision
        state.pop("memory", None)
        payload = m.model_dump()
        _write_json(side, payload)
        try:
            _write_json(path, state)
        except (OSError, ValueError):
            side.unlink(missing_ok=True)
            raise
        state["memory"] = payload
        # A reader racing cleanup retries against the new pointer.
        if expected:
            try:
                memory_path(target, expected).unlink(missing_ok=True)
            except OSError:
                pass
        return state


def restore_manifest(digest: dict, target: dict) -> dict:
    """Recover declared membership without inferring a denominator from observed rows."""
    if (
        target["kind"] != "batch"
        or digest.get("expected_ids") is not None
        or digest.get("batch", {}).get("id") != target["id"]
    ):
        return digest
    entry = load_index()["batches"].get(target["id"])
    if not isinstance(entry, dict):
        return digest
    view = entry.get("view")
    if not isinstance(view, dict) or view.get("id") != target["id"]:
        return digest
    manifest = view.get("steps", [])
    rows = digest.get("steps", [])
    if (
        not isinstance(manifest, list)
        or not isinstance(rows, list)
        or not manifest
        or not rows
        or any(
            not isinstance(s, dict) or not isinstance(s.get("key"), str) or not s["key"]
            for s in [*manifest, *rows]
        )
    ):
        return digest
    by_key = {s["key"]: s for s in manifest}
    if len(by_key) != len(manifest) or len({s["key"] for s in rows}) != len(rows):
        return digest
    ids = view.get("expected_ids", list(by_key))
    if (
        not isinstance(ids, list)
        or not all(isinstance(k, str) and k for k in ids)
        or len(ids) != len(set(ids))
        or not set(by_key) <= set(ids)
    ):
        return digest
    adapted = []
    for row in rows:
        entry = by_key.get(row["key"], {})
        if not row.get("job_id") or row["job_id"] != entry.get("job_id"):
            return digest
        restored = dict(row)
        for field in ("geometry_from", "after"):
            if field in entry:
                if field in row and row[field] != entry[field]:
                    return digest
                restored[field] = entry[field]
        adapted.append(restored)
    return {
        **digest,
        "steps": adapted,
        "expected_ids": ids,
        "manifest_origin": "local-index",
    }


def load_discussion(target: dict) -> dict | None:
    try:
        path = _discussion_path(target)
    except ValueError:
        return None
    value = _read_json(path)
    if not isinstance(value, dict) or value.get("version") != STATE_VERSION:
        return None
    if not isinstance(value.get("digest"), dict) or not isinstance(value.get("history"), list):
        return None
    if value.get("target") != target:
        return None
    revision = value.setdefault("revision", "")
    m = rs.Memory(target=target)
    try:
        side = memory_path(target, revision) if revision else None
        if side and side.exists():
            m = rs.Memory.model_validate_json(side.read_bytes())
            if "version" not in m.model_fields_set or m.target != target:
                raise ValueError("Wrong target")
        else:
            if side and (_read_json(path) or {}).get("revision") != revision:
                return load_discussion(target)
            rs.sync_notes(m, value.get("research", {}))
    except (OSError, ValueError, TypeError):
        value["memory_warning"] = "研究记录损坏或版本不兼容，当前只读。"
        m = rs.Memory(target=target)
    adapted = restore_manifest(value["digest"], target)
    if adapted is not value["digest"]:
        value["digest"] = adapted
        rs.bind_reviews(m, adapted)
        rs.refresh(m, adapted)
        value["context_start"] = len(value["history"])
    value["memory"] = m.model_dump()
    return value


def save_research(
    target: dict, notes: dict, *, expected: str | None = None, change: dict | None = None
) -> dict:
    state = load_discussion(target)
    if not state:
        raise ValueError("Discussion not found")
    validated = ResearchContext.model_validate(notes).model_dump()
    if (
        change
        or validated != ResearchContext.model_validate(state.get("research", {})).model_dump()
    ):
        state["context_start"] = len(state["history"])
    state["research"] = validated
    state["updated"] = int(time.time())
    return _commit(state, state["revision"] if expected is None else expected, change=change)


def save_initial(
    digest: dict,
    record: dict,
    saved: str | None = None,
    local_paths: list[str] | None = None,
    *,
    expected: str | None = None,
) -> dict:
    target = _target_of(digest)
    previous = load_discussion(target) or {}
    research_artifacts.attach(record, digest)
    state = {
        "version": STATE_VERSION,
        "target": target,
        "updated": int(time.time()),
        "digest": digest,
        "initial": record,
        "research": previous.get(
            "research", {"goal": str(digest.get("batch", {}).get("label", ""))[:600]}
        ),
        "saved": saved,
        "local_paths": list(local_paths or []),
        "history": [{"role": "assistant", "content": str(record.get("text") or "")}],
        "turns": [],
    }
    return _commit(
        state, previous.get("revision", "") if expected is None else expected, record
    )


def replace_digest(digest: dict, *, expected: str | None = None) -> dict | None:
    """Replace the saved evidence with a newer snapshot from the controller."""
    target = _target_of(digest)
    state = load_discussion(target)
    if state is None:
        return None
    if state["digest"] != digest:
        # Keep the transcript, but exclude previous interpretations from new prompts.
        state["evidence_start"] = len(state["history"])
    state["digest"] = digest
    state["updated"] = int(time.time())
    return _commit(state, state["revision"] if expected is None else expected)


def save_followup(
    digest: dict,
    history: list[dict],
    record: dict,
    saved: str | None = None,
    *,
    expected: str | None = None,
) -> dict:
    """Append one successful follow-up to the stored conversation."""
    target = _target_of(digest)
    state = load_discussion(target) or save_initial(
        digest,
        {"text": str(history[0].get("content") or "")} if history else {"text": ""},
    )
    question = ""
    for item in reversed(history):
        if isinstance(item, dict) and item.get("role") == "user":
            question = str(item.get("content") or "")
            break
    research_artifacts.attach(record, digest)
    turn = {
        "artifacts": record.get("artifacts", []),
        "question": question,
        "text": str(record.get("text") or ""),
        "reasoning": str(record.get("reasoning_text") or ""),
        "model": record.get("model"),
        "elapsed_seconds": record.get("elapsed_seconds"),
        "usage": record.get("usage"),
        "sources": record.get("sources", []),
        "retrieval": record.get("retrieval"),
        "research_results": record.get("research_results", []),
        "writer_usage": record.get("writer_usage"),
        "local_fallback": record.get("local_fallback"),
        "questions": record.get("questions", []),
        "publication": record.get("publication"),
        "conflicts": record.get("conflicts", []),
        "next_steps": record.get("next_steps", []),
        "saved": saved,
    }
    state["turns"] = [*state.get("turns", []), turn]
    state["history"] = [
        *history,
        {"role": "assistant", "content": str(record.get("text") or "")},
    ]
    state["digest"] = digest
    state["updated"] = int(time.time())
    return _commit(state, state["revision"] if expected is None else expected, record)


def edit_artifact(target: dict, expected: str, command: dict) -> dict:
    state = load_discussion(target)
    if not state or state["revision"] != expected or state.get("memory_warning"):
        raise Changed("讨论已更新或不可写，请重新打开讨论。")
    cmd = research_artifacts.Command.model_validate(command)
    chart, record = research_artifacts.update(state, cmd)
    if record:
        state["context_start"] = len(state["history"])
    _commit(state, expected, record=record)
    return {
        "target": target,
        "revision": state["revision"],
        "artifact": chart,
        "memory": state["memory"],
    }
