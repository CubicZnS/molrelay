"""Optional electron-density and frontier-orbital cube files (files only)."""

from __future__ import annotations

import json
import math
import os
import subprocess
import time
from pathlib import Path
from typing import Literal

from .cube import BOHR_TO_ANGSTROM, CubeError, read_cube
from .deck import ELEMENTS, Quantum

VERSION = "electronic-v1"
CAPABILITY: Literal["electronic-v1"] = "electronic-v1"
CUBE_MODES = ("none", "density", "frontier", "density+frontier")
CUBE_NAMES = (
    "density.cube",
    "homo.cube",
    "lumo.cube",
    "alpha_homo.cube",
    "alpha_lumo.cube",
    "beta_homo.cube",
    "beta_lumo.cube",
)
CUBE_TIMEOUT_S = 600


def requested(q: Quantum) -> bool:
    return q.cubes != "none"


def possible_names(q: Quantum) -> set[str]:
    """All fixed cube names a request may legitimately deliver."""
    names: set[str] = set()
    if q.cubes in ("density", "density+frontier"):
        names.add("density.cube")
    if q.cubes in ("frontier", "density+frontier"):
        names.update(name for name in CUBE_NAMES if name != "density.cube")
    return names


def _orbital_blocks(section: dict | None) -> dict:
    orbitals = (section or {}).get("orbitals") or {}
    return {
        spin: orbital
        for spin, orbital in orbitals.items()
        if orbital.get("occupied") or orbital.get("virtual")
    }


def cube_plan(q: Quantum, section: dict | None) -> list[dict]:
    """Fixed cubegen arguments, one per requested file, for observed spin blocks."""
    if q.cubes == "none":
        return []
    specs: list[dict] = []
    if q.cubes in ("density", "density+frontier"):
        specs.append(
            {
                "name": "density.cube",
                "kind": "FDensity=SCF",
                "role": "density",
                "value_unit": "e/bohr^3",
            }
        )
    if q.cubes not in ("frontier", "density+frontier"):
        return specs
    blocks = _orbital_blocks(section)
    if not blocks:
        # Older parsers stored only the frontier dict; keep that source usable.
        blocks = {
            spin: {"occupied": [1], "virtual": [1]}
            for spin in ("alpha", "beta")
            if (section or {}).get(spin + "_frontier")
        }
    spins = [spin for spin in ("alpha", "beta") if spin in blocks]
    for spin in spins:
        orbitals = blocks[spin]
        occupied = orbitals.get("occupied") or []
        virtual = orbitals.get("virtual") or []
        frontier = (section or {}).get(spin + "_frontier") or {}
        if len(spins) == 1:
            kind_prefix = "MO"
            name_prefix = ""
        else:
            kind_prefix = "AMO" if spin == "alpha" else "BMO"
            name_prefix = spin + "_"
        if occupied:
            specs.append(
                {
                    "name": f"{name_prefix}homo.cube",
                    "kind": f"{kind_prefix}=HOMO",
                    "role": "homo",
                    "spin": spin,
                    "orbital_number": len(occupied),
                    "energy_hartree": frontier.get("homo_hartree", occupied[-1]),
                    "value_unit": "bohr^-3/2",
                }
            )
        if virtual:
            specs.append(
                {
                    "name": f"{name_prefix}lumo.cube",
                    "kind": f"{kind_prefix}=LUMO",
                    "role": "lumo",
                    "spin": spin,
                    "orbital_number": len(occupied) + 1,
                    "energy_hartree": frontier.get("lumo_hartree", virtual[0]),
                    "value_unit": "bohr^-3/2",
                }
            )
    return specs


