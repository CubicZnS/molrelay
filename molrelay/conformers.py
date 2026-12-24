"""M4 slice: relative conformer free energies and Boltzmann weights from a fetched batch."""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from .deck import ELEMENTS, Quantum

VERSION = "conformer-v1"
HARTREE_TO_KJ_MOL = 2625.4996394799
HARTREE_TO_KCAL_MOL = 627.5094740631
R_KJ_MOL_K = 0.00831446261815324
DEFAULT_RMSD_TOLERANCE_ANGSTROM = 0.05
DEFAULT_DUPLICATE_ENERGY_TOLERANCE_KCAL = 0.1

LIMITS = [
    "仅汇总 task=optfreq、scientific_status=normal 且同一计算水平/电荷/多重度/溶剂/温度的候选。",
    "相对自由能以合格候选中最低的 G 为零点；不证明它是全局最低点。",
    "G 取 Gaussian 打印的 Sum of electronic and thermal Free Energies，未做标准态、低频或熵修正。",
    "构象去重按同原子顺序的 proper-rotation RMSD 与能量差判定；不枚举对称等价原子置换。",
    "默认每组简并度 g=1；不得把随机采样个数当作简并度；需显式声明 g。",
    "不进行单点水平统一、电子能外推、构象熵或溶液标准态换算；这些问题另行复核。",
    "存在不合格或缺失候选时不生成完整布居结论（状态 incomplete）。",
]


def aligned_rmsd(first: list, second: list) -> float:
    """All-atom RMSD after optimal proper rotation and translation (same atom order)."""
    a = np.asarray(first, dtype=float)
    b = np.asarray(second, dtype=float)
    if a.shape != b.shape or a.ndim != 2 or a.shape[1] != 3:
        raise ValueError("RMSD needs two equally sized coordinate lists")
    a = a - a.mean(axis=0)
    b = b - b.mean(axis=0)
    left, _, right = np.linalg.svd(a.T @ b)
    if np.linalg.det(left @ right) < 0:
        left[:, -1] *= -1
    diff = a @ (left @ right) - b
    return float(np.sqrt(np.mean(np.sum(diff * diff, axis=1))))


def parse_degeneracy(items: list[str]) -> dict[str, int]:
    result: dict[str, int] = {}
    for item in items:
        if "=" not in item:
            raise ValueError("Use --degeneracy step_key=positive_integer")
        key, value = item.split("=", 1)
        key = key.strip()
        if not key or key in result:
            raise ValueError("Duplicate or empty degeneracy step key")
        try:
            count = int(value)
        except ValueError as exc:
            raise ValueError("Degeneracy must be an integer") from exc
        if count < 1 or count > 1000:
            raise ValueError("Degeneracy must be between 1 and 1000")
        result[key] = count
    return result


def _section_energy(analysis: dict) -> tuple[dict, list, list[str]]:
    problems: list[str] = []
    sections = analysis.get("sections")
    if not isinstance(sections, list) or not sections:
        return {}, [], ["缺少 analysis sections"]
    thermo = sections[-1]
    geom = thermo.get("geometry_atomic_number_angstrom")
    if not geom:
        problems.append("最后一段缺少几何")
    if thermo.get("gibbs_hartree") is None:
        problems.append("缺少 G (gibbs_hartree)")
    if thermo.get("imaginary_modes") != 0:
        problems.append("存在虚频或缺少虚频数")
    if thermo.get("temperature_K") is None or thermo.get("pressure_atm") is None:
        problems.append("缺少温度或压力")
    if analysis.get("issues"):
        problems.append("科学检查留有 issues")
    scf = thermo.get("scf_hartree") or []
    if not scf:
        problems.append("缺少 SCF 电子能")
    return thermo, geom or [], problems


def _check_geometry(q: Quantum, geom: list) -> list[str]:
    problems: list[str] = []
    if len(geom) != len(q.atoms):
        return ["最终几何原子数与请求不符"]
    numbers = [ELEMENTS.index(atom[0]) for atom in q.atoms]
    if [int(row[0]) for row in geom] != numbers:
        problems.append("最终几何原子序数顺序与请求不符")
    for index, row in enumerate(geom, 1):
        try:
            coordinates = [float(value) for value in row[1:4]]
        except (TypeError, ValueError):
            problems.append(f"第 {index} 个原子坐标无效")
            continue
        if len(row) != 4 or not all(math.isfinite(value) for value in coordinates):
            problems.append(f"第 {index} 个原子坐标无效")
    return problems


