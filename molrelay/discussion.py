"""Bounded local evidence selection for Gaussian result conversations."""

import math
import re
from collections import Counter
from typing import Any

from pydantic import Field

from .contracts import Strict
from .research_data import CONDITION_FIELDS, condition


class ResearchContext(Strict):
    goal: str = Field(default="", max_length=600)
    preference: str = Field(default="", max_length=400)
    hypothesis: str = Field(default="", max_length=600)
    review: str = Field(default="", max_length=1200)
    questions: str = Field(default="", max_length=600)


def transitions(section: dict) -> list[dict]:
    """Only expose numeric Gaussian transitions. Preserve original state indices."""
    rows = []
    for row in section.get("excitations") or []:
        if not isinstance(row, dict) or type(row.get("state")) is not int:
            continue
        if row["state"] <= 0 or not all(
            type(row.get(k)) in (int, float) and math.isfinite(row[k])
            for k in ("eV", "nm", "f")
        ):
            continue
        rows.append({k: row[k] for k in ("state", "eV", "nm", "f")})
    return rows


def strongest_groups(steps: list[dict]) -> list[dict]:
    """Per-candidate maximum f, then descriptive ranges. No spectral broadening."""
    groups: dict[tuple, list[dict]] = {}
    for step in steps:
        if step.get("state") != "succeeded" or step.get("scientific_status") != "normal":
            continue
        peak = step.get("strongest_transition")
        if peak and peak["f"] > 0:
            groups.setdefault(condition(step), []).append(step)
    result = []
    for members in groups.values():
        wavelengths = [s["strongest_transition"]["nm"] for s in members]
        first = members[0]
        result.append(
            {
                "solvent": first.get("solvent"),
                "method": first.get("method"),
                "basis": first.get("basis"),
                "steps": [s["key"] for s in members],
                "range_nm": [min(wavelengths), max(wavelengths)],
                "mean_nm": round(sum(wavelengths) / len(wavelengths), 5),
            }
        )
    return result


def context_window(history: list[dict[str, str]]) -> tuple[list[dict], list[str]]:
    """Retain the exact question and recent exchanges, compact older user intent only."""
    if len(history) <= 3 and sum(len(m["content"]) for m in history) <= 6000:
        return history, []
    recent = history[-5:]
    window = [{"role": m["role"], "content": m["content"][:1200]} for m in recent[:-1]]
    earlier = [m["content"][:180] for m in history[:-5] if m["role"] == "user"]
    return [*window, history[-1]], list(dict.fromkeys(earlier[:2] + earlier[-4:]))


def _solvents(text: str, steps: list[dict]) -> set:
    aliases = {
        "气相": None,
        "真空": None,
        "gas phase": None,
        "甲苯": "Toluene",
        "二氯甲烷": "Dichloromethane",
        "乙醇": "Ethanol",
        "乙腈": "Acetonitrile",
        "水中": "Water",
        "水相": "Water",
        "水溶液": "Water",
    }
    selected = {value for label, value in aliases.items() if label in text}
    if re.search(r"水(?:$|[，、。与和的里下]|\s)", text):
        selected.add("Water")
    for s in steps:
        solvent = s.get("solvent")
        if solvent and str(solvent).lower() in text:
            selected.add(solvent)
    return selected


def sample_scope(digest: dict, question: str) -> list[str] | None:
    """None is the complete roster. An empty explicit selection must not widen it."""
    steps = digest.get("steps", [])
    keys = list(
        dict.fromkeys([*(digest.get("expected_ids") or []), *(s["key"] for s in steps)])
    )
    text = question.lower()
    tokens = set(re.findall(r"[a-z0-9_-]+", text))
    named = {k for k in keys if k.lower() in tokens}
    suffixes = {v for v in tokens if re.fullmatch(r"c\d+", v)}
    solvents = _solvents(text, steps)
    # A candidate in a global claim is not a restriction on its competitors.
    if (
        len(named) == 1
        and not re.search(r"仅|只看|\bonly\b", text)
        and re.search(
            r"最|排名|排行|全体|全部|其他|\b(?:all|best|worst|lowest|highest|rank|others)\b",
            text,
        )
    ):
        named.clear()
        suffixes.clear()
    if not (named or suffixes or solvents):
        return None
    eligible = {s["key"] for s in steps if "solvent" in s and s["solvent"] in solvents}
    return [
        k
        for k in keys
        if k in named
        or (
            (not (named or suffixes) or k.lower().split("-")[-1] in suffixes)
            and (not solvents or k in eligible)
        )
    ]


