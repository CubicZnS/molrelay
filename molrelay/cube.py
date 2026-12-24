"""Read fixed Gaussian cube grids without rendering or rewriting them."""

from __future__ import annotations

import math
from pathlib import Path

BOHR_TO_ANGSTROM = 0.529177210903
MAX_CUBE_BYTES = 128_000_000
MAX_GRID_POINTS = 4_000_000


class CubeError(ValueError):
    """A malformed, oversized or unsupported Gaussian cube file."""


def _fields(line: str, count: int) -> list[float]:
    parts = line.split()
    if len(parts) < count:
        raise CubeError("Truncated cube header")
    try:
        values = [float(part.replace("D", "E")) for part in parts[:count]]
    except ValueError as exc:
        raise CubeError("Invalid cube header number") from exc
    if not all(math.isfinite(value) for value in values):
        raise CubeError("Invalid cube header number")
    return values


def _volume(vectors: list[list[float]]) -> float:
    (a, b, c) = vectors
    return abs(
        a[0] * (b[1] * c[2] - b[2] * c[1])
        - a[1] * (b[0] * c[2] - b[2] * c[0])
        + a[2] * (b[0] * c[1] - b[1] * c[0])
    )


def read_cube(path: Path) -> dict:
    """Return header facts plus min/max and both volume integrals.

    Gaussian writes grid coordinates in bohr, density in e/bohr^3 and
    molecular-orbital amplitudes in bohr^-3/2. Only single-valued cubes are
    accepted (one density or one selected orbital).
    """
    if path.stat().st_size > MAX_CUBE_BYTES:
        raise CubeError("Cube exceeds 128 MB")
    try:
        with path.open("r", encoding="ascii") as stream:
            title = stream.readline().rstrip("\r\n")
            comment = stream.readline().rstrip("\r\n")
            head = stream.readline().split()
            if len(head) < 5:
                raise CubeError("Truncated cube header")
            try:
                natoms_signed = int(head[0])
                origin = [float(value) for value in head[1:4]]
                nvalues = int(head[4])
            except ValueError as exc:
                raise CubeError("Invalid cube header number") from exc
            if natoms_signed == 0 or nvalues != 1:
                raise CubeError("Only single-valued molecular cubes are supported")
            if not all(math.isfinite(value) for value in origin):
                raise CubeError("Invalid cube origin")
            dims: list[int] = []
            vectors: list[list[float]] = []
            for _ in range(3):
                parts = stream.readline().split()
                if len(parts) < 4:
                    raise CubeError("Truncated cube grid header")
                try:
                    count = int(parts[0])
                    vector = [float(value) for value in parts[1:4]]
                except ValueError as exc:
                    raise CubeError("Invalid cube grid header") from exc
                if count <= 0 or not all(math.isfinite(value) for value in vector):
                    raise CubeError("Invalid cube grid axis")
                dims.append(count)
                vectors.append(vector)
            expected = dims[0] * dims[1] * dims[2]
            if expected > MAX_GRID_POINTS:
                raise CubeError("Cube grid is too large")
            atoms: list[dict] = []
            for _ in range(abs(natoms_signed)):
                parts = stream.readline().split()
                if len(parts) < 5:
                    raise CubeError("Truncated cube atom table")
                try:
                    z = int(parts[0])
                    charge = float(parts[1])
                    xyz = [float(value) for value in parts[2:5]]
                except ValueError as exc:
                    raise CubeError("Invalid cube atom record") from exc
                if z <= 0 or not all(math.isfinite(value) for value in xyz):
                    raise CubeError("Invalid cube atom record")
                atoms.append({"z": z, "charge": charge, "xyz": xyz})
            mo_numbers: list[int] | None = None
            if natoms_signed < 0:
                row = stream.readline().split()
                if not row:
                    raise CubeError("Missing MO index record")
                try:
                    integers = [int(value) for value in row]
                except ValueError as exc:
                    raise CubeError("Invalid MO index record") from exc
                nmo = integers[0]
                mo_numbers = integers[1:]
                while len(mo_numbers) < nmo:
                    row = stream.readline().split()
                    if not row:
                        raise CubeError("Truncated MO index record")
                    try:
                        mo_numbers.extend(int(value) for value in row)
                    except ValueError as exc:
                        raise CubeError("Invalid MO index record") from exc
                if nmo < 1 or len(mo_numbers) != nmo or nvalues != nmo:
                    raise CubeError("MO index record does not match cube values")
            total = 0.0
            squared = 0.0
            lowest = math.inf
            highest = -math.inf
            count = 0
            for line in stream:
                for token in line.split():
                    try:
                        value = float(token.replace("D", "E"))
                    except ValueError as exc:
                        raise CubeError("Invalid cube value") from exc
                    if not math.isfinite(value):
                        raise CubeError("Invalid cube value")
                    total += value
                    squared += value * value
                    lowest = min(lowest, value)
                    highest = max(highest, value)
                    count += 1
    except UnicodeDecodeError as exc:
        raise CubeError("Cube is not ASCII text") from exc
    if count != expected:
        raise CubeError("Cube value count does not match grid")
    voxel = _volume(vectors)
    if voxel <= 0:
        raise CubeError("Degenerate cube grid")
    return {
        "title": title,
        "comment": comment,
        "natoms": abs(natoms_signed),
        "natoms_signed": natoms_signed,
        "origin_bohr": origin,
        "grid": dims,
        "vectors_bohr": vectors,
        "nvalues": nvalues,
        "mo_numbers": mo_numbers,
        "atoms_bohr": atoms,
        "value_min": lowest,
        "value_max": highest,
        "value_count": count,
        "voxel_volume_bohr3": voxel,
        "integral": total * voxel,
        "integral_squared": squared * voxel,
    }
