"""Extract explicitly printed Gaussian values per termination-delimited section."""

import json
import math
import re
from pathlib import Path

from .deck import Quantum
from .qreport import export_step

NUM = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[DdEe][-+]?\d+)?"
END = re.compile(
    r"(?im)^[ \t]*(Normal termination of Gaussian|Error termination via|Error termination\.)([^\n]*)$"
)
ERRORS = [
    (
        "disk",
        r"no space left|disk full|not enough space|erroneous write",
        "Check scratch capacity and permissions before resubmission.",
    ),
    (
        "memory",
        r"not enough memory|out of memory|galloc:|malloc failed|insufficient memory",
        "Check available RAM and the local memory cap.",
    ),
    (
        "scf",
        r"convergence failure|scf has not converged|convergence criterion not met",
        "Inspect charge, spin, geometry and the SCF history. Consider SCF=XQC after review.",
    ),
    (
        "optimization",
        r"optimization stopped|number of steps exceeded|maximum number of optimization cycles",
        "Inspect forces and the last geometry before restarting an optimization.",
    ),
    (
        "input",
        r"qperr|syntax error|unrecognized atomic symbol|unrecognized keyword",
        "Check the route, charge, spin and coordinate sections.",
    ),
    (
        "checkpoint",
        r"fileio operation on non-existent file|checkpoint file.*not found",
        "Check the local checkpoint and its compatibility.",
    ),
]


def num(v: str) -> float:
    x = float(v.upper().replace("D", "E"))
    if not math.isfinite(x):
        raise ValueError("Invalid numeric field")
    return x


def values(line: str) -> list[float]:
    return [num(s) for s in re.findall(NUM, line)]


def geometry(lines: list[str]) -> list:
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip() not in (
            "Standard orientation:",
            "Input orientation:",
            "Z-Matrix orientation:",
        ):
            continue
        rows: list[list] = []
        for j in range(i + 5, len(lines)):
            fields = lines[j].split()
            if fields and fields[0].startswith("---") and rows:
                return rows
            if len(fields) != 6 or not fields[0].isdigit():
                break
            rows.append([int(fields[1]), *map(num, fields[3:])])
    return []


def charges(lines: list[str], npa: bool) -> list:
    marker = (
        "Summary of Natural Population Analysis:"
        if npa
        else (
            "Mulliken charges",
            "Mulliken atomic charges",
            "Mulliken charges and spin densities",
        )
    )
    for i in range(len(lines) - 1, -1, -1):
        if (
            not lines[i].strip().startswith(marker)
            or "summed" in lines[i]
            or "condensed" in lines[i]
        ):
            continue
        rows = []
        for line in lines[i + 1 : i + 5000]:
            f = line.split()
            if (
                len(f) >= 3
                and f[int(npa)].isdigit()
                and f[int(not npa)].isalpha()
                and re.fullmatch(NUM, f[2])
            ):
                rows.append(num(f[2]))
            elif rows:
                return rows
            elif "Sum of" in line:
                break
        break
    return []


