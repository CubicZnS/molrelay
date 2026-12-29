"""Target-local, immutable-by-convention research snapshots and row selection."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .contracts import Strict
from .research_quality import UseDecision, assess_use
from .research_question import Design, QuestionPlan, bind_question

CONDITION_FIELDS = (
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


def condition(step: dict) -> tuple:
    return tuple(step.get(k) for k in CONDITION_FIELDS)


def condition_label(step: dict, coordinates: list[str]) -> str:
    """Display only distinguishing coordinates. Quote strings to keep boundaries unambiguous."""
    names = {
        "temperature_K": "温度",
        "pressure_atm": "压力",
        "method": "方法",
        "basis": "基组",
        "solvent": "溶剂",
        "task": "任务",
        "charge": "电荷",
        "multiplicity": "多重度",
        "composition": "组成",
        "condition": "条件",
        "final_basis": "最终基组",
    }
    labels = []
    for field in coordinates:
        value = step.get(field)
        shown = json.dumps(value, ensure_ascii=False) if field in step else "未记录"
        if isinstance(value, (float, int)):
            shown += {"temperature_K": " K", "pressure_atm": " atm"}.get(field, "")
        elif field == "solvent" and field in step and value is None:
            shown = "气相"
        labels.append(f"{names[field]} {shown}")
    return " · ".join(labels)


Key = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
Metric = Annotated[
    str, Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_]*(\.[a-zA-Z0-9_]+)?$", max_length=80)
]
PAIRED = {"pearson", "spearman", "regression", "leave_one_out", "difference"}
UNITS = {
    "gibbs_hartree": "Eh",
    "electronic_energy_hartree": "Eh",
    "enthalpy_hartree": "Eh",
    "zpe_hartree": "Eh",
    "delta_g_kj_mol": "kJ/mol",
    "temperature_K": "K",
    "pressure_atm": "atm",
    "dipole_debye": "D",
    "strongest_transition.nm": "nm",
    "strongest_transition.eV": "eV",
    "strongest_transition.f": "1",
    "imaginary_modes": "1",
}
# Scale to the first unit of each family.
SCALES = {
    "Eh": ("energy", 2625.4996394799),
    "kJ/mol": ("energy", 1.0),
    "kcal/mol": ("energy", 4.184),
    "nm": ("length", 1.0),
    "Å": ("length", 0.1),
    "V": ("voltage", 1.0),
    "mV": ("voltage", 0.001),
    "s": ("time", 1.0),
    "ms": ("time", 0.001),
}
GROUPS = Literal[
    "task",
    "method",
    "basis",
    "solvent",
    "temperature_K",
    "pressure_atm",
    "group",
    "batch",
    "condition",
]


class Contract(Strict):
    schema_version: Literal["research-v1"] = "research-v1"


class AnalysisRequest(Contract):
    operation: Literal[
        "compare",
        "rank",
        "summary",
        "mean",
        "difference",
        "convert",
        "pearson",
        "spearman",
        "regression",
        "leave_one_out",
    ]
    field: Metric
    design: Design | None = None
    x_field: Metric | None = None
    scope: list[Key] | None = Field(default=None, min_length=1, max_length=100)
    task: Key | None = None
    group_by: GROUPS | None = None
    descending: bool = True
    unit: str | None = Field(default=None, max_length=16)

    @model_validator(mode="after")
    def validate_request(self):
        if (
            self.operation != "compare" and (self.operation in PAIRED) != bool(self.x_field)
        ) or self.field == self.x_field:
            raise ValueError(
                "Use distinct axes for paired operations or a two-field comparison"
            )
        if self.scope and len(set(self.scope)) != len(self.scope):
            raise ValueError("Repeated sample")
        if self.operation == "convert" and not self.unit:
            raise ValueError("Specify the destination unit")
        return self


class EvidenceSnapshot(Contract):
    target: str
    revision: str
    expected_ids: list[Key] | None
    records: dict[str, dict]
    duplicate_ids: list[str]
    source_versions: dict[str, str]


class SourceRef(Contract):
    step_id: Key
    field_path: Metric
    source_version: str


class Row(Contract):
    key: Key
    group: str
    values: dict[str, float]
    sources: list[SourceRef]


class Dataset(Contract):
    target: str
    revision: str
    expected_ids: list[str] | None
    rows: list[Row]
    units: dict[str, str]
    included_ids: list[str]
    missing_ids: list[str]
    exclusions: dict[str, str]
    unexpected: list[str]
    missing_fields: dict[str, list[str]]
    decisions: list[UseDecision] = Field(default_factory=list)


def fingerprint(obj: object) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def build_snapshot(digest: dict) -> EvidenceSnapshot:
    target = digest.get("target") or {
        "kind": "batch",
        "id": (digest.get("batch") or {}).get("id"),
    }
    records: dict[str, dict] = {}
    duplicates = set()
    for row in digest["steps"]:
        k = row["key"]
        if k in records:
            duplicates.add(k)
        records[k] = row
    ids = digest.get("expected_ids")
    if ids is not None:
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate manifest keys")
        ids = sorted(ids)
    versions = {
        k: fingerprint(
            {
                field: value
                for field, value in v.items()
                if field not in ("updated", "worker", "elapsed_seconds")
            }
        )
        for k, v in records.items()
    }
    revision = fingerprint([target, ids, versions, sorted(duplicates)])
    return EvidenceSnapshot(
        target=f"{target['kind']}:{target['id']}",
        revision=revision,
        expected_ids=ids,
        records=records,
        source_versions=versions,
        duplicate_ids=sorted(duplicates),
    )


def numeric(row: dict, field: str) -> float | None:
    value = row.get(field)
    if "." in field:
        parent, child = field.split(".")
        if parent != "strongest_transition":
            raise ValueError("Unsupported nested metric")
        value = (row.get(parent) or {}).get(child)
    if (
        isinstance(value, bool)
        or not isinstance(value, (float, int))
        or not math.isfinite(value)
    ):
        return None
    return float(value)


def convert(value: float, source: str, unit: str) -> float:
    if source == unit:
        return value
    if source not in SCALES or unit not in SCALES or SCALES[source][0] != SCALES[unit][0]:
        raise ValueError("Incompatible unit")
    result = value * SCALES[source][1] / SCALES[unit][1]
    if not math.isfinite(result):
        raise ValueError("Conversion overflow")
    return result


def select_dataset(
    snapshot: EvidenceSnapshot, request: AnalysisRequest, plan: QuestionPlan | None = None
) -> Dataset:
    plan = plan or bind_question({}, request, snapshot=snapshot)
    decisions = assess_use(snapshot, plan)
    denied = {
        item.step: item.reason for item in decisions if item.status in ("blocked", "unknown")
    }
    records = snapshot.records
    universe = set(snapshot.expected_ids if snapshot.expected_ids is not None else records)
    keys = set(request.scope) if request.scope else universe
    if not keys <= universe:
        raise ValueError("Unknown scope")
    fields = [request.field] + ([request.x_field] if request.x_field else [])
    if any(f in {"job_id", "key", "state", "worker", "error", "updated"} for f in fields):
        raise ValueError("Not a metric")
    units: dict[str, str] = {}
    rows: list[Row] = []
    missing: dict[str, list[str]] = {}
    excluded: dict[str, str] = {}
    selected = []
    coordinates = []
    if request.group_by == "condition":
        # Shared dimensions cannot distinguish groups. Keep only varying
        # dimensions in labels, including explicit sample condition IDs.
        candidates = [records[k] for k in plan.scope if k in records and k not in denied]
        coordinates = [
            field
            for field in (*CONDITION_FIELDS, "condition")
            if len({(field in row, row.get(field)) for row in candidates}) > 1
        ]
    for k in sorted(keys):
        s = records.get(k)
        if (
            request.task
            and s
            and s.get("task")
            and s["task"] != request.task
            and k not in snapshot.duplicate_ids
        ):
            if request.scope:
                raise ValueError("Task and explicit scope disagree")
            continue
        selected.append(k)
        if k in snapshot.duplicate_ids:
            excluded[k] = "重复标识"
        elif not s or s.get("state", "succeeded") != "succeeded":
            missing[k] = fields
        elif request.task and not s.get("task"):
            missing[k] = ["task"]
        elif k in denied:
            excluded[k] = denied[k]
        elif request.group_by and request.group_by not in s and request.group_by != "condition":
            missing[k] = [request.group_by]
        else:
            raw = {f: numeric(s, f) for f in fields}
            absent = [f for f, v in raw.items() if v is None]
            if absent:
                missing[k] = absent
                continue
            values = {}
            try:
                for f, v in raw.items():
                    assert v is not None
                    source = s.get("units", {}).get(f, UNITS.get(f, ""))
                    dest = units.setdefault(
                        f,
                        (request.unit if f == request.field else None) or UNITS.get(f, source),
                    )
                    values[f] = convert(v, source, dest)
            except ValueError:
                excluded[k] = "单位不兼容或换算溢出"
                continue
            group = "合计"
            if request.design and request.design.strata:
                group = " · ".join(
                    f"{f}={json.dumps(s.get(f), ensure_ascii=False)}"
                    for f in request.design.strata
                )
            if request.group_by == "condition":
                if not any(k in s for k in CONDITION_FIELDS) and "condition" not in s:
                    missing[k] = ["condition"]
                    continue
                group = condition_label(s, coordinates) if coordinates else "同一条件"
            elif request.group_by:
                group = str(s[request.group_by])
            if request.group_by == "solvent" and s["solvent"] is None:
                group = "气相"
            rows.append(
                Row(
                    key=k,
                    group=group,
                    values=values,
                    sources=[
                        SourceRef(
                            step_id=k, field_path=f, source_version=snapshot.source_versions[k]
                        )
                        for f in fields
                    ],
                )
            )
    return Dataset(
        target=snapshot.target,
        revision=snapshot.revision,
        expected_ids=selected if snapshot.expected_ids is not None or request.scope else None,
        rows=rows,
        units=units,
        included_ids=[r.key for r in rows],
        missing_ids=list(missing),
        missing_fields=missing,
        decisions=decisions,
        exclusions=excluded,
        unexpected=sorted(set(records) - universe),
    )
