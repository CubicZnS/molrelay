"""Gaussian-specific evidence. No queue changes or guessed parent edges."""

from __future__ import annotations

import math

from .deck import ELEMENTS
from .research_data import condition


def lineage(step: dict, summaries: dict) -> str:
    if "geometry_from" not in step:
        return "unknown"
    parent = step["geometry_from"]
    if parent is None:
        return "independent"
    if parent not in (step.get("after") or []):
        return "unknown"
    try:
        upstream = summaries[parent]
        if upstream.get("analysis", {}).get("status") not in (None, "normal"):
            return "unknown"
        geometry = (
            upstream.get("final_geometry")
            or upstream["analysis"]["sections"][-1]["geometry_atomic_number_angstrom"]
        )
        atoms = summaries[step["key"]]["job"]["atoms"]
        if not atoms or not geometry:
            return "unknown"
        if len(geometry) != len(atoms):
            return "different"
        # The controller directly copies ordered Cartesian rows. Do not infer
        # equivalence via distances, which also match mirror images.
        for (number, *xyz), (symbol, *coords) in zip(geometry, atoms, strict=True):
            if (
                len(coords) != 3
                or len(xyz) != 3
                or not all(math.isfinite(x) for x in xyz + coords)
            ):
                return "unknown"
            if ELEMENTS.index(symbol) != number or xyz != coords:
                return "different"
        return "matched"
    except (IndexError, KeyError, TypeError, ValueError):
        return "unknown"


def prerequisites(steps: list[dict], fields: set[str]) -> list[tuple[str, str]]:
    problems = []
    if any(s.get("input_conflicts") for s in steps):
        problems.append(("identity", "任务清单与回传摘要条件冲突，请核对数据来源"))
    if any(s.get("geometry_check") == "different" for s in steps):
        problems.append(("geometry", "下游输入与声明的上游输出不一致，请核对原子顺序和坐标"))
    if any(s.get("geometry_from") and s.get("geometry_check") != "matched" for s in steps):
        problems.append(("dependency", "上游几何来源未核实，请对照两步摘要"))
    if any(
        s.get("termination") not in (None, "normal")
        or (
            s.get("analysis_status") not in (None, "normal")
            and not all(independent_log_field(s, f) for f in fields)
        )
        for s in steps
    ):
        problems.append(("termination", "终止或分析状态异常，请核对最后一段日志"))
    thermal = fields & {"gibbs_hartree", "enthalpy_hartree", "delta_g_kj_mol", "zpe_hartree"}
    if thermal or "electronic_energy_hartree" in fields:
        required = ["method", "basis", "charge", "multiplicity", "composition", "task"]
        if thermal:
            required += ["temperature_K", "pressure_atm"]
        if any("solvent" not in s or any(s.get(k) is None for k in required) for s in steps):
            problems.append(("reference", "参考条件不全，请补齐方法、组成、电子态和环境"))
        elif len({condition(s) for s in steps}) > 1:
            problems.append(("reference", "参考条件不同，请按相同条件分组"))
        if thermal and any(
            s.get("task") not in ("optfreq", "freq", "ts")
            or s.get("termination") != "normal"
            or s.get("imaginary_modes") != int(s.get("task") == "ts")
            for s in steps
        ):
            problems.append(("stationary", "频率或终止状态未满足目标驻点要求，请复核振动模式"))
    return problems


def independent_log_field(step: dict, field: str) -> bool:
    """Recognize the exact electronic-only downgrade recorded by electronic.apply_to_result."""
    from .research_data import CONDITION_FIELDS, UNITS

    issues = step.get("issues") or []
    electronic = (step.get("electronic") or {}).get("issues") or []
    return bool(
        step.get("scientific_status") == "review"
        and step.get("termination") == "normal"
        and step.get("analysis_status") in ("normal", "review")
        and (field in UNITS or field in CONDITION_FIELDS or field == "key")
        and field != "delta_g_kj_mol"
        and 0 < len(issues) < 20
        and len(electronic) < 20
        and not step.get("quality_issues")
        and not step.get("input_conflicts")
        and set(issues) == {"电子结构 · " + str(i) for i in electronic}
    )
