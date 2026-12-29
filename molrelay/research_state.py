"""Durable, target-local research notes. Conversation prose is never evidence."""

from __future__ import annotations

import time
from typing import Literal
from uuid import uuid4

from pydantic import Field

from .contracts import Strict
from .research_data import AnalysisRequest, build_snapshot, fingerprint
from .research_ops import AnalysisResult
from .research_quality import review_source
from .research_report import render


class Proposal(Strict):
    kind: Literal["hypothesis", "question"]
    text: str = Field(min_length=1, max_length=400)


class Edit(Strict):
    id: str = Field(pattern="^[a-f0-9]{32}$")
    action: Literal["close", "dispute", "correct"]
    text: str = Field(default="", max_length=600)


class FieldEdit(Strict):
    id: str = Field(pattern="^[a-f0-9]{16}$")
    step: str
    field: str
    action: Literal["exclude", "acknowledge"]
    text: str = Field(min_length=1, max_length=600)


class Item(Strict):
    id: str = Field(default_factory=lambda: uuid4().hex)
    kind: Literal["goal", "hypothesis", "question", "review", "finding", "risk", "preference"]
    origin: Literal["user", "model", "program"]
    status: Literal["open", "supported", "disputed", "stale", "superseded"] = "open"
    text: str
    reason: str = ""
    supersedes: str | None = None
    depends_on: list[str] = Field(default_factory=list)
    result_id: str | None = None
    request: AnalysisRequest | None = None
    source_version: str | None = None
    note_field: str | None = None
    field_review: dict | None = None


class Memory(Strict):
    version: Literal["research-state-v1"] = "research-state-v1"
    target: dict[str, str]
    items: list[Item] = Field(default_factory=list)


def sync_notes(m: Memory, notes: dict) -> None:
    for field, kind in (
        ("goal", "goal"),
        ("hypothesis", "hypothesis"),
        ("review", "review"),
        ("questions", "question"),
        ("preference", "preference"),
    ):
        value = notes.get(field, "").strip()
        previous = next(
            (
                i
                for i in reversed(m.items)
                if i.note_field == field and i.status != "superseded"
            ),
            None,
        )
        if (previous.text if previous else "") == value:
            continue
        if field == "goal":
            for i in m.items:
                if i.origin == "model" and i.status == "open":
                    i.status = "stale"
                    i.reason = "研究目标已更新"
        if previous:
            previous.status = "superseded"
            previous.reason = "用户修订"
        if value:
            m.items.append(
                Item.model_validate(
                    {
                        "kind": kind,
                        "origin": "user",
                        "text": value,
                        "note_field": field,
                        "supersedes": previous.id if previous else None,
                    }
                )
            )


def source_version(digest: dict, q: AnalysisRequest | None) -> str:
    # Re-evaluate membership as well as values: new rows can change an aggregate.
    rows = digest.get("steps", [])
    keys = set(q.scope) if q and q.scope else None
    chosen = [
        s
        for s in rows
        if (keys is None or s["key"] in keys)
        and (not q or not q.task or s.get("task") in (None, q.task))
    ]
    ids = digest.get("expected_ids")
    if ids is not None:
        ids = sorted(k for k in ids if keys is None or k in keys)
    return fingerprint(
        [
            ids,
            sorted(
                fingerprint(
                    {
                        k: v
                        for k, v in s.items()
                        if k not in ("updated", "elapsed_seconds", "worker")
                    }
                )
                for s in chosen
            ),
        ]
    )


def record_review(m: Memory, state: dict, edit: FieldEdit) -> None:
    """Use the saved result and current local row. Clients cannot choose a source hash."""
    results = []
    for record in [state["initial"], *state.get("turns", [])]:
        results.extend(record.get("research_results", []))
        for chart in record.get("artifacts", []):
            results.extend(chart.get("results", {}).values())
    saved = next((r for r in results if r["id"] == edit.id), None)
    if not saved or not edit.text.strip():
        raise ValueError("Unknown review target or missing reason")
    result = AnalysisResult.model_validate(saved)
    snap = build_snapshot(state["digest"])
    decision = next(
        (v for v in result.dataset.decisions if v.step == edit.step and v.field == edit.field),
        None,
    )
    if (
        not decision
        or edit.step in snap.duplicate_ids
        or result.dataset.target != snap.target
        or decision.source_version != snap.source_versions.get(edit.step)
    ):
        raise ValueError("Review requires a current unique source")
    item = Item(
        kind="review",
        origin="user",
        text=f"{edit.step} · {edit.field} · {decision.purpose} · " + edit.text.strip(),
        result_id=edit.id,
    )
    row = snap.records[edit.step]
    meta = {
        "step": edit.step,
        "field": edit.field,
        "purpose": decision.purpose,
        "source": review_source(row),
        "action": edit.action,
        "id": item.id,
        "created": int(time.time()),
    }
    for prior in m.items:
        if (
            prior.field_review
            and prior.status == "open"
            and all(prior.field_review[k] == meta[k] for k in ("step", "field", "purpose"))
        ):
            prior.status = "superseded"
            item.supersedes = prior.id
    item.field_review = meta
    m.items.append(item)