def section(text: str, state: str) -> dict:
    lines = text.splitlines()
    # Fragment-only follow-up calculations can print their own charges.
    whole = text.split("Fragment guess: doing MCBS calculation for fragment", 1)[0].splitlines()
    scf = re.findall(r"SCF Done:\s+E\(([^)]+)\)\s*=\s*(" + NUM + r")", text)
    data: dict = {
        "termination": state,
        "fingerprints": sorted(
            set(re.findall(r"(?m)^[ \t]*(MolRelay-[a-f0-9]{20})[ \t\r]*$", text))
        ),
        "scf_hartree": [num(e) for _, e in scf],
        "scf_method": scf[-1][0] if scf else None,
        "optimization_completed": "Optimization completed" in text,
        "geometry_atomic_number_angstrom": geometry(lines),
        "mulliken_e": charges(whole, False),
        "npa_e": charges(whole, True),
    }
    for key, pattern in {
        "zpe": "Zero-point correction",
        "enthalpy": "Sum of electronic and thermal Enthalpies",
        "gibbs": "Sum of electronic and thermal Free Energies",
        "thermal_energy": "Sum of electronic and thermal Energies",
        "mp2": "EUMP2",
        "ccsd_t": r"CCSD\(T\)",
    }.items():
        x = re.findall(pattern + r"\s*=\s*(" + NUM + r")", text)
        if x:
            data[key + "_hartree"] = num(x[-1])
    for key, pattern in {
        "frequencies_cm_inverse": r"Frequencies\s+--\s+",
        "ir_km_mol": r"IR Inten\s+--\s+",
    }.items():
        data[key] = [
            v
            for s in re.findall(r"(?m)^[ \t]*" + pattern + r"([^\n]*)", text)
            for v in values(s)
        ]
    freq = data["frequencies_cm_inverse"]
    data["imaginary_modes"] = sum(v < 0 for v in freq) if freq else None
    for key, pattern in {
        "formula": r"Stoichiometry\s+(\S+)",
        "basis": r"Standard basis:\s+(\S+)",
        "route": r"(?m)^[ \t]*(#[^\n]*)",
    }.items():
        match = re.search(pattern, text)
        if match:
            data[key] = match[1].strip()
    if "route" in data:
        # Gaussian wraps routes mid-token. Only join a bounded, dashed block.
        index = next(i for i, line in enumerate(lines) if line.strip().startswith("#"))
        for end in range(index + 1, min(index + 12, len(lines))):
            if lines[end].strip().startswith("----"):
                data["route"] = "".join(line.strip() for line in lines[index:end])
                break
            if not lines[end].strip():
                break
    spin = re.findall(r"Charge\s*=\s*(-?\d+)\s+Multiplicity\s*=\s*(\d+)", text)
    if spin:
        data["charge"], data["multiplicity"] = map(int, spin[0])
    if "charge" in data and data["geometry_atomic_number_angstrom"]:
        data["electron_count"] = (
            sum(row[0] for row in data["geometry_atomic_number_angstrom"]) - data["charge"]
        )
    for key, pattern in {
        "temperature_K": r"Temperature\s+",
        "pressure_atm": r"Pressure\s+",
        "dipole_debye": r"(?m)^\s*X=\s*.*?Tot=\s*",
    }.items():
        x = re.findall(pattern + "(" + NUM + ")", text)
        if x:
            data[key] = num(x[-1])
    for kind in ("Job cpu", "Elapsed"):
        times = re.findall(
            kind + r" time:\s*(\d+) days\s+(\d+) hours\s+(\d+) minutes\s+([\d.]+) seconds", text
        )
        if times:
            data[kind.split()[-1].lower() + "_seconds"] = sum(
                int(d) * 86400 + int(h) * 3600 + int(m) * 60 + num(s) for d, h, m, s in times
            )
    data["excitations"] = [
        {"state": int(i), "eV": num(e), "nm": num(w), "f": num(f)}
        for i, e, w, f in re.findall(
            r"Excited State\s+(\d+):[^\n]*?\s+([\d.-]+) eV\s+([\d.-]+) nm\s+f=([\d.-]+)", text
        )
    ]
    data["scf_cycles"] = [
        int(v) for v in re.findall(r"SCF Done:[^\n]+after\s+(\d+) cycles", text)
    ]
    data["convergence"] = [
        {"metric": a + " " + b, "value": num(v), "threshold": num(t), "passed": flag == "YES"}
        for a, b, v, t, flag in re.findall(
            r"(Maximum|RMS)\s+(Force|Displacement)\s+([\d.]+)\s+([\d.]+)\s+(YES|NO)", text
        )
    ]
    pol = re.findall(r"Isotropic polarizability for W=\s+0\.0+\s+([\d.]+) Bohr", text)
    if pol:
        data["polarizability_bohr3"] = num(pol[-1])
    orbitals: dict = {}
    for line in lines:
        if "eigenvalues --" not in line:
            continue
        m = re.match(r"\s*(Alpha|Beta)\s+(occ\.|virt\.) eigenvalues --(.*)", line)
        if not m:
            continue
        spin_name, kind, tail = m.groups()
        if kind == "occ." and "virtual" in orbitals.get(spin_name, {}):
            orbitals[spin_name] = {}
        orbitals.setdefault(spin_name, {}).setdefault(
            "occupied" if kind == "occ." else "virtual", []
        ).extend(values(tail))
    for name, o in orbitals.items():
        if o.get("occupied") and o.get("virtual"):
            h, l = o["occupied"][-1], o["virtual"][0]
            data[name.lower() + "_frontier"] = {
                "homo_hartree": h,
                "lumo_hartree": l,
                "gap_eV": (l - h) * 27.211386245988,
                "homo_orbital": len(o["occupied"]),
                "lumo_orbital": len(o["occupied"]) + 1,
                "occupied_count": len(o["occupied"]),
                "virtual_count": len(o["virtual"]),
            }
    if orbitals:
        data["orbitals"] = {name.lower(): orbital for name, orbital in orbitals.items()}
    if re.search(r"(?i)oniom[:(]", text):
        data.update(
            diagnosis="multilayer",
            advice="Check ONIOM layer assignments. Raw SCF values are not the extrapolated energy.",
        )
    for code, pattern, advice in ERRORS:
        if re.search(pattern, text, re.IGNORECASE):
            data.update(diagnosis=code, advice=advice)
            break
    return data


