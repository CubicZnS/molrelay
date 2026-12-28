"""Bounded local evidence selection for Gaussian result conversations."""

import math
import re
from collections import Counter
from typing import Any

from pydantic import Field

from .contracts import Strict


class ResearchContext(Strict):
    goal: str = Field(default="", max_length=600)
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


def condition(step: dict) -> tuple:
    return tuple(
        step.get(k)
        for k in (
            "task",
            "method",
            "basis",
            "final_basis",
            "solvent",
            "charge",
            "multiplicity",
            "composition",
            "temperature_K",
            "pressure_atm",
        )
    )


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


def select_evidence(digest: dict, question: str, research: dict | None = None) -> dict:
    """Select read-only views from this target only. No paths or executable model input."""
    steps = digest.get("steps", [])
    context = ResearchContext.model_validate(research or {}).model_dump()
    text = question.lower()
    wanted = set(re.findall(r"(?<![\w-])(?:v\d+-)?c\d+(?![\w-])", text, re.ASCII))
    solvents = _solvents(text, steps)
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
    if not views or "thermochemistry" in views:
        for key in ("conformer_v1", "eligible_subset", "symmetry_diagnostics"):
            if digest.get(key):
                out[key] = digest[key]
    rows = []
    for s in steps:
        step_key = str(s.get("key")).lower()
        if wanted and step_key not in wanted and step_key.split("-")[-1] not in wanted:
            continue
        if solvents and s.get("solvent") not in solvents and step_key not in wanted:
            continue
        if step_key not in wanted and views == ["transitions"] and s.get("task") != "td":
            continue
        if step_key not in wanted and views == ["thermochemistry"] and s.get("task") == "td":
            continue
        if (
            step_key not in wanted
            and views == ["quality"]
            and s.get("scientific_status") == "normal"
        ):
            continue
        row = {
            k: v
            for k, v in s.items()
            if k not in ("job_id", "electronic", "excitations") and v is not None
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
    if not wanted and not state_ids and (not views or "transitions" in views):
        out["strongest_by_condition"] = strongest_groups(rows)
    return out