def bind_reviews(m: Memory, digest: dict) -> None:
    """Materialize active annotations only from local memory, never model or client fields."""
    rows = digest.get("steps", [])
    for row in rows:
        row.pop("field_reviews", None)
    for item in m.items:
        meta = item.field_review
        if not meta or item.status != "open":
            continue
        matches = [row for row in rows if row["key"] == meta["step"]]
        if len(matches) != 1 or review_source(matches[0]) != meta["source"]:
            item.status = "stale"
            item.reason = "复核依据已变化"
        else:
            matches[0].setdefault("field_reviews", []).append(meta)


def refresh(m: Memory, digest: dict) -> None:
    invalid = set()
    versions: dict[tuple, str] = {}
    for i in m.items:
        if i.status == "stale" or not (i.request or i.origin == "model"):
            continue
        key = (i.request.task, tuple(i.request.scope or [])) if i.request else (None, ())
        if key not in versions:
            versions[key] = source_version(digest, i.request)
        if i.source_version != versions[key]:
            invalid.add(i.id)
    # Propagate even when a correction or dispute intervened.
    while more := {
        i.id for i in m.items if i.id not in invalid and invalid.intersection(i.depends_on)
    }:
        invalid.update(more)
    for i in m.items:
        if i.id in invalid and i.status in ("supported", "open", "disputed"):
            i.status = "stale"
            i.reason = "依据已更新"


def apply_record(m: Memory, digest: dict, record: dict) -> None:
    for raw in record.get("research_results", []):
        result = AnalysisResult.model_validate(raw)
        if result.dataset.target != f"{m.target['kind']}:{m.target['id']}":
            raise ValueError("Wrong analysis target")
        version = source_version(digest, result.request)
        if any(
            i.request == result.request and i.source_version == version and i.status != "stale"
            for i in m.items
        ):
            continue
        older = next(
            (
                i
                for i in reversed(m.items)
                if i.request == result.request and i.status == "stale"
            ),
            None,
        )
        if older:
            older.status = "superseded"
            older.reason = "已重新核算"
        body = render(result)
        summary = body.split("\n\n|")[0].replace("## ", "").strip()[:600]
        # Keep a bounded preview of local results, never model prose.
        if result.values and result.request.operation in (
            "rank",
            "compare",
            "convert",
            "difference",
        ):
            summary += "\n" + "\n".join(l for l in body.splitlines() if l.startswith("|"))[:320]
        item = Item(
            kind="finding" if result.values else "risk",
            origin="program",
            status="supported" if result.values else "open",
            text=summary,
            result_id=result.id,
            supersedes=older.id if older else None,
            source_version=version,
            request=result.request,
        )
        m.items.append(item)
        for check in result.checks:
            if result.values and check.outcome != "pass":
                m.items.append(
                    Item(kind="risk", origin="program", text=check.reason, depends_on=[item.id])
                )
    for raw in record.get("proposals", []):
        proposal = Proposal.model_validate(raw)
        if not any(i.text == proposal.text and i.kind == proposal.kind for i in m.items):
            m.items.append(
                Item(
                    kind=proposal.kind,
                    origin="model",
                    text=proposal.text,
                    source_version=source_version(digest, None),
                )
            )


def edit(m: Memory, change: Edit) -> None:
    item = next((i for i in m.items if i.id == change.id), None)
    if not item or item.note_field or item.status in ("superseded", "stale"):
        raise ValueError("Inactive research item")
    if change.action == "dispute" and item.kind != "finding":
        raise ValueError("Only findings may be disputed")
    if change.action == "correct":
        if not change.text.strip():
            raise ValueError("Empty correction")
        m.items.append(
            Item(
                origin="user",
                kind="review",
                text=change.text.strip(),
                supersedes=item.id,
                depends_on=[item.id],
            )
        )
    item.status = "disputed" if change.action == "dispute" else "superseded"
    item.reason = {"dispute": "用户质疑", "correct": "用户更正", "close": "用户关闭"}[
        change.action
    ]


def context(memory: dict) -> dict:
    """Only active records can influence future turns. Preserve risks separately."""
    active = [
        i for i in memory.get("items", []) if i["status"] in ("supported", "open", "disputed")
    ]
    out = {}
    for name in ("goal", "risk", "question", "review", "hypothesis", "finding", "preference"):
        rows = [
            {
                "origin": i["origin"],
                "status": i["status"],
                "text": i["text"],
                "result_id": i["result_id"],
            }
            for i in active
            if i["kind"] == name
        ]
        if rows:
            out[name] = rows[-8:]
    return out
