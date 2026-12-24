"""Research batches: fixed gaussian-v1 steps joined by dependencies (batch-v1)."""

from __future__ import annotations

import hashlib
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .contracts import Id, Strict, uid
from .deck import ELEMENTS, Quantum

MAX_STEPS = 100
StepKey = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,31}$")]


class Budget(Strict):
    """An explicit limit on admitted jobs and concurrently running jobs."""

    max_jobs: int = Field(ge=1, le=MAX_STEPS)
    max_parallel: int = Field(ge=1, le=8)


class BatchStep(Strict):
    key: StepKey
    job: Quantum
    after: list[StepKey] = Field(default_factory=list, max_length=32)
    geometry_from: StepKey | None = None


class Batch(Strict):
    """A durable, operator-approved dependency graph of Gaussian requests."""

    version: Literal["batch-v1"] = "batch-v1"
    id: Id = Field(default_factory=uid)
    label: str = Field(default="", max_length=120)
    budget: Budget
    steps: list[BatchStep] = Field(min_length=1, max_length=MAX_STEPS)

    @model_validator(mode="after")
    def validate_graph(self):
        keys = [step.key for step in self.steps]
        if len(set(keys)) != len(keys):
            raise ValueError("Batch step keys must be unique")
        if len(self.steps) > self.budget.max_jobs:
            raise ValueError("Batch exceeds its max_jobs budget")
        known = set(keys)
        by_key = {step.key: step for step in self.steps}
        for step in self.steps:
            if len(set(step.after)) != len(step.after):
                raise ValueError("Duplicate dependency in after")
            if step.key in step.after or set(step.after) - known:
                raise ValueError("Dependency must name another batch step")
            if step.geometry_from is not None and step.geometry_from not in step.after:
                raise ValueError("geometry_from must also be an explicit dependency")
        if not topological(self):
            raise ValueError("Batch dependencies contain a cycle")
        for step in self.steps:
            source = by_key.get(step.geometry_from) if step.geometry_from else None
            if source is not None and [a[0] for a in source.job.atoms] != [
                a[0] for a in step.job.atoms
            ]:
                raise ValueError("geometry_from must keep the atom order and elements")
        return self


def topological(batch: Batch) -> list[BatchStep]:
    """Return steps in dependency order, or an empty list for a cycle."""
    done: set[str] = set()
    left = {step.key for step in batch.steps}
    order: list[BatchStep] = []
    while left:
        ready = [step for step in batch.steps if step.key in left and set(step.after) <= done]
        if not ready:
            return []
        for step in ready:
            done.add(step.key)
            left.remove(step.key)
            order.append(step)
    return order


def step_id(batch: str, key: str) -> str:
    """A deterministic job id: resubmitting the same batch is idempotent."""
    material = f"molrelay-batch-v1/{batch}/{key}".encode()
    return hashlib.sha256(material).hexdigest()[:32]


def geometry_atoms(source: Quantum, geometry: list) -> list[tuple[str, float, float, float]]:
    """Convert Gaussian's [atomic number, x, y, z] rows into input atoms."""
    if len(geometry) != len(source.atoms):
        raise ValueError("Geometry atom count differs")
    atoms: list[tuple[str, float, float, float]] = []
    for (symbol, *_), row in zip(source.atoms, geometry, strict=True):
        if len(row) != 4:
            raise ValueError("Geometry row is not [Z, x, y, z]")
        number, x, y, z = row
        if int(number) != ELEMENTS.index(symbol) or symbol not in ELEMENTS[1:]:
            raise ValueError("Geometry element order differs")
        atoms.append((symbol, float(x), float(y), float(z)))
    return atoms
