"""Reviewed Gaussian input vocabulary. Coordinates are in angstroms."""

import hashlib
import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ELEMENTS = [
    "X",
    "H",
    "He",
    "Li",
    "Be",
    "B",
    "C",
    "N",
    "O",
    "F",
    "Ne",
    "Na",
    "Mg",
    "Al",
    "Si",
    "P",
    "S",
    "Cl",
    "Ar",
    "K",
    "Ca",
    "Sc",
    "Ti",
    "V",
    "Cr",
    "Mn",
    "Fe",
    "Co",
    "Ni",
    "Cu",
    "Zn",
    "Ga",
    "Ge",
    "As",
    "Se",
    "Br",
    "Kr",
]
TASKS = {
    "sp": "SP",
    "opt": "Opt",
    "freq": "Freq",
    "optfreq": "Opt Freq",
    "ts": "Opt=(TS,CalcFC) Freq",
    "irc-forward": "IRC=(Forward,CalcFC,MaxPoints=30)",
    "irc-reverse": "IRC=(Reverse,CalcFC,MaxPoints=30)",
    "td": "TD=(NStates=10)",
    "refine": "Opt Freq",
}
Basis = Literal["STO-3G", "6-31G(d)", "6-31+G(d,p)", "Def2SVP", "Def2TZVP", "cc-pVDZ"]
Coordinate = Annotated[float, Field(ge=-1000, le=1000, allow_inf_nan=False)]


class Quantum(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal["gaussian-v1"]
    atoms: list[tuple[str, Coordinate, Coordinate, Coordinate]] = Field(
        min_length=1, max_length=250
    )
    charge: int = Field(default=0, ge=-8, le=8)
    multiplicity: int = Field(default=1, ge=1, le=9)
    task: Literal[
        "sp", "opt", "freq", "optfreq", "ts", "irc-forward", "irc-reverse", "td", "refine"
    ] = "optfreq"
    method: Literal["HF", "B3LYP", "PBE1PBE", "M062X", "wB97XD"] = "B3LYP"
    basis: Basis = "6-31G(d)"
    final_basis: Basis | None = None
    solvent: (
        Literal["Water", "Acetonitrile", "Toluene", "Ethanol", "Dichloromethane"] | None
    ) = None
    cores: int = Field(default=2, ge=1, le=16)
    memory_gb: int = Field(default=2, ge=1, le=24)
    npa: bool = False
    cubes: Literal["none", "density", "frontier", "density+frontier"] = "none"

    @field_validator("atoms", mode="before")
    @classmethod
    def atom_rows(cls, rows):
        if isinstance(rows, list):
            return [tuple(row) if isinstance(row, list) else row for row in rows]
        return rows

    @model_validator(mode="after")
    def validate_state(self):
        electrons = -self.charge
        for i, (element, *xyz) in enumerate(self.atoms):
            if element not in ELEMENTS[1:]:
                raise ValueError("Unsupported element")
            electrons += ELEMENTS.index(element)
            if any(math.dist(xyz, a[1:]) < 0.3 for a in self.atoms[:i]):
                raise ValueError("Overlapping nuclei")
        paired = electrons - self.multiplicity + 1
        if electrons < 1 or paired < 0 or paired % 2:
            raise ValueError("Charge and multiplicity inconsistent with electron count")
        if (self.task == "refine") != (self.final_basis is not None):
            raise ValueError("Only refine requires final_basis")
        if self.final_basis == self.basis:
            raise ValueError("Specify a different refinement basis")
        if self.task == "td" and self.multiplicity != 1:
            raise ValueError("TD template limited to singlets")
        return self


def fingerprint(q: Quantum) -> str:
    """Bind a request to its log title, preserving pre-cube water references."""
    # The cube option is appended last. Omitting its default keeps every input
    # that existed before it byte-identical, including the qualified water decks.
    payload = q.model_dump_json(exclude={"cubes"} if q.cubes == "none" else None)
    return hashlib.sha256(payload.encode()).hexdigest()[:20]


def deck(q: Quantum) -> str:
    def section(basis, action):
        route = [f"#p {q.method}/{basis}", action]
        if q.method != "HF":
            route.append("Int=UltraFine")
        if q.solvent:
            route.append(f"SCRF=(SMD,Solvent={q.solvent})")
        if q.npa:
            route.append("Pop=NPA")
        return [
            "%chk=job.chk",
            f"%nprocshared={q.cores}",
            f"%mem={q.memory_gb}GB",
            " ".join(route),
            "",
        ]

    lines = section(q.basis, TASKS[q.task]) + [
        "MolRelay-" + fingerprint(q),
        "",
        f"{q.charge} {q.multiplicity}",
    ]
    lines.extend(f"{e:2} {x:15.9f} {y:15.9f} {z:15.9f}" for e, x, y, z in q.atoms)
    lines.append("")
    if q.final_basis:
        lines += ["--Link1--", *section(q.final_basis, "SP Geom=AllCheck Guess=Read")]
    return "\n".join(lines) + "\n"