def _load_step(folder: Path, step: dict) -> tuple[dict, dict | None, dict | None]:
    """Return (public row, internal detail or None, error text or None)."""
    row: dict[str, Any] = {
        "key": step.get("key"),
        "job_id": step.get("job_id"),
        "state": step.get("state"),
        "scientific_status": step.get("scientific_status"),
        "eligible": False,
        "reason": None,
    }
    if step.get("state") != "succeeded":
        row["reason"] = "state=" + str(step.get("state"))
        return row, None, None
    if step.get("scientific_status") != "normal":
        row["reason"] = "scientific_status=" + str(step.get("scientific_status"))
        return row, None, None
    path = folder / str(step.get("key"))
    request_path = path / "request.json"
    summary_path = path / "summary.json"
    if not request_path.is_file() or not summary_path.is_file():
        row["reason"] = "缺少 request.json 或 summary.json"
        return row, None, None
    try:
        q = Quantum.model_validate_json(request_path.read_bytes())
        summary = json.loads(summary_path.read_text(encoding="utf8"))
    except (ValueError, OSError):
        row["reason"] = "无法读取请求或摘要"
        return row, None, None
    analysis_path = path / "analysis" / "analysis.json"
    analysis = None
    if analysis_path.is_file():
        try:
            analysis = json.loads(analysis_path.read_text(encoding="utf8"))
        except (ValueError, OSError):
            analysis = None
    if not isinstance(analysis, dict):
        analysis = summary.get("analysis") if isinstance(summary, dict) else None
    if not isinstance(analysis, dict):
        row["reason"] = "缺少 analysis"
        return row, None, None
    row["scientific_status"] = analysis.get("status", step.get("scientific_status"))
    if step.get("scientific_status") != "normal" or analysis.get("status") != "normal":
        row["reason"] = "科学检查不是 normal"
        return row, None, None
    if q.task != "optfreq":
        row["reason"] = "仅支持 task=optfreq，实际为 " + q.task
        return row, None, None
    if summary.get("job") is not None:
        try:
            if Quantum.model_validate(summary["job"]) != q:
                row["reason"] = "summary.job 与 request.json 不一致"
                return row, None, None
        except ValueError:
            row["reason"] = "summary.job 无法验证"
            return row, None, None
    thermo, geom, problems = _section_energy(analysis)
    problems.extend(_check_geometry(q, geom))
    if problems:
        row["reason"] = "；".join(problems)
        return row, None, None
    scf = thermo.get("scf_hartree") or []
    detail = {
        "key": step["key"],
        "job_id": step.get("job_id"),
        "method": q.method,
        "basis": q.basis,
        "final_basis": q.final_basis,
        "solvent": q.solvent,
        "charge": q.charge,
        "multiplicity": q.multiplicity,
        "elements": [atom[0] for atom in q.atoms],
        "atoms": len(q.atoms),
        "temperature_K": thermo.get("temperature_K"),
        "pressure_atm": thermo.get("pressure_atm"),
        "gibbs_hartree": float(thermo["gibbs_hartree"]),
        "zpe_hartree": thermo.get("zpe_hartree"),
        "enthalpy_hartree": thermo.get("enthalpy_hartree"),
        "electronic_energy_hartree": float(scf[-1]),
        "geometry": [[int(row[0]), *[float(value) for value in row[1:4]]] for row in geom],
    }
    row.update(
        {
            "method": detail["method"],
            "basis": detail["basis"],
            "solvent": detail["solvent"],
            "charge": detail["charge"],
            "multiplicity": detail["multiplicity"],
            "gibbs_hartree": detail["gibbs_hartree"],
            "zpe_hartree": detail["zpe_hartree"],
            "enthalpy_hartree": detail["enthalpy_hartree"],
            "electronic_energy_hartree": detail["electronic_energy_hartree"],
            "temperature_K": detail["temperature_K"],
            "pressure_atm": detail["pressure_atm"],
        }
    )
    row["eligible"] = True
    return row, detail, None