def observation(digest: dict, question: str) -> str | None:
    """Render only exact, non-inferential requests over the local roster."""
    from .research_data import UNITS, numeric
    from .research_report import METRICS

    text = question.strip().rstrip("？?。！!").strip()
    rows = digest.get("steps", [])
    if re.fullmatch(
        r"(?:(?:本批次|这个批次|当前批次|总共|一共|共有|有|共|总计|包含|请问|\s)*(?:几|多少)个?步骤|how many steps(?: are there)?)",
        text,
        re.IGNORECASE,
    ):
        return f"当前有 {len(rows)} 条步骤记录，涉及 {len({s['key'] for s in rows})} 个不同的步骤标识。"
    scope = sample_scope(digest, text)
    if not scope or len(scope) != 1:
        return None
    selected = [s for s in rows if s["key"] == scope[0]]
    if len(selected) != 1:
        return None
    row = selected[0]
    if row.get("quality_issues") or row.get("input_conflicts"):
        return None
    match = re.fullmatch(
        r"(?:请问|查看|只看|查询|显示|show|get)?\s*"
        + re.escape(scope[0])
        + r"\s*的?\s*(.+?)(?:是多少|多少)?",
        text,
        re.IGNORECASE,
    )
    if not match:
        return None
    metrics = {**METRICS, **{k: k for k in row.get("units", {}) if k not in METRICS}}
    for key, label in metrics.items():
        if match[1].strip().casefold() not in (key.casefold(), label.casefold()):
            continue
        if key not in UNITS and (
            "." in key or key not in row or key in {"job_id", "worker", "updated", "error"}
        ):
            continue
        if (
            row.get("state", "succeeded") != "succeeded"
            or row.get("scientific_status", "normal") != "normal"
        ):
            return None
        value = numeric(row, key)
        if value is not None:
            unit = row.get("units", {}).get(key, UNITS.get(key, ""))
            return f"{scope[0]} · {label}（记录值）= {value:.12g} {unit}".strip()
    return None


def select_evidence(digest: dict, question: str, research: dict | None = None) -> dict:
    """Select read-only views from this target only. No paths or executable model input."""
    steps = digest.get("steps", [])
    context = ResearchContext.model_validate(research or {}).model_dump()
    text = question.lower()
    wanted = sample_scope(digest, question)
    if wanted is not None:
        steps = [s for s in steps if s["key"] in wanted]
    state_ids = {
        int(n)
        for n in re.findall(
            r"(?:\bs\s*|第\s*(?=\d+\s*(?:个?激发态|态))|激发态\s*)(\d{1,3})", text, re.ASCII
        )
    }
    views: list[str] = []
    if (
        re.search(
            r"变色|光谱|跃迁|吸收|激发|振子|波长|红移|蓝移|\btd\b|spectr|oscillator|solvat|wavelength",
            text,
        )
        or state_ids
    ):
        views.append("transitions")
    if re.search(r"构象|布居|排序|排名|自由能|热力学|gibbs|conformer|δg", text):
        views.append("thermochemistry")
    if re.search(r"虚频|复核|异常|失败|质量|检查|review|fail", text):
        views.append("quality")
    if (
        not views
        and not wanted
        and re.search(r"变色|光谱|吸收|激发|solvatochrom", context["goal"].lower())
    ):
        views.append("transitions")
    out: dict[str, Any] = {
        "batch": digest.get("batch"),
        "coverage": digest.get("coverage"),
        "research_notes": context,
        "views": views or ["overview"],
        "issue_counts": dict(
            Counter(
                "density.cube" if "density.cube" in issue else issue
                for s in steps
                for issue in s.get("issues", [])
            )
        ),
    }
    if re.fullmatch(r"(你好|您好|在吗|hi|hello)[？?!！。\s]*", text):
        return {"views": ["greeting"]}
    if wanted is None and (not views or "thermochemistry" in views):
        for key in ("conformer_v1", "eligible_subset", "symmetry_diagnostics"):
            if digest.get(key):
                out[key] = digest[key]
    rows = []
    for s in steps:
        # Views only add bulky detail (excitation arrays, conformer tables).
        # They must not remove the compact per-step facts: a ranking question
        # that happens to match one word would otherwise hide every TD row.
        row = {
            k: v
            for k, v in s.items()
            if k not in ("job_id", "electronic", "excitations", "artifact_versions")
            and v is not None
        }
        if "solvent" in s:
            row["solvent"] = s["solvent"]
        if "excitations" in s and (wanted or "transitions" in views):
            row["excitations"] = [
                t for t in s["excitations"] if not state_ids or t["state"] in state_ids
            ]
        if s.get("electronic") and (
            wanted or re.search(r"轨道|电子|密度|homo|lumo|cube", text)
        ):
            row["electronic"] = s["electronic"]
        rows.append(row)
    out["steps"] = rows
    if not wanted and not state_ids:
        out["strongest_by_condition"] = strongest_groups(rows)
    return out


