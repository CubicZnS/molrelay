"""Field-level eligibility derived from recorded provenance, never from planner prose."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from .contracts import Strict

if TYPE_CHECKING:
    from .research_data import EvidenceSnapshot
    from .research_question import QuestionPlan


class UseDecision(Strict):
    version: Literal["quality-v1"] = "quality-v1"
    step: str
    field: str
    purpose: str
    status: Literal["usable", "limited", "blocked", "unknown"]
    reason: str
    issues: list[str]
    dependencies: list[str]
    source_version: str
    review_id: str | None = None


def _sources(graph: dict, field: str) -> set[str]:
    visited: set[str] = set()

    def walk(node: str, path: set[str]) -> None:
        if node in path or len(path) > 32:
            raise ValueError("Cyclic or deep dependency")
        if node in visited:
            return
        visited.add(node)
        if node not in graph:
            return
        children = graph[node]
        if not isinstance(children, list) or not children:
            raise ValueError("Unknown dependencies")
        for child in children:
            if not isinstance(child, str) or not child:
                raise ValueError("Invalid dependency")
            walk(child, path | {node})

    walk(field, set())
    return visited


def _assess(row: dict, field: str, purpose: str, source: str) -> UseDecision:
    from .gaussian_checks import independent_log_field

    step = row["key"]
    issues = list(row.get("issues") or [])
    status = row.get("scientific_status", "normal" if "state" not in row else None)
    deps = {field}
    review = next(
        (
            v
            for v in reversed(row.get("field_reviews", []))
            if v["field"] == field
            and v["purpose"] == purpose
            and v["source"] == review_source(row)
        ),
        None,
    )

    def decision(level, reason):
        return UseDecision(
            step=step,
            field=field,
            purpose=purpose,
            status=level,
            reason=reason,
            issues=issues,
            dependencies=sorted(deps),
            source_version=source,
            review_id=review["id"] if review else None,
        )

    if row.get("input_conflicts"):
        return decision("blocked", "输入与证据来源冲突")
    if review and review["action"] == "exclude":
        return decision("blocked", "此用途已由人工复核排除")
    if status == "normal" and not row.get("quality_issues"):
        return decision("usable", "检查通过")
    if status not in ("normal", "review"):
        return decision("unknown", "质量状态未通过或未知")
    if independent_log_field(row, field):
        deps.add("job.log")
        return decision("limited", "复核项仅涉及独立电子结构文件，保留日志观测")
    graph = row.get("dependencies", {})
    problems = row.get("quality_issues", [])
    if not isinstance(graph, dict) or field not in graph or not problems:
        return decision("unknown", "缺少可核验的字段依赖")
    try:
        deps = _sources(graph, field)
        indexed = {p["id"]: p["source"] for p in problems}
        if (
            not all(isinstance(v, str) and v for v in indexed.values())
            or len(indexed) != len(problems)
            or set(issues) != set(indexed)
        ):
            raise ValueError("Unmapped issue")
    except (TypeError, ValueError, KeyError):
        return decision("unknown", "依赖不完整或存在环路")
    if deps.intersection(indexed.values()):
        return decision("blocked", "指标依赖存在质量问题的来源")
    return decision("limited", "已登记的质量问题与本指标来源独立")


def assess_use(snapshot: EvidenceSnapshot, plan: QuestionPlan) -> list[UseDecision]:
    if snapshot.target != plan.target or snapshot.revision != plan.revision:
        raise ValueError("Stale question")
    return [
        _assess(snapshot.records[k], field, plan.purpose, snapshot.source_versions[k])
        for k in plan.scope
        if k in snapshot.records
        and k not in snapshot.duplicate_ids
        and snapshot.records[k].get("state", "succeeded") == "succeeded"
        for field in plan.required
    ]


def review_source(row: dict) -> str:
    from .research_data import fingerprint

    return fingerprint(
        {
            k: v
            for k, v in row.items()
            if k not in ("field_reviews", "elapsed_seconds", "worker", "updated")
        }
    )
