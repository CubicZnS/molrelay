"""Bind proposed roles to recorded observations before any statistical operation."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Literal

from pydantic import Field, model_validator

from .contracts import Strict

if TYPE_CHECKING:
    from .research_data import AnalysisRequest, EvidenceSnapshot

PRIVATE = {
    "job_id",
    "worker",
    "error",
    "updated",
    "state",
    "scientific_status",
    "artifact_versions",
    "review_refs",
}


class Design(Strict):
    factors: list[str] = Field(default_factory=list, max_length=8)
    controls: list[str] = Field(default_factory=list, max_length=16)
    strata: list[str] = Field(default_factory=list, max_length=4)
    independent_id: str | None = None
    pair_key: str | None = None

    @model_validator(mode="after")
    def distinct(self):
        roles = self.factors + self.controls + self.strata
        if len(set(roles)) != len(roles):
            raise ValueError("Ambiguous variable roles")
        return self


class QuestionPlan(Strict):
    version: Literal["question-v1"] = "question-v1"
    id: str
    target: str
    revision: str
    purpose: str
    response: str
    predictor: str | None
    scope: list[str]
    observation_unit: str = "key"
    design: Design
    required: list[str]
    origins: dict[str, str]
    policy: Literal["describe", "compare", "stratify", "block"]
    reason: str = ""


def bind_question(
    digest: dict, proposal: AnalysisRequest, *, snapshot: EvidenceSnapshot | None = None
) -> QuestionPlan:
    from .research_data import CONDITION_FIELDS, UNITS, build_snapshot, fingerprint

    snap = snapshot or build_snapshot(digest)
    q = proposal
    design = q.design or Design()
    if design.strata and q.group_by:
        raise ValueError("Choose strata or group_by")
    if q.group_by and q.group_by != "condition" and q.group_by in design.factors:
        raise ValueError("Conflicting grouping role")
    universe = set(snap.expected_ids if snap.expected_ids is not None else snap.records)
    keys = set(q.scope or universe)
    if not keys <= universe:
        raise ValueError("Unknown scope")
    if q.task:
        wrong = {
            k
            for k in keys
            if k not in snap.duplicate_ids
            and snap.records.get(k, {}).get("task") not in (None, q.task)
        }
        if wrong and q.scope:
            raise ValueError("Task and explicit scope disagree")
        keys -= wrong
    fields = [q.field] + ([q.x_field] if q.x_field else [])
    roles = design.factors + design.controls + design.strata
    if (
        q.field in roles
        or q.x_field in design.controls + design.strata
        or q.field == q.group_by
    ):
        raise ValueError("Response or predictor has conflicting roles")
    ids = [k for k in (design.independent_id, design.pair_key) if k]
    for name in roles + ids:
        if name in PRIVATE or not any(
            name in row and type(row[name]) in (str, int, float, bool, type(None))
            for row in snap.records.values()
        ):
            raise ValueError("Unknown or private design variable")
    if any(k in PRIVATE or k == "key" for k in fields):
        raise ValueError("Not an observable")
    if q.design and any(
        k not in UNITS and not any(k in r for r in snap.records.values()) for k in fields
    ):
        raise ValueError("Unknown response")
    policy: Literal["describe", "compare", "stratify", "block"] = (
        "describe" if q.operation in ("compare", "convert", "summary") else "compare"
    )
    if q.group_by or design.strata:
        policy = "stratify"
    reason = ""
    if not keys:
        policy = "block"
        reason = "没有匹配的观测。"
    origins = {
        "scope": "explicit" if q.scope else "roster",
        "response": "request",
        "roles": "proposal" if q.design else "default",
        "observation_unit": "record",
    }
    grouping: list[str] = [q.group_by] if q.group_by else []
    if q.group_by == "condition":
        grouping = [
            k
            for k in (*CONDITION_FIELDS, "condition")
            if any(k in snap.records.get(key, {}) for key in keys)
        ]
    return QuestionPlan(
        id=fingerprint([snap.target, snap.revision, q.model_dump()])[:16],
        target=snap.target,
        revision=snap.revision,
        purpose=q.operation,
        response=q.field,
        predictor=q.x_field,
        scope=sorted(keys),
        design=design,
        required=list(dict.fromkeys(fields + roles + ids + grouping)),
        origins=origins,
        policy=policy,
        reason=reason,
    )


def check_group(plan: QuestionPlan, steps: list[dict]) -> list[tuple[str, str]]:
    """Check the actual group, including controls not present in the displayed table."""
    problems = []
    design = plan.design
    for k in design.controls + design.factors + design.strata:
        if any(k not in s or (s[k] is None and k != "solvent") for s in steps):
            problems.append(("design", f"缺少设计变量 {k}，不能验证比较条件"))
        elif (
            k in design.controls and len({json.dumps(s[k], sort_keys=True) for s in steps}) > 1
        ):
            problems.append(("design", f"控制变量 {k} 不一致，请分层或缩小范围"))
    for role, identifier in (("独立样本", design.independent_id), ("配对", design.pair_key)):
        if identifier:
            values = [s.get(identifier) for s in steps]
            if any(type(x) not in (int, str) or x == "" for x in values) or len(
                set(values)
            ) != len(values):
                problems.append(
                    ("design", f"{role}标识 {identifier} 缺失或重复，不能当作独立观测")
                )
    return problems
