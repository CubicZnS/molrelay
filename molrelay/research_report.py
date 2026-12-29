"""Render typed results locally, including partial coverage and all exclusions."""

from __future__ import annotations

import re

from .research_ops import AnalysisResult

LABELS = {
    "mean": "均值",
    "summary": "描述统计",
    "rank": "排名",
    "compare": "比较",
    "convert": "单位换算",
    "regression": "一元线性回归",
    "pearson": "Pearson 相关",
    "spearman": "Spearman 秩相关",
    "difference": "配对差值",
    "leave_one_out": "逐点剔除",
}
METRICS = {
    "strongest_transition.nm": "最大振子强度对应波长",
    "strongest_transition.f": "最大振子强度",
    "strongest_transition.eV": "最大振子强度对应能量",
    "temperature_K": "温度",
    "pressure_atm": "压力",
    "electronic_energy_hartree": "电子能",
    "gibbs_hartree": "Gibbs 自由能",
    "dipole_debye": "偶极矩",
    "enthalpy_hartree": "焓",
    "zpe_hartree": "零点能",
    "delta_g_kj_mol": "相对自由能",
    "imaginary_modes": "虚频数",
}
NAMES = {
    "r": "Pearson r",
    "rho": "Spearman ρ",
    "slope": "斜率",
    "intercept": "截距",
    "mean": "均值",
    "min": "最小值",
    "max": "最大值",
    "sd": "样本标准差",
}
QUANTITATIVE = re.compile(
    r"排名|排行|排序|均值|平均值|相关系数|线性回归|相关性|统计汇总|逐点剔除|换算|\b(?:rank(?:ing)?|mean|pearson|spearman|regression|correlation)\b",
    re.IGNORECASE,
)


def display(v: float | None) -> str:
    return "未定义" if v is None else f"{v:.12g}"


def render(r: AnalysisResult, plot: str | None = None) -> str:
    q = r.request
    d = r.dataset

    def metric(f: str) -> str:
        unit = d.units.get(f)
        return METRICS.get(f, f) + (f" ({unit})" if unit else "")

    n = len(d.included_ids)
    total = str(len(d.expected_ids)) if d.expected_ids is not None else "总数未知"
    filters = []
    if q.task:
        filters.append(q.task)
    if q.scope:
        filters.append("指定子集")
    if q.design:
        for name, fields in [
            ("研究因素", q.design.factors),
            ("控制", q.design.controls),
            ("分层", q.design.strata),
        ]:
            if fields:
                filters.append(name + " " + "、".join(fields))
    if q.group_by:
        label = {
            "solvent": "溶剂",
            "task": "任务",
            "condition": "参考条件组合",
            "basis": "基组",
            "method": "方法",
            "temperature_K": "温度",
            "pressure_atm": "压力",
        }.get(q.group_by, q.group_by)
        filters.append("按" + label + "分组")
    if q.operation == "rank":
        filters.append(("降序" if q.descending else "升序") + "，同值并列")
    lines = [
        "## " + LABELS[q.operation] + " · " + metric(q.field),
        " · ".join(
            [
                *filters,
                f"纳入 {n}/{total}",
                f"缺失 {len(d.missing_ids)}",
                f"排除 {len(d.exclusions)}",
            ]
        ),
    ]
    if d.expected_ids is None:
        lines.append(
            f"已见 {len(d.included_ids) + len(d.missing_ids) + len(d.exclusions)} 条范围内记录，缺少可核验的完整清单。"
        )
    if d.missing_ids:
        lines.append("缺失：" + "、".join(d.missing_ids))
    if d.exclusions:
        lines.append("排除：" + "、".join(f"{k}（{v}）" for k, v in d.exclusions.items()))
    if d.unexpected:
        lines.append("清单外已隔离：" + "、".join(d.unexpected))
    for c in r.checks:
        lines.append((c.applies_to + " · " if q.group_by else "") + c.reason)
    by_key = {row.key: row for row in d.rows}
    for result in r.values:
        if q.group_by or (q.design and q.design.strata):
            lines.append(f"### {result['group']} · n = {result['n']}")
        stats = []
        for name, label in NAMES.items():
            if name in result:
                unit = d.units[q.field] if name not in ("r", "rho") else ""
                if name == "slope" and q.x_field:
                    unit = (unit or "1") + "/" + (d.units[q.x_field] or "1")
                stats.append(f"{label} = {display(result[name])} {unit}".strip())
        if stats:
            lines.append(" · ".join(stats))
        keys = result["keys"]
        ranks = result.get("ranks", {})
        if ranks:
            keys = sorted(keys, key=lambda k: ranks[k])
        header = ["步骤"] + ([metric(q.x_field)] if q.x_field else []) + [metric(q.field)]
        extra = {
            "ranks": "名次",
            "differences": "差值 Y−X (" + d.units[q.field] + ")",
            "omissions": "剔除该行后的 r",
        }
        header.extend(title for f, title in extra.items() if f in result)
        series_plot = plot
        table = [header]
        for k in keys:
            vals = by_key[k].values
            cells = (
                [k]
                + ([display(vals[q.x_field])] if q.x_field else [])
                + [display(vals[q.field])]
            )
            cells.extend(display(result[f][k]) for f in extra if f in result)
            table.append(cells)
        if (
            plot == "line"
            and q.x_field
            and len({by_key[k].values[q.x_field] for k in keys}) == len(keys)
        ):
            table = [header, *sorted(table[1:], key=lambda cells: float(cells[1]))]
            for row in table:
                row[0], row[1] = row[1], row[0]
        elif plot == "line":
            series_plot = None
        table.insert(1, ["---"] * len(header))
        body = "\n".join("| " + " | ".join(row) + " |" for row in table)
        if (
            series_plot
            and 2 <= len(keys) <= 60
            and not (d.missing_ids or d.exclusions or d.unexpected or d.expected_ids is None)
        ):
            body += f"\n[[plot:{series_plot}:{3 if q.x_field else 2}]]"
        lines.append(body)
    return "\n\n".join(lines)


def overview(digest: dict, results: list[dict]) -> str:
    """Report observed design and coverage separately from expected membership."""
    from collections import Counter

    scopes = [r["question"]["scope"] for r in results if r.get("question")]
    included = {key for scope in scopes for key in scope}
    rows = [r for r in digest.get("steps", []) if not scopes or r["key"] in included]
    lines = []
    goal = (digest.get("research") or {}).get("goal") or (digest.get("batch") or {}).get(
        "label"
    )
    if goal:
        lines.append("研究背景（记录）· " + " ".join(str(goal).split())[:300])
    counts = Counter(s.get("task") or "未分类" for s in rows)
    lines.append(
        f"当前分析范围已见 {len(rows)} 条记录，"
        + "、".join(f"{k} {v} 条" for k, v in counts.items())
        + "。"
    )
    for field, label in (("method", "方法"), ("basis", "基组")):
        levels = sorted({str(s[field]) for s in rows if s.get(field)})
        if levels:
            lines.append(label + "（已记录）· " + "、".join(levels))
    roles = set()
    for result in results:
        plan = result.get("question")
        if plan:
            for key in (
                plan["design"]["factors"]
                + plan["design"]["controls"]
                + plan["design"]["strata"]
            ):
                if key not in roles:
                    observed = {
                        str(s[key]) for s in rows if s["key"] in plan["scope"] and key in s
                    }
                    lines.append(f"{key} · 当前范围记录了 {len(observed)} 个水平")
                    roles.add(key)
    return "\n\n".join(lines)
