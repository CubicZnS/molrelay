"""Persistent local result references and evidence-bound discussion history.

A downloaded result is a local artifact.  Once recorded here, result discussion
does not need the controller or an Operator passphrase.  Discussion records are
small JSON files under the MolRelay settings directory.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from . import explain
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
    return value


def save_research(target: dict, notes: dict) -> dict:
    """Edit the notes of an existing discussion without touching its measurements."""
    state = load_discussion(target)
    if state is None or state.get("target") != target:
        raise ValueError("Discussion not found")
    state["research"] = ResearchContext.model_validate(notes).model_dump()
    state["updated"] = int(time.time())
    _write_json(_discussion_path(target), state)
    return state["research"]


def save_initial(
    digest: dict, record: dict, saved: str | None = None, local_paths: list[str] | None = None
) -> dict:
    target = _target_of(digest)
    previous = load_discussion(target) or {}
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
    try:
        _write_json(_discussion_path(target), state)
    except (OSError, ValueError):
        pass
    return state


def replace_digest(digest: dict) -> dict | None:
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
    try:
        _write_json(_discussion_path(target), state)
    except (OSError, ValueError):
        return None
    return state


def save_followup(
    digest: dict, history: list[dict], record: dict, saved: str | None = None
) -> dict | None:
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
    turn = {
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
        "saved": saved,
    }
    state["turns"] = [*state.get("turns", []), turn]
    state["history"] = [
        *history,
        {"role": "assistant", "content": str(record.get("text") or "")},
    ]
    state["digest"] = digest
    state["updated"] = int(time.time())
    try:
        _write_json(_discussion_path(target), state)
    except (OSError, ValueError):
        pass
    return state