def mode_count(coords: list) -> int:
    """3N-5 for a linear geometry, 3N-6 for a nonlinear geometry."""
    n = len(coords)
    if n < 2:
        return 0
    origin = coords[0][1:]
    vectors = [[x - y for x, y in zip(a[1:], origin, strict=True)] for a in coords[1:]]
    v = max(vectors, key=lambda vec: math.hypot(*vec))
    norm = math.hypot(*v)
    if norm < 1e-8:
        return 0
    for u in vectors:
        cross = [v[i] * u[(i + 1) % 3] - u[i] * v[(i + 1) % 3] for i in range(3)]
        if math.hypot(*cross) > 1e-5 * norm:
            return 3 * n - 6
    return 3 * n - 5


def parse(text: str, target: str = "inspect") -> dict:
    if target not in ("inspect", "minimum", "ts"):
        raise ValueError("Unknown target")
    parts = []
    start = 0
    for m in END.finditer(text):
        parts.append(
            section(
                text[start : m.end()],
                "normal" if m[1].lower().startswith("normal") else "error",
            )
        )
        start = m.end()
    tail = text[start:].strip()
    if parts and parts[-1]["termination"] == "error":
        tail = ""
    if tail and all(
        line.strip().startswith(("Read checkpoint file", "Write formatted file", "FChkPn:"))
        for line in tail.splitlines()
    ):
        tail = ""
    if tail or not parts:
        parts.append(section(text[start:], "incomplete"))
    last = parts[-1]
    status = "normal"
    if any(p["termination"] == "error" for p in parts):
        status = "error"
    elif last["termination"] != "normal":
        status = "incomplete"
    elif any(p.get("diagnosis") or not p["scf_hartree"] for p in parts):
        status = "review"
    if target != "inspect" and status == "normal":
        f = last["frequencies_cm_inverse"]
        n = len(last["geometry_atomic_number_angstrom"])
        if (
            not f
            or n < 2
            or len(f) != mode_count(last["geometry_atomic_number_angstrom"])
            or min(map(abs, f)) < 1
            or last["imaginary_modes"] != int(target == "ts")
            or not last["optimization_completed"]
        ):
            status = "review"
    return {"status": status, "target": target, "sections": parts}


