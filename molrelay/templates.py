"""Local interpretation of the existing gaussian-v1 task vocabulary."""

from typing import get_args

from .contracts import digest
from .deck import TASKS, Basis, Quantum, deck
from .planner import PlanError

VERSION = "template-v1"
PARSER = "sections-v4"
# Conservative supported subset, not a claim about every installed basis set.
COVERAGE = {name: "H B C N O F Si P S Cl" for name in get_args(Basis)}
COVERAGE.update(Def2SVP=COVERAGE["Def2SVP"] + " Br", Def2TZVP=COVERAGE["Def2TZVP"] + " Br")
# Exact, independently reproduced 16W water inputs. Re-qualify any deck change.
WATER_INPUTS = {
    "freq": "59bee543278251eaa320027ff5dcefaaebf1a1d38c5d4cc5aa7188d1ae0bd6de",
    "opt": "bab86c71bc49dd9bff628ba4e32061b33197a2b0b0882c52c66ee1bebc8837f3",
    "optfreq": "228fca86e5cf7737738ae7833bd104874c2328673362e1329ac7f26d9ddbb8b8",
    "refine": "6394264746c59446dd0d38b669a616a5ee8abb51f4df4518f413c5fb3a6f0069",
    "sp": "7fcc66ca81a2c295403fccbbc0d1e039ab49aebb874ed8903863393ed785755b",
}
# Exact water SP request with cubes validated on Windows 16W A.03 on 2026-12-24.
WATER_CUBE_INPUTS = {
    (
        "sp",
        "density+frontier",
    ): "a2aa75438dc0961d7b71778730326eb10463767475691c7789dffd5a92b89512",
}
RECIPES = {
    "optfreq": ("优化 + 频率", "检查局部极小值，不判断全局最低。", "minimum", ["Opt", "Freq"]),
    "opt": ("结构优化", "收敛不证明极小值。", "optimized", ["Opt"]),
    "freq": ("频率", "需核对驻点来源，孤立频率不能证明优化收敛。", "vibration", ["Freq"]),
    "sp": ("单点能", "固定输入构象，仅比较同水平的电子能。", "energy", ["SP"]),
    "refine": (
        "优化 + 频率 + 单点",
        "低水平热化学和末段单点分开报告。",
        "minimum",
        ["Opt", "Freq", "SP"],
    ),
    "td": ("TD 激发态", "仅单重态，前十个垂直激发态。", "excitation", ["TD"]),
    "ts": ("过渡态 + 频率", "仅经核对的 XYZ，需核对虚频方向和 IRC。", "ts", ["TS", "Freq"]),
    "irc-forward": ("IRC 正向", "仅经核对的鞍点 XYZ，需复核端点。", "path", ["IRC forward"]),
    "irc-reverse": ("IRC 反向", "仅经核对的鞍点 XYZ，需复核端点。", "path", ["IRC reverse"]),
}


def recipe(task: str) -> dict:
    name, scope, target, steps = RECIPES[task]
    return {
        "id": task,
        "version": VERSION,
        "name": name,
        "scope": scope,
        "target": target,
        "steps": steps,
        "route": TASKS[task],
        "engine": "gaussian-v1",
        "parser": PARSER,
        "level": "可预览",
        "reference": "docs/M2-Validation.md",
        "reference_deck_sha256": WATER_INPUTS.get(task),
        "windows": "水 · B3LYP/6-31G(d) · 16W A.03" if task in WATER_INPUTS else None,
    }


def catalog() -> dict:
    return {
        "version": VERSION,
        "templates": [recipe(t) for t in RECIPES],
        "inputs": "One molecule, one geometry (Å), explicit charge and spin. No external files.",
        "execution": "One gaussian-v1 job. Ordered steps use the previous geometry. Stop on failure or cancellation. No retry.",
        "coverage": COVERAGE,
        "methods": get_args(Quantum.model_fields["method"].annotation),
        "solvents": ["gas", "Water", "Acetonitrile", "Toluene", "Ethanol", "Dichloromethane"],
        "settings": "SMD for solvent, UltraFine for DFT, no extra dispersion, default convergence. Printed T/P only. No standard-state correction.",
        "resources": {"atoms": [1, 250], "cores": [1, 16], "memory_gb": [1, 24]},
        "outputs": {
            "all": "SCF (Eh), ordered geometry (Å), electronic state, normal termination",
            "Opt": "Optimization completed",
            "Freq": "Modes (cm^-1), IR (km/mol), ZPE/H/G (Eh)",
            "TD": "10 states (eV, nm, f)",
            "IRC": "Manual endpoint review",
            "electronic_files": (
                "Optional cubegen files from job.fchk: total SCF density and HOMO/LUMO "
                "(alpha/beta when both spin blocks print). Raw cubes in atomic units; no rendering. "
                "Needs a worker declaring electronic-v1."
            ),
        },
        "review": "Missing required quantities require review. No combined energy. See docs/M2-Validation.md for reference data and tolerances.",
    }


def preflight(q: Quantum, source: str) -> dict:
    for basis in (q.basis, q.final_basis):
        if basis:
            unsupported = sorted({a[0] for a in q.atoms} - set(COVERAGE[basis].split()))
            if unsupported:
                raise PlanError(f"{basis} 尚未开放元素 {' '.join(unsupported)}，请核对基组。")
    if q.task in ("ts", "irc-forward", "irc-reverse") and source != "xyz":
        raise PlanError("过渡态和 IRC 请使用经核对的 XYZ。")
    if len(q.atoms) == 1 and q.task != "sp":
        raise PlanError("单原子仅开放单点能。")
    if q.task == "td" and q.basis == "STO-3G" and len(q.atoms) <= 2:
        raise PlanError("未验证该体系能提供十个激发态。")
    return qualified_recipe(q)


def qualified_recipe(q: Quantum) -> dict:
    desc = recipe(q.task)
    if digest(deck(q)) == desc["reference_deck_sha256"]:
        desc["level"] = "实机核对通过 · 仅水参考输入"
    elif q.cubes != "none":
        expected = WATER_CUBE_INPUTS.get((q.task, q.cubes))
        if expected and digest(deck(q)) == expected:
            desc["level"] = "实机核对通过 · 仅水 SP cube 参考输入"
    return desc