# Exact commands that the panel resolves locally without calling a model.
STYLE_COMMANDS = frozenset(
    {
        "散点图",
        "折线图",
        "柱状图",
        "表格",
        "合并",
        "分组",
        "蓝色",
        "绿色",
        "紫色",
        "橙色",
        "青色",
        "升序",
        "降序",
        "按升序排列",
        "按降序排列",
        "隐藏图例",
        "图例",
        "显示标签",
        "标签",
        "隐藏标签",
        "按组着色",
        "撤销",
        "恢复上一版",
        "撤销上一步",
    }
)

_STYLE_PREFIX = re.compile(
    r"^(?:请|帮我|把图|把这张图|将图|给我|改成|换成|切换为|改为|用|显示)+"
)
_SMALLTALK = re.compile(
    r"(?:你好|您好|在吗|hi|hello|谢谢|thanks?)[？?!！。，,\s]*", re.IGNORECASE
)


def style_only(question: str) -> bool:
    """Recognise the panel's own display-edit commands, not data questions."""
    key = _STYLE_PREFIX.sub("", question.strip()).rstrip("。！!？? ")
    return key in STYLE_COMMANDS


def _smalltalk(question: str) -> bool:
    return bool(_SMALLTALK.fullmatch(question.strip()))


def _conflict(
    kind: str,
    label: str,
    reason: str,
    distinguish: str,
    scope: list[str],
    severity: str = "block",
) -> dict:
    return {
        "kind": kind,
        "label": label,
        "reason": reason,
        "distinguish": distinguish,
        "scope": scope,
        "severity": severity,
    }