def validate_cube(
    q: Quantum, spec: dict, cube: dict, geometry: list | None = None
) -> list[str]:
    """Check composition, atom order, grid integral or orbital normalization."""
    problems: list[str] = []
    numbers = [ELEMENTS.index(atom[0]) for atom in q.atoms]
    # Optimisations and frequency jobs end at a geometry different from the
    # request.  Cubes come from job.fchk, so compare their atoms with the last
    # geometry printed in the log when the caller supplies it.
    if geometry:
        expected_numbers = [int(row[0]) for row in geometry]
        expected_atoms = [(row[1], row[2], row[3]) for row in geometry]
        if expected_numbers != numbers:
            problems.append("日志几何的原子序数顺序与请求不符")
    else:
        expected_numbers = numbers
        expected_atoms = [tuple(atom[1:]) for atom in q.atoms]
    if cube["natoms"] != len(expected_atoms):
        problems.append(f"原子数 {cube['natoms']} 与请求 {len(expected_atoms)} 不符")
    got = [atom["z"] for atom in cube["atoms_bohr"]]
    if got != expected_numbers:
        problems.append("原子序数顺序与请求不符")
    else:
        for index, (atom, row) in enumerate(
            zip(expected_atoms, cube["atoms_bohr"], strict=True), 1
        ):
            for axis, cube_value in enumerate(row["xyz"]):
                if abs(cube_value * BOHR_TO_ANGSTROM - atom[axis]) > 2e-3:
                    problems.append(f"第 {index} 个原子的坐标与日志几何不符")
                    break
            else:
                continue
            break
    if spec["role"] == "density":
        electrons = sum(numbers) - q.charge
        allowed = max(0.01, 0.01 * electrons)
        if abs(cube["integral"] - electrons) > allowed:
            problems.append(
                f"密度积分 {cube['integral']:.5f} e 与电子数 {electrons} 相差超过 1%"
            )
        if cube["natoms_signed"] <= 0:
            problems.append("密度 cube 的原子数应为正")
    else:
        if cube["natoms_signed"] >= 0:
            problems.append("轨道 cube 缺少负原子数的 MO 头")
        if cube["mo_numbers"] is None or len(cube["mo_numbers"]) != 1:
            problems.append("轨道 cube 必须恰好包含一个轨道")
        elif spec.get("orbital_number") not in (None, cube["mo_numbers"][0]):
            problems.append(
                f"MO 编号 {cube['mo_numbers'][0]} 与日志轨道 {spec['orbital_number']} 不符"
            )
        norm = cube["integral_squared"]
        if not math.isfinite(norm) or abs(norm - 1) > 0.02:
            problems.append(f"轨道归一化 ∫|φ|² dV = {norm:.5f} 偏离 1 超过 2%")
    return problems


def _file_facts(cube: dict, spec: dict, electrons: int) -> dict:
    facts = {
        "role": spec["role"],
        "kind": spec["kind"],
        "value_unit": spec["value_unit"],
        "grid": cube["grid"],
        "points": cube["value_count"],
        "voxel_volume_bohr3": cube["voxel_volume_bohr3"],
        "min": cube["value_min"],
        "max": cube["value_max"],
        "ok": False,
    }
    if spec["role"] == "density":
        facts["integral_electrons"] = cube["integral"]
        facts["expected_electrons"] = electrons
    else:
        facts["integral_squared"] = cube["integral_squared"]
        facts["orbital_number"] = spec.get("orbital_number")
        facts["energy_hartree"] = spec.get("energy_hartree")
        facts["spin"] = spec.get("spin")
        facts["mo_numbers"] = cube["mo_numbers"]
    return facts


