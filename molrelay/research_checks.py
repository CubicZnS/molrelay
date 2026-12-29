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
    limited = [v for v in d.decisions if v.status == "limited" and v.step in d.included_ids]
    if limited:
        checks.append(
            CheckResult(
                rule_id="limited",
                outcome="warn",
                reason="有限使用：" + "、".join(dict.fromkeys(v.reason for v in limited)),
                evidence_refs=list(dict.fromkeys(v.step for v in limited)),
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


class ReportView(Contract):
    result_ids: list[str]
    plot: Literal["bar", "line"] | None = None


def check_result(results: list[dict], text: str) -> dict:
    """Only display choices cross the writer boundary. No arbitrary scientific prose."""
    claim = ReportView.model_validate_json(text)
    if claim.result_ids != [r["id"] for r in results]:
        raise ValueError("Unresolved result reference")
    return claim.model_dump(exclude_none=True)
