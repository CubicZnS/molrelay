"""Request-aware checks for a single gaussian-v1 calculation."""

import math
import re

from .deck import ELEMENTS, Quantum, deck
from .glog import mode_count, parse
from .templates import PARSER, qualified_recipe


def _cross(u, v):
    return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])


def same_geometry(a: list, b: list) -> bool:
    """Compare indexed coordinates up to translation and proper rotation."""
    if len(a) != len(b) or not a:
        return False
    tolerance = 1e-4  # Angstroms, including Gaussian's printed-coordinate rounding.
    if any(
        abs(math.dist(row[1:], a[j][1:]) - math.dist(b[i][1:], b[j][1:])) > tolerance
        for i, row in enumerate(a)
        for j in range(i)
    ):
        return False
    if len(a) < 4:
        return True

    # Distances admit reflections. Use a wide indexed triangle and compare which
    # side of its plane the other atoms occupy. Planar geometries have no handedness.
    def centered(rows):
        return [tuple(x - origin for x, origin in zip(row[1:], rows[0][1:])) for row in rows]

    left, right = centered(a), centered(b)
    axis = max(range(len(left)), key=lambda i: math.hypot(*left[i]))
    third = max(range(len(left)), key=lambda i: math.hypot(*_cross(left[axis], left[i])))
    normal_a = _cross(left[axis], left[third])
    normal_b = _cross(right[axis], right[third])
    area_a, area_b = math.hypot(*normal_a), math.hypot(*normal_b)
    if area_a <= tolerance * math.hypot(*left[axis]):
        return True
    if not area_b:
        return False
    for p, q in zip(left, right, strict=True):
        h = math.sumprod(normal_a, p) / area_a
        k = math.sumprod(normal_b, q) / area_b
        if h * k < 0 and min(abs(h), abs(k)) > tolerance:
            return False
    return True