def generate(folder: Path, q: Quantum, exe: Path, section: dict | None) -> dict:
    """Run fixed cubegen commands after Gaussian and validate their files."""
    from .winenv import gaussian_env

    record: dict = {
        "version": VERSION,
        "requested": q.cubes,
        "charge": q.charge,
        "multiplicity": q.multiplicity,
        "electron_count": sum(ELEMENTS.index(atom[0]) for atom in q.atoms) - q.charge,
        "spin_channels": sorted(_orbital_blocks(section)),
        "files": {},
        "commands": [],
        "issues": [],
    }
    specs = cube_plan(q, section)
    if not specs:
        record["issues"].append("日志未给出所需的轨道或自旋通道，未生成 cube")
    fchk = folder / "job.fchk"
    if not fchk.is_file():
        record["issues"].append("缺少 job.fchk，无法生成 cube")
    if not specs:
        (folder / "electronic.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )
        return record
    cubegen = exe.with_name("cubegen" + exe.suffix)
    if not cubegen.is_file():
        record["issues"].append("未找到 cubegen 可执行文件")
    if record["issues"]:
        (folder / "electronic.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )
        return record
    (folder / "scratch").mkdir(exist_ok=True)
    env = {**os.environ, **gaussian_env(exe), "GAUSS_SCRDIR": str(folder / "scratch")}
    for spec in specs:
        name = spec["name"]
        path = folder / name
        if path.exists():
            record["issues"].append(f"{name}: 输出文件已存在，未覆盖")
            continue
        command = [str(cubegen), "0", spec["kind"], "job.fchk", name, "0", "h"]
        started = time.monotonic()
        try:
            completed = subprocess.run(
                command,
                cwd=folder,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                env=env,
                timeout=CUBE_TIMEOUT_S,
                check=False,
            )
            returncode = completed.returncode
            stderr = completed.stderr.decode("latin1", "replace")[-400:]
        except subprocess.TimeoutExpired:
            record["commands"].append(
                {
                    "name": name,
                    "kind": spec["kind"],
                    "timeout_s": CUBE_TIMEOUT_S,
                    "elapsed_s": round(time.monotonic() - started, 2),
                }
            )
            record["issues"].append(f"{name}: cubegen 超时（{CUBE_TIMEOUT_S} 秒）")
            path.unlink(missing_ok=True)
            continue
        except OSError as exc:
            record["issues"].append(f"{name}: 无法运行 cubegen（{type(exc).__name__}）")
            continue
        record["commands"].append(
            {
                "name": name,
                "kind": spec["kind"],
                "returncode": returncode,
                "elapsed_s": round(time.monotonic() - started, 2),
                "stderr_tail": stderr,
            }
        )
        if returncode != 0:
            record["issues"].append(f"{name}: cubegen 返回 {returncode}")
            path.unlink(missing_ok=True)
            continue
        if not path.is_file() or not 0 < path.stat().st_size <= 128_000_000:
            record["issues"].append(f"{name}: cube 文件大小无效")
            path.unlink(missing_ok=True)
            continue
        try:
            cube = read_cube(path)
        except (CubeError, OSError) as exc:
            record["issues"].append(f"{name}: {exc}")
            continue
        geometry = (section or {}).get("geometry_atomic_number_angstrom")
        problems = validate_cube(q, spec, cube, geometry)
        facts = _file_facts(cube, spec, record["electron_count"])
        facts["bytes"] = path.stat().st_size
        facts["ok"] = not problems
        record["files"][name] = facts
        record["issues"].extend(f"{name}: {problem}" for problem in problems)
    (folder / "electronic.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    return record


def missing_record(q: Quantum, issue: str = "缺少 electronic.json") -> dict:
    return {
        "version": VERSION,
        "requested": q.cubes,
        "charge": q.charge,
        "multiplicity": q.multiplicity,
        "electron_count": sum(ELEMENTS.index(atom[0]) for atom in q.atoms) - q.charge,
        "spin_channels": [],
        "files": {},
        "commands": [],
        "issues": [issue],
    }


def apply_to_result(result: dict, record: dict | None) -> dict:
    if record is None:
        return result
    result["electronic"] = record
    issues = result.setdefault("issues", [])
    for item in record.get("issues", []):
        line = "电子结构 · " + str(item)
        if line not in issues:
            issues.append(line)
    if record.get("issues") and result.get("status") == "normal":
        result["status"] = "review"
    return result


def report(record: dict) -> str:
    lines = ["## 电子结构文件", ""]
    lines.append(
        f"- 请求 `{record.get('requested')}`；电荷 {record.get('charge')}；多重度 {record.get('multiplicity')}"
    )
    for name, row in (record.get("files") or {}).items():
        state = "校验通过" if row.get("ok") else "需复核"
        grid = "×".join(str(value) for value in row.get("grid", []))
        if row.get("role") == "density":
            detail = f"积分 {row.get('integral_electrons', float('nan')):.5f} e，单位 {row.get('value_unit')}"
        else:
            detail = (
                f"轨道 {row.get('orbital_number')}；∫|φ|² dV = {row.get('integral_squared', float('nan')):.5f}；"
                f"单位 {row.get('value_unit')}"
            )
        lines.append(f"- {name} · {row.get('kind')} · 网格 {grid} · {detail} · {state}")
    lines.append("- 原始 cube 文件按固定文件名回传；未渲染等值面。")
    for issue in record.get("issues", []):
        lines.append(f"- 问题 · {issue}")
    return "\n".join(lines)


def attach_download(review: dict, q: Quantum, record: dict | None, analysis_dir: Path) -> None:
    """Restore cube metadata after the log-only download re-analysis."""
    if record is None:
        if q.cubes == "none":
            return
        record = missing_record(q, "摘要缺少 electronic 记录")
    apply_to_result(review, record)
    (analysis_dir.parent / "electronic.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    (analysis_dir / "analysis.json").write_text(
        json.dumps(review, indent=2, allow_nan=False), encoding="utf8"
    )
    report_path = analysis_dir / "report.md"
    text = report_path.read_text(encoding="utf8") if report_path.is_file() else ""
    report_path.write_text(text.rstrip() + "\n\n" + report(record) + "\n", encoding="utf8")