def _signature(detail: dict) -> tuple:
    return (
        detail["method"],
        detail["basis"],
        detail["final_basis"],
        detail["solvent"],
        detail["charge"],
        detail["multiplicity"],
        tuple(detail["elements"]),
        detail["temperature_K"],
        detail["pressure_atm"],
    )


def _public_candidate(row: dict) -> dict:
    return {
        key: row.get(key)
        for key in (
            "key",
            "job_id",
            "state",
            "scientific_status",
            "eligible",
            "reason",
            "method",
            "basis",
            "solvent",
            "charge",
            "multiplicity",
            "gibbs_hartree",
            "zpe_hartree",
            "enthalpy_hartree",
            "electronic_energy_hartree",
            "temperature_K",
            "pressure_atm",
        )
    }


def summarize(
    folder: Path,
    steps: list[str] | None = None,
    degeneracy: dict[str, int] | None = None,
    rmsd_tolerance_angstrom: float = DEFAULT_RMSD_TOLERANCE_ANGSTROM,
    duplicate_energy_tolerance_kcal: float = DEFAULT_DUPLICATE_ENERGY_TOLERANCE_KCAL,
) -> dict:
    """Read a batch fetch directory and emit a reproducible conformer table."""
    folder = Path(folder)
    view = json.loads((folder / "batch.json").read_text(encoding="utf8"))
    view_steps = view.get("steps")
    if not isinstance(view_steps, list):
        raise TypeError("batch.json 没有 steps；请先运行 batch fetch")
    by_key = {step.get("key"): step for step in view_steps}
    if steps is None:
        chosen = [
            step
            for step in view_steps
            if step.get("task") == "optfreq" and not step.get("after")
        ]
        scope = "root_optfreq"
    else:
        if not steps or len(set(steps)) != len(steps):
            raise ValueError("--steps 必须是不重复的步骤 key 列表")
        missing = [key for key in steps if key not in by_key]
        if missing:
            raise ValueError("未知步骤: " + ", ".join(missing))
        chosen = [by_key[key] for key in steps]
        scope = "explicit_steps"
    if not chosen:
        raise ValueError("没有可汇总的根 optfreq 步骤")
    candidates: list[dict] = []
    details: list[dict] = []
    for step in chosen:
        row, detail, _ = _load_step(folder, step)
        candidates.append(row)
        if detail is not None:
            details.append(detail)
    eligible_count = len(details)
    result: dict[str, Any] = {
        "version": VERSION,
        "batch": {
            "id": view.get("id"),
            "label": view.get("label", ""),
            "state": view.get("state"),
            "scope": scope,
        },
        "candidate_count": len(candidates),
        "eligible_count": eligible_count,
        "distinct_groups": 0,
        "status": "incomplete",
        "conditions": None,
        "energy": {
            "definition": "G = Sum of electronic and thermal Free Energies (Hartree) from the optfreq log",
            "hartree_to_kJ_mol": HARTREE_TO_KJ_MOL,
            "hartree_to_kcal_mol": HARTREE_TO_KCAL_MOL,
            "R_kJ_mol_K": R_KJ_MOL_K,
        },
        "inputs": {
            "rmsd_tolerance_angstrom": rmsd_tolerance_angstrom,
            "duplicate_energy_tolerance_kcal": duplicate_energy_tolerance_kcal,
        },
        "ranking": [],
        "missing": [],
        "issues": [],
        "limits": LIMITS,
        "candidates": [_public_candidate(row) for row in candidates],
    }
    result["missing"] = [
        {"key": row["key"], "reason": row.get("reason") or "未通过科学检查"}
        for row in candidates
        if not row["eligible"]
    ]
    if eligible_count == 0:
        result["status"] = "no_eligible"
        return result
    if eligible_count != len(candidates):
        result["status"] = "incomplete"
        return result
    signatures = {_signature(detail) for detail in details}
    if len(signatures) != 1:
        result["status"] = "not_comparable"
        result["issues"].append("候选计算水平、电荷、多重度、溶剂、组成或温压不一致")
        return result
    first = details[0]
    result["conditions"] = {
        "task": "optfreq",
        "method": first["method"],
        "basis": first["basis"],
        "final_basis": first["final_basis"],
        "solvent": first["solvent"],
        "charge": first["charge"],
        "multiplicity": first["multiplicity"],
        "elements": first["elements"],
        "temperature_K": first["temperature_K"],
        "pressure_atm": first["pressure_atm"],
    }
    result["energy"]["temperature_K"] = first["temperature_K"]
    result["energy"]["rt_kJ_mol"] = R_KJ_MOL_K * float(first["temperature_K"])
    # Deterministic single-link grouping: order by G, compare against each
    # group representative with a proper-rotation all-atom RMSD.
    ordered = sorted(details, key=lambda item: (item["gibbs_hartree"], item["key"]))
    groups: list[dict] = []
    for detail in ordered:
        placed = False
        for group in groups:
            rep = group["representative"]
            rmsd = aligned_rmsd(
                [row[1:4] for row in detail["geometry"]],
                [row[1:4] for row in rep["geometry"]],
            )
            energy_kcal = (
                abs(detail["gibbs_hartree"] - rep["gibbs_hartree"]) * HARTREE_TO_KCAL_MOL
            )
            if (
                rmsd <= rmsd_tolerance_angstrom
                and energy_kcal <= duplicate_energy_tolerance_kcal
            ):
                group["members"].append(detail)
                group["member_rmsd"][detail["key"]] = rmsd
                placed = True
                break
        if not placed:
            groups.append(
                {
                    "representative": detail,
                    "members": [detail],
                    "member_rmsd": {detail["key"]: 0.0},
                }
            )
    given = dict(degeneracy or {})
    if any(
        not isinstance(value, int) or isinstance(value, bool) or value < 1
        for value in given.values()
    ):
        raise ValueError("Degeneracy values must be positive integers")
    representatives = {group["representative"]["key"] for group in groups}
    unknown = set(given) - representatives
    if unknown:
        raise ValueError("Degeneracy step keys must name a distinct group representative")
    base = min(group["representative"]["gibbs_hartree"] for group in groups)
    rt = R_KJ_MOL_K * float(first["temperature_K"])
    ranking: list[dict] = []
    for group in groups:
        rep = group["representative"]
        delta_kj = (rep["gibbs_hartree"] - base) * HARTREE_TO_KJ_MOL
        g = int(given.get(rep["key"], 1))
        ranking.append(
            {
                "group_id": f"min-{len(ranking) + 1:02d}",
                "representative": rep["key"],
                "members": [member["key"] for member in group["members"]],
                "degeneracy": g,
                "gibbs_hartree": rep["gibbs_hartree"],
                "zpe_hartree": rep["zpe_hartree"],
                "enthalpy_hartree": rep["enthalpy_hartree"],
                "electronic_energy_hartree": rep["electronic_energy_hartree"],
                "delta_g_kj_mol": delta_kj,
                "delta_g_kcal_mol": delta_kj / 4.184,
                "member_rmsd_angstrom": group["member_rmsd"],
            }
        )
    thermal = sum(row["degeneracy"] * math.exp(-row["delta_g_kj_mol"] / rt) for row in ranking)
    for rank, row in enumerate(ranking, 1):
        row["rank"] = rank
        row["weight"] = row["degeneracy"] * math.exp(-row["delta_g_kj_mol"] / rt) / thermal
        row["weight_percent"] = row["weight"] * 100.0
        row["degeneracy_source"] = "explicit" if row["representative"] in given else "default_1"
    result["ranking"] = ranking
    result["distinct_groups"] = len(groups)
    result["status"] = "complete"
    return result