def conflicts(digest: dict, question: str = "") -> list[dict]:
    """Evidence contradictions that can change what the current evidence supports.

    The result is deterministic and target-local. It never calls a model, reads a
    file or writes anything. Empty means no conflict was detected, not that the
    data are complete or valid.
    """
    steps = [s for s in digest.get("steps") or [] if isinstance(s, dict)]
    selected = sample_scope(digest, question)
    if selected is not None:
        steps = [s for s in steps if s["key"] in selected]
    all_keys = [str(s.get("key")) for s in steps if s.get("key") is not None]
    out: list[dict] = []
    duplicates = sorted(k for k, n in Counter(all_keys).items() if n > 1)
    if duplicates:
        out.append(
            _conflict(
                "duplicate_key",
                "步骤键重复",
                "步骤 key 重复（{}）。同一个 key 对应多条记录，排名或汇总的样本集合无法确定。".format(
                    "、".join(duplicates)
                ),
                "请对照原始清单逐条核实来源。重复标识不能用于定位日志。",
                duplicates,
            )
        )

    usable = [
        s
        for s in steps
        if s.get("state") in (None, "succeeded")
        and s.get("scientific_status") in (None, "normal")
    ]
    if len(usable) > 1:
        conditions = [condition(s) for s in usable]
        if len(set(conditions)) > 1:
            varying = [
                f
                for i, f in enumerate(CONDITION_FIELDS)
                if i < max(len(c) for c in conditions) and len({c[i] for c in conditions}) > 1
            ]
            if varying:
                out.append(
                    _conflict(
                        "condition",
                        "参考条件不一致",
                        "同批步骤的参考条件不一致：{}".format("、".join(varying)),
                        "只用相同条件组 (condition) 比较；必要时用 analyze_results 的 group_by 重新分析，不要跨条件排名。",
                        [str(s.get("key")) for s in usable if s.get("key") is not None],
                    )
                )
        states: dict[tuple, set[int]] = {}
        for s, c in zip(usable, conditions, strict=True):
            peak = s.get("strongest_transition") or {}
            if isinstance(peak, dict) and isinstance(peak.get("state"), int):
                states.setdefault(c, set()).add(peak["state"])
        unstable = sorted(k for keys in states.values() if len(keys) > 1 for k in keys)
        if unstable:
            out.append(
                _conflict(
                    "state_identity",
                    "跃迁态身份不确定",
                    "相同条件下 strongest_transition.state 不一致（{}）。不能只凭态编号断言是同一跃迁。".format(
                        "、".join(str(v) for v in unstable)
                    ),
                    "先重读各步激发态列表，确认态身份；否则只比较观测值，不比较态编号。",
                    [str(s.get("key")) for s in usable if s.get("key") is not None],
                    "warn",
                )
            )

    units_by_field: dict[str, set[str]] = {}
    for s in steps:
        for field, unit in (s.get("units") or {}).items():
            units_by_field.setdefault(str(field), set()).add(str(unit))
    mixed_units = sorted(f for f, values in units_by_field.items() if len(values) > 1)
    if mixed_units:
        out.append(
            _conflict(
                "unit",
                "单位冲突",
                "同一字段出现多种单位：{}".format("、".join(mixed_units)),
                "先用 convert 或带目标单位的 analyze_results 统一单位；无法换算的单位必须排除。",
                [str(s.get("key")) for s in steps if s.get("key") is not None],
            )
        )

    reviewed = [str(s.get("key")) for s in steps if s.get("scientific_status") == "review"]
    if reviewed:
        out.append(
            _conflict(
                "review",
                "科学检查需复核",
                "以下步骤的 scientific_status=review：{}".format("、".join(reviewed)),
                "先核对质量检查和原始日志，确认问题是否成立；复核前不能进入确定结论。",
                reviewed,
            )
        )

    abnormal = [
        str(s.get("key"))
        for s in steps
        if s.get("termination") not in (None, "normal")
        or (
            s.get("analysis_status") not in (None, "normal")
            and s.get("scientific_status") != "review"
        )
    ]
    if abnormal:
        out.append(
            _conflict(
                "termination",
                "终止或分析状态异常",
                "终止或分析状态异常：{}".format("、".join(abnormal)),
                "先用 get_section / search_logs 读取最后一段日志，确认终止与分析状态；异常时相关派生结论不成立。",
                abnormal,
            )
        )

    mismatched = [str(s.get("key")) for s in steps if s.get("input_conflicts")]
    if mismatched:
        out.append(
            _conflict(
                "identity",
                "任务清单与摘要冲突",
                "任务清单与回传 summary 的字段不一致：{}".format("、".join(mismatched)),
                "先核对原始 job 输入 .gjf 与 summary 的条件字段，确认可信来源后才能用于结论。",
                mismatched,
            )
        )

    geometry = [str(s.get("key")) for s in steps if s.get("geometry_check") == "different"]
    if geometry:
        out.append(
            _conflict(
                "geometry",
                "下游输入与上游几何不一致",
                "下游输入与声明的上游输出不一致：{}".format("、".join(geometry)),
                "对照两步的坐标与原子序；不一致则依赖该几何的结论不成立。",
                geometry,
            )
        )

    memory = digest.get("research_memory") or {}
    for item in memory.get("finding") or []:
        if isinstance(item, dict) and item.get("status") == "disputed":
            dispute = _conflict(
                "disputed",
                "研究记录有异议",
                "有被质疑的发现：{}".format(str(item.get("text") or "").splitlines()[0][:180]),
                "先说明支持该发现的计算与用户的反驳；用当前证据重新核算再决定是否采信。",
                [],
                "review",
            )
            dispute["supports"] = [str(item.get("text") or "").splitlines()[0][:180]]
            dispute["against"] = ["用户的质疑/更正"]
            out.append(dispute)
    return out