def assess(q: Quantum, text: str, structure: dict | None = None) -> dict:
    result = parse(text)
    steps = result["sections"]
    template = qualified_recipe(q)
    result.update(
        template=template,
        parser=PARSER,
        target={"optfreq": "minimum", "ts": "ts"}.get(q.task, "inspect"),
    )
    expected = template["steps"]
    # Some versions put the optimization and frequency records in a single section.
    if len(steps) == len(expected) - 1 and expected[0] in ("Opt", "TS") and "Freq" in expected:
        expected = [expected[0] + "+Freq", *expected[2:]]
    issues: list[str] = []
    if len(steps) != len(expected):
        issues.append("日志段数与模板不一致")
    gjf = deck(q)
    fingerprint = gjf.splitlines()[5]
    requested_routes = [
        "".join(line.lower().split()) for line in gjf.splitlines() if line.startswith("#")
    ]
    numbers = [ELEMENTS.index(a[0]) for a in q.atoms]
    electrons = sum(numbers) - q.charge
    for index, s in enumerate(steps):
        label = expected[index] if index < len(expected) else "?"
        s["step"] = label
        problems: list[str] = []
        s["issues"] = problems

        def check(ok, reason, errors=problems):
            if not ok:
                errors.append(reason)

        check(s["termination"] == "normal", "未正常终止")
        check(s["scf_hartree"], "缺少 SCF 能量")
        check(s.get("fingerprints") == [fingerprint], "请求指纹缺失或不一致")
        check(not s.get("diagnosis"), s.get("advice", "异常日志"))
        check(
            (s.get("charge"), s.get("multiplicity")) == (q.charge, q.multiplicity),
            "电荷或自旋不符",
        )
        basis = (q.final_basis if label == "SP" and q.final_basis else q.basis).lower()
        route = "".join(s.get("route", "").lower().split())
        level = q.method.lower() + "/" + basis
        check(level in route and s.get("basis", basis).lower() == basis, "方法或基组不符")
        method = (s["scf_method"] or "").lower()
        check(
            method in {p + q.method.lower() for p in ("", "r", "u", "ro")}, "SCF 方法不符或缺失"
        )
        orbitals = s.get("orbitals") or {}
        if orbitals:
            alpha = orbitals.get("alpha") or {}
            beta = orbitals.get("beta") or {}
            alpha_occ = len(alpha.get("occupied") or [])
            if beta:
                expected_alpha = (electrons + q.multiplicity - 1) // 2
                expected_beta = electrons - expected_alpha
                check(alpha_occ == expected_alpha, "alpha 占据轨道数与电子数不符")
                check(
                    len(beta.get("occupied") or []) == expected_beta,
                    "beta 占据轨道数与电子数不符",
                )
            else:
                # Restricted closed shell prints one doubly-occupied alpha block.
                check(q.multiplicity == 1, "开壳层缺少 beta 轨道")
                check(alpha_occ == electrons // 2, "alpha 占据轨道数与电子数不符")
        if q.cubes in ("frontier", "density+frontier"):
            check(bool(s.get("alpha_frontier")), "缺少 alpha 前线轨道")
            expected_beta = electrons - (electrons + q.multiplicity - 1) // 2
            if expected_beta and (s.get("orbitals") or {}).get("beta"):
                check(bool(s.get("beta_frontier")), "缺少 beta 前线轨道")
        if index == 0 or label == "SP":
            check(route == requested_routes[0 if index == 0 else -1], "Route 与预览不符")
            check(
                ("scrf=(smd,solvent=" + q.solvent.lower() + ")" in route)
                if q.solvent
                else "scrf" not in route,
                "溶剂模型不符",
            )
        else:
            check(
                "scrf=check" in route
                or (
                    ("solvent=" + q.solvent.lower()) in route
                    if q.solvent
                    else "scrf" not in route
                ),
                "频率段溶剂不符",
            )
        geom = s["geometry_atomic_number_angstrom"]
        check([a[0] for a in geom] == numbers, "原子组成或顺序不符，或缺少坐标")
        if index:
            check(
                same_geometry(steps[index - 1]["geometry_atomic_number_angstrom"], geom),
                "跨段几何不一致",
            )
        elif label in ("SP", "Freq", "TD"):
            check(same_geometry(q.atoms, geom), "与输入几何不符")
        if label.startswith(("Opt", "TS")):
            check("opt" in route and s["optimization_completed"], "未确认优化收敛")
            check(("ts," in route) == label.startswith("TS"), "优化目标不符")
            if s["convergence"]:
                check(
                    len(s["convergence"]) >= 4
                    and all(c["passed"] for c in s["convergence"][-4:]),
                    "最后一组收敛判据未全部通过",
                )
        if "Freq" in label:
            modes = s["frequencies_cm_inverse"]
            check(
                "freq" in route and modes and len(modes) == mode_count(geom),
                "振动模式缺失或数量不符",
            )
            check(all(abs(v) >= 1 for v in modes), "存在近零振动模式")
            check(s["imaginary_modes"] == int(q.task == "ts"), "虚频数不符合目标")
            check(
                all(k in s for k in ("zpe_hartree", "enthalpy_hartree", "gibbs_hartree")),
                "缺少 ZPE、H 或 G",
            )
            check(len(s["ir_km_mol"]) == len(modes), "IR 强度无法逐项配对")
            check(
                s.get("temperature_K") == 298.15 and s.get("pressure_atm") == 1,
                "热化学温压缺失或非默认值",
            )
        else:
            check(
                not s["frequencies_cm_inverse"] and "gibbs_hartree" not in s,
                "意外的频率或热化学数据",
            )
        if label == "SP":
            check("sp" in route and not s["optimization_completed"], "未确认单点段")
        if q.task == "td":
            check(
                [x["state"] for x in s["excitations"]] == list(range(1, 11)), "TD 激发态不完整"
            )
        if q.npa and index == 0:
            check(len(s["npa_e"]) == len(numbers), "NPA 缺失")
        for key in ("npa_e", "mulliken_e"):
            if s[key]:
                check(
                    len(s[key]) == len(numbers) and abs(sum(s[key]) - q.charge) < 0.002,
                    key + " 数量或总电荷不符",
                )
        if structure and [a[0] for a in geom] == numbers:
            from .drawing import output_issues

            problems.extend(output_issues(structure, geom))
        issues.extend(f"第 {index + 1} 段 · {problem}" for problem in problems)
    if q.task.startswith("irc") or q.task == "ts":
        issues.append("需人工核对过渡态振动方向和 IRC 端点")
    if issues and result["status"] == "normal":
        result["status"] = "review"
    result["issues"] = issues
    revision = re.search(r"Gaussian (?:09|16):\s+(\S+)", text)
    result["revision"] = revision[1] if revision else None
    return result