def orbital_csv(data: dict) -> str:
    lines = ["spin,orbital_index,occupation,energy_hartree,energy_eV,frontier"]
    for spin in ("alpha", "beta"):
        orbital = (data.get("orbitals") or {}).get(spin) or {}
        occupied = orbital.get("occupied") or []
        virtual = orbital.get("virtual") or []
        for i, energy in enumerate(occupied, 1):
            label = "HOMO" if i == len(occupied) else ""
            lines.append(f"{spin},{i},occupied,{energy},{energy * 27.211386245988:.8f},{label}")
        for j, energy in enumerate(virtual, 1):
            label = "LUMO" if j == 1 else ""
            lines.append(
                f"{spin},{len(occupied) + j},virtual,{energy},"
                f"{energy * 27.211386245988:.8f},{label}"
            )
    return "\n".join(lines) + "\n"


def analyze(
    path: Path,
    output: Path,
    target: str = "inspect",
    *,
    request: Quantum | None = None,
    structure: dict | None = None,
    worker_status: str | None = None,
) -> dict:
    if path.stat().st_size > 128_000_000:
        raise ValueError("Log exceeds 128 MB")
    text = path.read_text(encoding="latin1")
    if request:
        from .review import assess

        result = assess(request, text, structure)
        target = result["target"]
        result["worker_status"] = worker_status
        if worker_status == "error" or (
            worker_status == "review" and result["status"] == "normal"
        ):
            result["status"] = worker_status
            result["issues"].append("执行端报告异常，保留原判定")
    else:
        result = parse(text, target)
    output.mkdir(parents=True, exist_ok=False)
    (output / "analysis.json").write_text(
        json.dumps(result, indent=2, allow_nan=False), encoding="utf8"
    )
    report = [
        "# Gaussian · 计算检查",
        "",
        f"总体状态 `{result['status']}`，检查目标 `{target}`。正常终止仅说明程序结束。过渡态还需核对振动方向与 IRC。",
        "",
    ]
    report.extend("- " + item for item in result.get("issues", []))
    for i, p in enumerate(result["sections"], 1):
        report += [f"## 第 {i} 段 · {p['termination']}", ""]
        for k, v in p.items():
            if k == "scf_hartree" and v:
                report.append(f"- Last SCF (Hartree)  {v[-1]}")
            elif k != "route" and isinstance(v, (float, int, str)):
                report.append(f"- {k}  {v}")
        if p["frequencies_cm_inverse"]:
            report.append(
                "- 振动频率 (cm⁻¹)  " + ", ".join(map(str, p["frequencies_cm_inverse"]))
            )
        for spin in ("alpha", "beta"):
            frontier = p.get(spin + "_frontier")
            if frontier:
                report.append(
                    f"- {spin} HOMO (轨道 {frontier['homo_orbital']})  {frontier['homo_hartree']} Eh"
                    f" · LUMO (轨道 {frontier['lumo_orbital']})  {frontier['lumo_hartree']} Eh"
                    f" · gap {frontier['gap_eV']:.5f} eV"
                )
        report.append("")
        prefix = output / f"step-{i}"
        prefix.with_suffix(".csv").write_text(
            "scf_index,energy_hartree\n"
            + "".join(f"{j},{e}\n" for j, e in enumerate(p["scf_hartree"], 1)),
            encoding="ascii",
        )
        export_step(prefix, p)
        if p.get("orbitals"):
            prefix.with_suffix(".orbitals.csv").write_text(orbital_csv(p), encoding="ascii")
        if p["excitations"]:
            prefix.with_suffix(".td.csv").write_text(
                "state,energy_eV,wavelength_nm,oscillator_strength\n"
                + "".join("{state},{eV},{nm},{f}\n".format(**row) for row in p["excitations"]),
                encoding="ascii",
            )
        modes = p["frequencies_cm_inverse"]
        ir = p["ir_km_mol"]
        if modes:
            prefix.with_suffix(".ir.csv").write_text(
                "wavenumber_cm-1,intensity_km_mol\n"
                + "".join(
                    f"{v},{ir[j] if len(ir) == len(modes) else ''}\n"
                    for j, v in enumerate(modes)
                ),
                encoding="ascii",
            )
    (output / "report.md").write_text("\n".join(report), encoding="utf8")
    return result