def _result_conflicts(results: list[dict] | None) -> list[dict]:
    if not results:
        return []
    out: list[dict] = []
    for result in results:
        for check in result.get("checks") or []:
            outcome = check.get("outcome")
            if outcome not in ("block", "unknown") and check.get("rule_id") not in (
                "reference",
                "termination",
                "geometry",
                "dependency",
                "identity",
                "stationary",
            ):
                continue
            rule = str(check.get("rule_id") or "check")
            kind = "condition" if rule == "reference" else rule
            if rule == "identity" and outcome == "unknown":
                kind = "state_identity"
            out.append(
                {
                    "kind": kind,
                    "label": _CHECK_LABELS.get(rule, kind),
                    "reason": str(check.get("reason") or kind),
                    "distinguish": _CHECK_DISTINGUISH.get(
                        rule, "按最小补证步骤核实后再下结论。"
                    ),
                    "scope": list(check.get("evidence_refs") or []),
                    "severity": str(outcome),
                }
            )
    return out


_CHECK_LABELS = {
    "coverage": "范围不完整",
    "unit": "单位冲突",
    "identity": "来源或态身份冲突",
    "geometry": "几何依赖冲突",
    "dependency": "上游几何来源未核实",
    "termination": "终止或分析状态异常",
    "reference": "参考条件不一致",
    "stationary": "驻点性质未满足",
    "exploratory": "探索性排序",
    "association": "关联性限制",
    "independent": "独立输入未声明依赖",
    "numeric": "数值条件不足",
    "empty": "没有合格数据",
}
_CHECK_DISTINGUISH = {
    "coverage": "先核对缺失、排除和清单外步骤；只在已纳入的范围里下结论。",
    "unit": "先用 convert 统一到同族单位；不能换算的单位必须排除。",
    "identity": "先核对任务清单、回传摘要与激发态表，确认来源或态身份。",
    "geometry": "先对照两步的坐标与原子序（compare_results / get_section geometry）。",
    "dependency": "先确认 geometry_from 的声明并核对上游几何。",
    "termination": "先读最后一段日志确认 termination 和 analysis 状态。",
    "reference": "只比较相同条件组；必要时用 analyze_results 的 group_by 重新分析。",
    "stationary": "用 get_section frequencies 查看虚频与振动模式后再判断。",
    "exploratory": "已有 conformer_v1 / eligible_subset 证据可复用；先确认状态再谈正式排名。",
    "association": "用现有的逐点剔除 (leave_one_out) 检查敏感性，不推断因果。",
    "independent": "先用 compare_results 查看 geometry_from / after 是否声明了上游依赖。",
    "numeric": "先检查样本数、差异和数值条件，再决定是否需要补充数据。",
    "empty": "先确认字段、单位和范围是否齐全，再决定能否重分析。",
}


