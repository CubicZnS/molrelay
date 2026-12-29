"""Deterministic sample-level analyses. Every paired observation shares one row ID."""

import json
import statistics as stats

from .gaussian_checks import prerequisites
from .research_checks import CheckResult, check_request
from .research_data import (
    AnalysisRequest,
    Contract,
    Dataset,
    Row,
    build_snapshot,
    convert,
    fingerprint,
    select_dataset,
)
from .research_question import QuestionPlan, bind_question, check_group


class AnalysisResult(Contract):
    id: str
    operation_version: int = 1
    question: QuestionPlan | None = None
    dataset: Dataset
    request: AnalysisRequest
    values: list[dict]
    checks: list[CheckResult]


def correlation(x: list[float], y: list[float]) -> float:
    if len(x) < 2 or len(set(x)) < 2 or len(set(y)) < 2:
        raise ValueError("相关系数需要至少两对数据且两列均有变化")
    return stats.correlation(x, y)


def compute(rows: list[Row], d: Dataset, q: AnalysisRequest) -> dict:
    keys = [r.key for r in rows]
    y = [r.values[q.field] for r in rows]
    x = [r.values[q.x_field] for r in rows] if q.x_field else []
    op = q.operation
    if op in ("compare", "convert"):
        return {}
    if op == "rank":
        ordered = sorted(y, reverse=q.descending)
        return {"ranks": {k: ordered.index(v) + 1 for k, v in zip(keys, y)}}
    if op == "mean":
        return {"mean": stats.fmean(y)}
    if op == "summary":
        return {
            "mean": stats.fmean(y),
            "min": min(y),
            "max": max(y),
            "sd": stats.stdev(y) if len(y) > 1 else None,
        }
    if op == "difference" and q.x_field:
        if not d.units[q.field] or not d.units[q.x_field]:
            raise ValueError("差值需要两列明确的同类单位")
        return {
            "differences": {
                k: b - convert(a, d.units[q.x_field], d.units[q.field])
                for k, a, b in zip(keys, x, y)
            }
        }
    if op == "regression":
        if len(set(x)) < 2:
            raise ValueError("回归至少需要两个不同的自变量值")
        fit = stats.linear_regression(x, y)
        return {"slope": fit.slope, "intercept": fit.intercept}
    r = correlation(x, y)
    if op == "spearman":
        return {"rho": stats.correlation(x, y, method="ranked")}
    if op == "leave_one_out":
        omitted: dict[str, float | None] = {}
        for i, k in enumerate(keys):
            try:
                omitted[k] = correlation(x[:i] + x[i + 1 :], y[:i] + y[i + 1 :])
            except ValueError:
                omitted[k] = None
        return {"r": r, "omissions": omitted}
    return {"r": r}


def analyze(digest: dict, request: AnalysisRequest) -> AnalysisResult:
    snap = build_snapshot(digest)
    plan = bind_question(digest, request, snapshot=snap)
    d = select_dataset(snap, request, plan)
    checks = check_request(d, request)
    values = []
    groups: dict[str, list[Row]] = {}
    for row in d.rows:
        groups.setdefault(row.group, []).append(row)
    if any(c.outcome == "block" for c in checks):
        groups.clear()
    for group, rows in groups.items():
        keys = [r.key for r in rows]
        steps = [snap.records[k] for k in keys]
        issues = prerequisites(steps, set(d.units))
        design_problems = check_group(plan, steps)
        for rule, reason in design_problems:
            checks.append(
                CheckResult(
                    rule_id=rule,
                    outcome="block",
                    reason=reason,
                    evidence_refs=keys,
                    applies_to=group,
                )
            )
        if design_problems:
            continue
        if request.operation == "rank" and request.field in ("gibbs_hartree", "delta_g_kj_mol"):
            checks.append(
                CheckResult(
                    rule_id="exploratory",
                    outcome="warn",
                    reason="按候选值作探索性排序，未核定去重与布居，不能推断全局最低点",
                    evidence_refs=keys,
                    applies_to=group,
                )
            )
        if any(
            s.get("geometry_check") == "independent" and s.get("task") in ("td", "sp")
            for s in steps
        ):
            checks.append(
                CheckResult(
                    rule_id="independent",
                    outcome="unknown",
                    reason="使用独立输入，未声明继承优化后的结构",
                    evidence_refs=keys,
                    applies_to=group,
                )
            )
        raw = request.operation in ("compare", "convert")
        for rule, why in issues:
            checks.append(
                CheckResult(
                    rule_id=rule,
                    outcome="warn" if raw else "block",
                    reason=why,
                    evidence_refs=keys,
                    applies_to=group,
                )
            )
        if issues and not raw:
            continue
        try:
            answer = compute(rows, d, request)
            json.dumps(answer, allow_nan=False)
        except (ValueError, ArithmeticError) as exc:
            checks.append(
                CheckResult(
                    rule_id="numeric",
                    outcome="block",
                    reason=str(exc),
                    evidence_refs=keys,
                    applies_to=group,
                )
            )
            continue
        if request.operation in ("pearson", "spearman", "regression", "leave_one_out"):
            checks.append(
                CheckResult(
                    rule_id="association",
                    outcome="warn",
                    reason="仅描述样本关系，不能推断因果。可逐点剔除检查敏感性",
                    evidence_refs=keys,
                    applies_to=group,
                )
            )
        values.append({"group": group, "keys": keys, "n": len(rows), **answer})
    rid = fingerprint([d.revision, request.model_dump(), 1])[:16]
    if not values:
        plan.policy = "block"
        plan.reason = next((c.reason for c in checks if c.outcome == "block"), "无可用结果")
    return AnalysisResult(
        id=rid, dataset=d, request=request, values=values, checks=checks, question=plan
    )
