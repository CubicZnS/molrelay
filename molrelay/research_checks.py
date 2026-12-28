"""Checks apply to one request or group. Unknown evidence never certifies a claim."""

from typing import Literal

from .research_data import AnalysisRequest, Contract, Dataset


class CheckResult(Contract):
    rule_id: str
    outcome: Literal["pass", "warn", "block", "unknown"]
    reason: str
    evidence_refs: list[str]
    applies_to: str = "范围"
    version: int = 1


def check_request(dataset: Dataset, request: AnalysisRequest) -> list[CheckResult]:
    d = dataset
    checks = []
    if d.expected_ids is None or d.missing_ids or d.exclusions or d.unexpected or request.scope:
        checks.append(
            CheckResult(
                rule_id="coverage",
                outcome="warn",
                reason="仅描述已纳入的子集，不能代表总体",
                evidence_refs=d.included_ids,
            )
        )
    unit_errors = [k for k, v in d.exclusions.items() if v == "单位不兼容或换算溢出"]
    if unit_errors:
        checks.append(
            CheckResult(
                rule_id="unit",
                outcome="block",
                reason="单位冲突，需统一单位后再计算",
                evidence_refs=unit_errors,
            )
        )
    if not d.rows:
        checks.append(
            CheckResult(
                rule_id="empty",
                outcome="block",
                reason="没有合格数据，请核对字段、单位及范围",
                evidence_refs=d.missing_ids + list(d.exclusions),
            )
        )
    if any(
        f.startswith("strongest_transition.") for f in (request.field, request.x_field or "")
    ):
        checks.append(
            CheckResult(
                rule_id="identity",
                outcome="unknown",
                reason="只比较最大振子强度对应的观测值，跃迁身份需另行核实",
                evidence_refs=d.included_ids,
            )
        )
    return checks


def check_result(results: list[dict], text: str, *, allow_new_work: bool = True) -> dict:
    """The writer may choose a view and offer a hypothesis, never supply a data cell."""
    import json
    import re

    claim = json.loads(text)
    if not isinstance(claim, dict) or set(claim) - {"result_ids", "hypothesis", "plot"}:
        raise ValueError("Invalid claim")
    if claim.get("result_ids") != [r["id"] for r in results]:
        raise ValueError("Unresolved result reference")
    if claim.get("plot") not in (None, "bar", "line"):
        raise ValueError("Invalid plot")
    note = claim.get("hypothesis", "")
    if (
        not isinstance(note, str)
        or len(note) > 500
        or re.search(r"[\d\[\]<>|\n]|全量|总体|证明|确认|必然|第一|全局|^#", note)
    ):
        raise ValueError("Unverified figure or claim")
    if note and any(r["checks"] or not r["values"] for r in results):
        raise ValueError("Unresolved prerequisites")
    if (
        note
        and not allow_new_work
        and re.search(r"重新计算|重新提交|重新跑|重算|再计算|再跑|重做", note)
    ):
        raise ValueError("Unneeded recalculation on sufficient evidence")
    return claim