def write_report(result: dict, out: Path) -> list[Path]:
    """Write the JSON, machine-readable CSVs and a human report into a new directory."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    (out / "conformer-summary.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
    )
    with (out / "coverage.csv").open("w", newline="", encoding="utf8") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "key",
                "eligible",
                "reason",
                "state",
                "scientific_status",
                "gibbs_hartree",
                "method",
                "basis",
                "solvent",
                "charge",
                "multiplicity",
                "temperature_K",
                "pressure_atm",
            ]
        )
        for row in result["candidates"]:
            writer.writerow(
                [
                    row["key"],
                    "yes" if row["eligible"] else "no",
                    row.get("reason") or "",
                    row.get("state") or "",
                    row.get("scientific_status") or "",
                    row.get("gibbs_hartree", ""),
                    row.get("method") or "",
                    row.get("basis") or "",
                    row.get("solvent") or "",
                    row.get("charge", ""),
                    row.get("multiplicity", ""),
                    row.get("temperature_K", ""),
                    row.get("pressure_atm", ""),
                ]
            )
    ranking_path = out / "ranking.csv"
    if result["status"] == "complete":
        with ranking_path.open("w", newline="", encoding="utf8") as stream:
            writer = csv.writer(stream)
            writer.writerow(
                [
                    "rank",
                    "group_id",
                    "representative",
                    "members",
                    "degeneracy",
                    "gibbs_hartree",
                    "zpe_hartree",
                    "enthalpy_hartree",
                    "delta_g_kj_mol",
                    "delta_g_kcal_mol",
                    "weight",
                    "weight_percent",
                ]
            )
            for row in result["ranking"]:
                writer.writerow(
                    [
                        row["rank"],
                        row["group_id"],
                        row["representative"],
                        ";".join(row["members"]),
                        row["degeneracy"],
                        row["gibbs_hartree"],
                        row["zpe_hartree"],
                        row["enthalpy_hartree"],
                        row["delta_g_kj_mol"],
                        row["delta_g_kcal_mol"],
                        row["weight"],
                        row["weight_percent"],
                    ]
                )
    report = _markdown(result)
    (out / "report.md").write_text(report, encoding="utf8")
    paths = [out / "conformer-summary.json", out / "coverage.csv", out / "report.md"]
    if ranking_path.is_file():
        paths.append(ranking_path)
    return paths


def _markdown(result: dict) -> str:
    lines = [
        "# 构象相对自由能与布居 · conformer-v1",
        "",
        f"批次 `{result['batch']['id']}` · {result['batch'].get('label', '')}",
        (
            f"状态 `{result['status']}`；候选 {result['candidate_count']}，合格 {result['eligible_count']}，"
            f"去重后 {result['distinct_groups']} 个组。"
        ),
        "",
    ]
    conditions = result.get("conditions")
    if conditions:
        lines += [
            "## 条件",
            "",
            (
                f"- task optfreq；{conditions['method']}/{conditions['basis']}；"
                f"溶剂 {conditions['solvent'] or 'gas'}；电荷/多重度 {conditions['charge']}/{conditions['multiplicity']}"
            ),
            (
                f"- 温度 {conditions['temperature_K']} K；压力 {conditions['pressure_atm']} atm；"
                f"原子数 {len(conditions['elements'])}"
            ),
            "",
        ]
    if result["status"] == "complete":
        lines += [
            "## 排名",
            "",
            "| 排名 | 代表步骤 | 成员 | ΔG kJ/mol | ΔG kcal/mol | g | 权重 % |",
            "| ---: | --- | --- | ---: | ---: | ---: | ---: |",
        ]
        for row in result["ranking"]:
            lines.append(
                f"| {row['rank']} | {row['representative']} | "
                f"{', '.join(row['members'])} | {row['delta_g_kj_mol']:.3f} | "
                f"{row['delta_g_kcal_mol']:.3f} | {row['degeneracy']} | "
                f"{row['weight_percent']:.2f} |"
            )
        lines += [
            "",
            (
                f"G 零点 = {result['ranking'][0]['gibbs_hartree']:.10f} Eh；"
                f"RT = {result['energy']['rt_kJ_mol']:.6f} kJ/mol；"
                f"1 Eh = {HARTREE_TO_KJ_MOL} kJ/mol。"
            ),
            "",
        ]
    else:
        lines += [
            "## 未生成布居",
            "",
            "候选未全部合格或条件不一致，因此这里不给相对自由能排名或权重。",
            "",
        ]
    if result["missing"]:
        lines += ["## 缺失/不合格候选", ""]
        for item in result["missing"]:
            lines.append(f"- `{item['key']}`：{item['reason']}")
        lines.append("")
    if result["issues"]:
        lines += ["## 问题", ""]
        lines += [f"- {item}" for item in result["issues"]]
        lines.append("")
    lines += ["## 适用域与限制", ""]
    lines += [f"- {item}" for item in result["limits"]]
    lines += [
        "",
        "原始 G 来自各候选自己的 optfreq 日志最后一段（Sum of electronic and thermal Free Energies）。",
        "数据来自 analysis/analysis.json（若无则回退 summary.analysis）；没有重新拟合能量。",
        "",
    ]
    return "\n".join(lines)
