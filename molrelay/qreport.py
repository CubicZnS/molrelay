"""Portable vector plots and coordinates from printed numbers only."""

from pathlib import Path

from .deck import ELEMENTS


def plot(path: Path, x: list, y: list, ir=False):
    if not x or len(x) != len(y):
        return
    xmin, xmax = min(x), max(x)
    ymin, ymax = min(y), max(y)
    if ir:
        xmin, xmax = min(0, xmin), max(4000, xmax) * 1.04
        ymin = min(0, ymin)
    if xmax <= xmin or ymax <= ymin:
        return

    def px(v):
        return 140 + 600 * ((xmax - v) if ir else (v - xmin)) / (xmax - xmin)

    def py(v):
        return 260 - 195 * (v - ymin) / (ymax - ymin)

    title = "IR intensity (km/mol)" if ir else "SCF energy (Hartree)"
    axis = "Wavenumber (cm⁻¹)" if ir else "SCF record"
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 780 334" font-family="sans-serif" font-size="13" fill="#1b3853">',
        '<rect width="780" height="334" fill="white"/>',
        f'<text x="26" y="32" font-size="17" font-weight="bold">{title}</text>',
        f'<text x="440" y="316" text-anchor="middle">{axis}</text>',
    ]
    for i in range(5):
        yv = ymin + (ymax - ymin) * i / 4
        parts.append(
            f'<path d="M140 {py(yv)}h600" stroke="#d5e1eb"/><text x="129" y="{py(yv) + 4}" text-anchor="end">{yv:.6f}</text>'
        )
    for xv in (
        [xmin + i * (xmax - xmin) / 4 for i in range(5)]
        if ir
        else sorted({round(xmin + i * (xmax - xmin) / 4) for i in range(5)})
    ):
        parts.append(f'<text x="{px(xv)}" y="284" text-anchor="middle">{xv:.0f}</text>')
    points = [f"{px(a):.2f},{py(b):.2f}" for a, b in zip(x, y, strict=True)]
    if ir:
        for a, b in zip(x, y, strict=True):
            parts.append(
                f'<path d="M{px(a)} {py(0)}V{py(b)}" stroke="#007c76" stroke-width="2"/>'
            )
    else:
        parts.append(
            f'<polyline points="{" ".join(points)}" fill="none" stroke="#007c76" stroke-width="2"/>'
        )
    path.write_text("\n".join([*parts, "</svg>"]), encoding="utf8")


def xyz_text(data: dict, comment: str = "Final printed orientation in angstrom") -> str | None:
    coords = data["geometry_atomic_number_angstrom"]
    if not coords or not all(0 < a[0] < len(ELEMENTS) for a in coords):
        return None
    lines = [str(len(coords)), comment]
    lines.extend(f"{ELEMENTS[e]} {x:.8f} {y:.8f} {z:.8f}" for e, x, y, z in coords)
    return "\n".join(lines) + "\n"


def export_step(prefix: Path, data: dict):
    xyz = xyz_text(data)
    if xyz is not None:
        prefix.with_suffix(".xyz").write_text(xyz, encoding="ascii")
    energies = data["scf_hartree"]
    plot(prefix.with_suffix(".scf.svg"), list(range(1, len(energies) + 1)), energies)
    plot(prefix.with_suffix(".ir.svg"), data["frequencies_cm_inverse"], data["ir_km_mol"], True)
