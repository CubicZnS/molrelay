"""Versioned, local views over checked research results."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field, model_validator

from .contracts import Strict
from .research_data import CONDITION_FIELDS, AnalysisRequest
from .research_ops import AnalysisResult, analyze
from .research_report import render
from .research_state import source_version

Mark = Literal["table", "bar", "line", "scatter"]
Palette = Literal["blue", "green", "orange", "purple", "teal"]
Group = Literal["grouped", "merged"]
Sort = Literal["original", "ascending", "descending", "key"]
Label = Annotated[str, Field(max_length=80, pattern=r"^[^<>\x00-\x1f]*$")]
Color = Annotated[str, Field(pattern=r"^rgb\([0-9]{1,3}, [0-9]{1,3}, [0-9]{1,3}\)$")]


class Patch(Strict):
    mark: Mark | None = None
    group: Group | None = None
    color_by: Literal["group", "single"] | None = None
    palette: Palette | None = None
    series_order: list[str] | None = Field(default=None, max_length=100)
    sort: Sort | None = None
    label: Label | None = None
    legend: bool | None = None
    labels: bool | None = None


class Spec(Strict):
    mark: Mark
    x: str
    y: str
    units: dict[str, str]
    group: Group = "grouped"
    color_by: Literal["group", "single"] = "group"
    series_order: list[str]
    palette: Palette = "blue"
    sort: Sort = "original"
    label: Label = ""
    legend: bool = True
    labels: bool = False


class Receipt(Strict):
    status: Literal["ok", "failed"]
    rows: int = Field(ge=0, le=100)
    marks: int = Field(ge=0, le=100)
    legend: int = Field(ge=0, le=100)
    series: list[str] = Field(max_length=100)
    colors: list[Color] = Field(max_length=100)
    theme: Literal["light", "dark"] = "light"


class Command(Strict):
    id: str = Field(pattern="^[a-f0-9]{32}$")
    revision: int = Field(ge=1)
    patch: Patch | None = None
    receipt: Receipt | None = None
    undo: Literal[True] | None = None
    analysis: AnalysisRequest | None = None

    @model_validator(mode="after")
    def exclusive(self):
        if (
            sum(v is not None for v in (self.patch, self.receipt, self.undo, self.analysis))
            != 1
        ):
            raise ValueError("One edit at a time")
        return self


def _spec(result: AnalysisResult, plot: str | None = None) -> Spec:
    q = result.request
    groups = [v["group"] for v in result.values]
    mark: Mark = "scatter" if q.x_field else "table"
    if plot == "bar":
        mark = "bar"
    return Spec(
        mark=mark,
        x=q.x_field or "key",
        y=q.field,
        units=result.dataset.units,
        series_order=groups,
    )


def _version(result: AnalysisResult, spec: Spec, parent: int | None) -> dict:
    return {
        "result_id": result.id,
        "spec": spec.model_dump(),
        "parent": parent,
        "receipt": None,
    }


def attach(record: dict, digest: dict) -> None:
    if not record.get("research_results") or "artifacts" in record:
        return
    charts = []
    for raw in record["research_results"]:
        result = AnalysisResult.model_validate(raw)
        if not result.values:
            continue
        spec = _spec(result, record.get("artifact_plot"))
        charts.append(
            {
                "version": "artifact-v1",
                "condition_grouping": any(
                    any(k in row for k in CONDITION_FIELDS) for row in digest.get("steps", [])
                ),
                "id": uuid4().hex,
                "original": result.id,
                "sources": {result.id: source_version(digest, result.request)},
                "versions": [_version(result, spec, None)],
                "results": {},
                "reports": {result.id: render(result, record.get("artifact_plot"))},
            }
        )
    if charts:
        record["artifacts"] = charts


def _validate_receipt(receipt: Receipt, result: AnalysisResult, spec: Spec) -> None:
    n = sum(len(v["keys"]) for v in result.values)
    drawn = receipt.status == "ok" and spec.mark != "table"
    groups = (spec.series_order if spec.color_by == "group" else [spec.y]) if drawn else []
    if (
        receipt.rows != n
        or receipt.marks != (n if drawn else 0)
        or receipt.series != groups
        or receipt.legend != (len(groups) if spec.legend else 0)
        or len(receipt.colors) != len(groups)
        or len(set(receipt.colors)) != len(groups)
    ):
        raise ValueError("Rendered chart does not match result")
    for rgb in receipt.colors:
        if any(int(v) > 255 for v in rgb[4:-1].split(", ")):
            raise ValueError("Invalid RGB")


def update(state: dict, cmd: Command) -> tuple[dict, dict | None]:
    """Resolve the exact local object. The client never supplies its source values."""
    matches = [
        (r, a)
        for r in [state["initial"], *state.get("turns", [])]
        for a in r.get("artifacts", [])
        if a["id"] == cmd.id
    ]
    if len(matches) != 1:
        raise ValueError("Unknown chart")
    record, chart = matches[0]
    versions = chart["versions"]
    if chart["version"] != "artifact-v1" or cmd.revision != len(versions):
        raise ValueError("Outdated revision")
    current = versions[-1]
    original = next(r for r in record["research_results"] if r["id"] == chart["original"])
    raw = chart["results"].get(current["result_id"], original)
    result = AnalysisResult.model_validate(raw)
    if (
        result.id != current["result_id"]
        or result.dataset.target != f"{state['target']['kind']}:{state['target']['id']}"
    ):
        raise ValueError("Wrong result")
    spec = Spec.model_validate(current["spec"])
    if cmd.receipt:
        _validate_receipt(cmd.receipt, result, spec)
        current["receipt"] = cmd.receipt.model_dump()
        return chart, None
    if cmd.undo:
        if not current["parent"]:
            raise ValueError("Nothing to undo")
        prior = versions[current["parent"] - 1]
        versions.append({**prior, "receipt": None})
        return chart, None
    if cmd.analysis:
        digest = state["digest"]
        if source_version(digest, result.request) != chart["sources"][result.id]:
            raise ValueError("Stale data")
        query = cmd.analysis
        if result.request.design and query.design != result.request.design:
            raise ValueError("A display editor cannot discard bound roles")
        result = analyze(digest, query)
        if not result.values:
            raise ValueError("No permitted analysis")
        saved = result.model_dump()
        chart["sources"][result.id] = source_version(digest, result.request)
        if result.id != chart["original"]:
            chart["results"][result.id] = saved
            chart["reports"][result.id] = render(result)
        spec = _spec(result)
        spec.palette = current["spec"]["palette"]
        versions.append(_version(result, spec, len(versions)))
        return chart, {"research_results": [saved]}
    assert cmd.patch
    changes = cmd.patch.model_dump(exclude_none=True)
    if not changes:
        raise ValueError("Empty patch")
    edited = Spec.model_validate({**spec.model_dump(), **changes})
    if sorted(edited.series_order) != sorted(spec.series_order):
        raise ValueError("Wrong group IDs")
    if edited.mark in ("line", "scatter") and not result.request.x_field:
        raise ValueError("Numeric X required")
    if edited.mark == "line":
        d = result.dataset
        if d.missing_ids or d.exclusions or d.unexpected or d.expected_ids is None:
            raise ValueError("No line across missing observations")
        for group in result.values:
            xs = [row.values[edited.x] for row in d.rows if row.key in group["keys"]]
            if len(xs) != len(set(xs)) or len(xs) < 2:
                raise ValueError("Line requires distinct X within each group")
    if edited == spec:
        raise ValueError("No change")
    versions.append(_version(result, edited, len(versions)))
    return chart, None


def display_context(state: dict, selected: str | None) -> dict | None:
    """Expose only a current selected view, never client-supplied observations."""
    views = [
        (r, a)
        for r in [state.get("initial", {}), *state.get("turns", [])]
        for a in r.get("artifacts", [])
        if not selected or a["id"] == selected
    ]
    if len(views) != 1:
        return None
    record, chart = views[0]
    current = chart["versions"][-1]
    original = next(r for r in record["research_results"] if r["id"] == chart["original"])
    result = chart["results"].get(current["result_id"], original)
    request = AnalysisRequest.model_validate(result["request"])
    if source_version(state["digest"], request) != chart["sources"][result["id"]]:
        return None
    return {
        "revision": len(chart["versions"]),
        "request": result["request"],
        "spec": current["spec"],
        "receipt": current["receipt"],
    }