def _advice(kind: str, scope: list[str], digest: dict, results: list[dict]) -> dict | None:
    from .log_tools import proposed_read

    table = {
        "design": (
            "当前样本能否支持所选比较？",
            "控制项、分层和独立样本标识",
            "核对设计后再选择可比较的样本。",
        ),
        "duplicate_key": (
            "重复的步骤 key 中哪一条才是同一条记录？",
            "原始任务清单和各条记录的来源",
            "确认唯一记录后才能计算；否则这些 key 应从比较中排除。",
        ),
        "condition": (
            "参考条件不同的步骤还能直接比较吗？",
            "各步骤的参考条件组合（方法、基组、溶剂、温度、压力、电子态）",
            "只有同条件组内的比较才成立；否则需先分组或统一条件。",
        ),
        "unit": (
            "这些数值的单位不同，能否换算到同一基准后再比较？",
            "各步骤 units 字段和目标单位",
            "能换算则可重算；不能换算则必须排除，不能合并排名。",
        ),
        "review": (
            "scientific_status=review 的步骤是否合格？",
            "summary.analysis.issues 与原始日志的质量检查",
            "复核不通过就不能进入确定结论；通过后可重新纳入。",
        ),
        "termination": (
            "终止或分析状态异常是否代表结果不可用？",
            "最后一段 job.log 的 termination 与 analysis 状态",
            "只有确认正常终止，相关派生结论才成立。",
        ),
        "identity": (
            "任务清单与回传摘要冲突时哪一个可信？",
            "原始 job 输入 .gjf 与 summary 的条件字段",
            "以原始输入或回传证据为准；不能确认来源则停止相关结论。",
        ),
        "geometry": (
            "下游输入是否真的来自声明的上游输出？",
            "两步的最终几何坐标与原子序",
            "匹配则依赖成立；不一致则依赖该几何的结论不成立。",
        ),
        "dependency": (
            "上游几何来源是否已核实？",
            "geometry_from / after 声明与两步摘要",
            "核实依赖后相关结论才成立。",
        ),
        "stationary": (
            "该结构是否满足目标驻点要求？",
            "frequencies 的虚频数与振动模式",
            "虚频条件不满足则不能当作目标驻点。",
        ),
        "state_identity": (
            "相同条件下态编号不同，是否仍是同一跃迁？",
            "各步骤的 excitations 表与态身份",
            "同一态才可比较归属；否则只比较观测值。",
        ),
        "exploratory": (
            "现有 conformer_v1 状态是否足以做正式排名？",
            "已有 conformer_v1 / eligible_subset 结果",
            "只有完整状态才支持正式排名；否则保留探索性与限制。",
        ),
        "association": (
            "相关性是否由单个点驱动？",
            "当前配对的完整样本",
            "逐点剔除后系数明显变化就提示结果敏感，不能推断因果。",
        ),
        "independent": (
            "这一步是否真的独立，还是声明了上游几何？",
            "geometry_from / after 与 geometry_check",
            "有已核实依赖才可把上游结构当作前提。",
        ),
        "numeric": (
            "现有样本与数值条件是否支持这项计算？",
            "样本数、差异和有效值",
            "条件不满足时计算结果不可用，应先补足诊断。",
        ),
        "empty": (
            "为什么没有合格数据？",
            "缺失字段、排除原因和范围",
            "确认是字段、单位还是范围问题后再决定能否重算。",
        ),
        "coverage": (
            "缺失、排除或清单外的步骤能否改变当前结论？",
            "expected_ids、missing 与 exclusions 的逐条原因",
            "补齐后范围和分母可能改变；补齐前只能声称子集。",
        ),
        "disputed": (
            "被质疑的发现仍有没有被当前证据支持？",
            "该发现的 result_id、原始请求与用户反驳",
            "用当前数据重新核算后决定保留、更正还是撤回。",
        ),
    }
    found = table.get(kind)
    if found is None:
        return None
    hypothesis, needed, expected = found
    call = proposed_read(kind, scope, digest, results)
    if call:
        support = f"可通过 {call['tool']} 核查，结果仍需验证。"
        action = {
            "analyze_results": "reanalyze",
            "compare_results": "reuse",
            "get_section": "reread",
        }[call["tool"]]
    else:
        support = "需人工核对，当前没有可验证的自动操作。"
        action = "manual"
    priority = {"reuse": 0, "reread": 1, "reanalyze": 1}.get(action, 2)
    return {
        "kind": action,
        "request": call,
        "priority": priority,
        "scope": scope,
        "hypothesis": hypothesis,
        "needed": needed,
        "expected": expected,
        "support": support,
        "status": "proposed",
    }


def _scoped_conflicts(digest: dict, question: str, results: list[dict] | None) -> list[dict]:
    if not results:
        return conflicts(digest, question)
    issues = _result_conflicts(results)
    for result in results:
        data = result["dataset"]
        keys = set(data["included_ids"]) | set(data["exclusions"]) | set(data["missing_ids"])
        rows = [s for s in digest["steps"] if s["key"] in keys]
        # A successful conversion resolves raw unit differences. The analysis
        # checks already describe incompatible units and failed groups.
        for issue in conflicts({**digest, "steps": rows}):
            kind = issue["kind"]
            if kind == "review":
                issue["scope"] = [k for k in issue["scope"] if k in data["exclusions"]]
                if not issue["scope"]:
                    continue
                issue["reason"] = "待复核，排除受影响指标"
            if kind in ("unit", "condition"):
                continue
            if kind == "state_identity" and not any(
                k.startswith("strongest_transition.") for k in data["units"]
            ):
                continue
            issues.append(issue)
    return issues


def guidance(digest: dict, question: str = "", results: list[dict] | None = None) -> dict:
    """Rank the smallest useful next step; a display edit keeps its labels only."""
    style = style_only(question)
    if not results and (observation(digest, question) or _smalltalk(question)):
        return {"style_only": False, "conflicts": [], "next_steps": [], "status_labels": []}
    conflicts_ = _scoped_conflicts(digest, question, results)
    if not results and sample_scope(digest, question) == []:
        conflicts_.append(
            _conflict(
                "empty",
                "没有匹配记录",
                "指定范围中没有匹配步骤。",
                "请核对步骤标识与条件。",
                [],
            )
        )
    merged: dict[str, dict] = {}
    for conflict in sorted(conflicts_, key=lambda c: c["severity"] != "block"):
        kind = str(conflict["kind"])
        if kind not in merged:
            merged[kind] = dict(conflict)
            continue
        prior = merged[kind]
        prior["scope"] = list(dict.fromkeys([*prior["scope"], *conflict["scope"]]))
        if conflict.get("severity") == "block":
            prior["severity"] = "block"
    unique = list(merged.values())
    labels = list(dict.fromkeys(str(c.get("label") or c.get("kind")) for c in unique))
    if style and not results:
        return {
            "style_only": True,
            "conflicts": [],
            "next_steps": [],
            "status_labels": labels,
        }
    steps: list[dict] = []
    for conflict in unique:
        advice = _advice(
            str(conflict["kind"]), list(conflict.get("scope") or []), digest, results or []
        )
        if advice is not None:
            steps.append(advice)
    steps.sort(key=lambda item: int(item["priority"]))
    scope = sample_scope(digest, question)
    rows = [row for row in digest.get("steps", []) if scope is None or row["key"] in scope]
    facts = []
    if unique and not results and rows:
        counts = Counter((row.get("state"), row.get("scientific_status")) for row in rows)
        for (state, status), n in counts.items():
            if state or status:
                facts.append(f"{state or '状态未知'} / {status or '未核验'} × {n}")
    return {
        "style_only": False,
        "observations": facts,
        "conflicts": unique,
        "next_steps": steps,
        "status_labels": labels,
    }


def conflict_notice(conflicts: list[dict]) -> str:
    """A single deterministic lead that must precede an affected conclusion."""
    if not conflicts:
        return ""
    lines = ["**证据冲突** 本轮证据存在会影响当前结论的冲突："]
    for conflict in conflicts[:2]:
        scope = "、".join(conflict["scope"])
        reason = str(conflict.get("reason") or conflict.get("kind"))
        lines.append("- " + reason + (f"（{scope}）" if scope and scope not in reason else ""))
        if conflict.get("supports"):
            lines.append("  支持：" + "；".join(conflict["supports"])[:300])
        if conflict.get("against"):
            lines.append("  反驳：" + "；".join(conflict["against"])[:300])
        lines.append("  区分方法：" + str(conflict.get("distinguish") or "先补证。"))
    if len(conflicts) > 2:
        lines.append(f"- 另有 {len(conflicts) - 2} 项冲突，未在此处重复。")
    return "\n".join(lines)


def next_step_text(steps: list[dict]) -> str:
    """Render proposed work; do not read it as an already executed action."""
    if not steps:
        return ""
    lines = ["**下一步建议（尚未执行）**"]
    for index, step in enumerate(steps[:4], 1):
        lines.append(
            "{}. {} 需要核对{}。{} {}".format(
                index,
                step.get("hypothesis"),
                step.get("needed", "").rstrip("。"),
                step.get("expected"),
                step.get("support"),
            )
        )
    lines.append("以上只是建议，未写入队列，也未提交任何任务。")
    return "\n".join(lines)
