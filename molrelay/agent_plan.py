"""Bounded LLM research planning (plan-v1).

The model chooses from the same task-parameter vocabulary the operator uses in
the manual batch editor.  This module is the only bridge between that proposal
and the deterministic batch builder: model text never supplies coordinates,
files, executable paths, a route, or a command.  A valid plan is always rebuilt
from the confirmed ChemDraw structure and batch-previewed before it can reach
the controller.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, get_args, get_origin

from pydantic import Field, TypeAdapter, ValidationError

from . import explain
from .contracts import Strict
from .deck import Quantum
from .planner import PlanError
from .templates import COVERAGE, RECIPES

VERSION = "plan-v1"
VERSION_V2 = "plan-v2"
MAX_MESSAGES = 24
MAX_MESSAGE_CHARS = 60000


class PlanMessage(Strict):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=30000)


class PlanPayload(Strict):
    """The complete, reviewable proposal returned by the model.

    ``options`` is deliberately only constrained by the shared Quantum model at
    validation time.  That makes every manual task parameter available to the
    model without duplicating a second, incomplete whitelist here.
    """

    version: Literal["plan-v1"]
    label: str = Field(min_length=1, max_length=120)
    summary: str = Field(min_length=1, max_length=2000)
    checks: list[str] = Field(default_factory=list, max_length=12)
    options: dict[str, Any]
    conformers: int = Field(default=1, ge=1, le=24)
    follow_basis: str | None = None
    parallel: int = Field(default=1, ge=1, le=8)


class ReadyReply(Strict):
    status: Literal["ready"]
    plan: PlanPayload


class PlanVariant(Strict):
    """One independent parameter set inside a free-form plan-v2 batch."""

    name: str = Field(default="", max_length=40)
    options: dict[str, Any]
    conformers: int = Field(default=1, ge=1, le=24)
    follow_basis: str | None = None


class PlanPayloadV2(Strict):
    """A plan that can vary every Quantum option between variants."""

    version: Literal["plan-v2"]
    label: str = Field(min_length=1, max_length=120)
    summary: str = Field(min_length=1, max_length=2000)
    checks: list[str] = Field(default_factory=list, max_length=12)
    variants: list[PlanVariant] = Field(min_length=1, max_length=24)
    parallel: int = Field(default=1, ge=1, le=8)


class ReadyReplyV2(Strict):
    status: Literal["ready"]
    plan: PlanPayloadV2


class NeedsInputReply(Strict):
    status: Literal["needs_input"]
    question: str = Field(min_length=1, max_length=2000)


def _literals(annotation: Any) -> list[str]:
    """Return string members of a Literal, including inside an Optional union."""
    if get_origin(annotation) is Literal:
        return [str(value) for value in get_args(annotation)]
    values: list[str] = []
    for part in get_args(annotation):
        if get_origin(part) is Literal:
            values += [str(value) for value in get_args(part)]
        elif isinstance(part, str):
            values.append(part)
    return values


def _bounds(name: str) -> dict[str, int]:
    field = Quantum.model_fields[name]
    result: dict[str, int] = {}
    for item in field.metadata:
        if hasattr(item, "ge"):
            result["minimum"] = int(item.ge)
        if hasattr(item, "le"):
            result["maximum"] = int(item.le)
    if isinstance(field.default, int):
        result["default"] = field.default
    return result


def structure_context(model: dict, kind: str) -> dict:
    """Minimum confirmed-structure facts for the model.  No coordinates or SMILES."""
    atoms = model.get("atoms") or []
    counts = Counter(str(atom.get("element")) for atom in atoms)
    stereocenters = sum(1 for atom in atoms if atom.get("stereo"))
    double_bond_stereo = sum(1 for bond in model.get("bonds", []) if bond.get("stereo"))
    return {
        "ref": str(model.get("source_sha256", ""))[:16],
        "source_kind": kind,
        "formula": model.get("formula"),
        "charge": model.get("charge"),
        "atom_count": len(atoms),
        "heavy_atom_count": sum(1 for atom in atoms if atom.get("element") != "H"),
        "element_counts": dict(sorted(counts.items())),
        "stereocenters": stereocenters,
        "double_bond_stereo": double_bond_stereo,
        "origin": model.get("origin"),
        "warnings": list(model.get("warnings") or []),
    }


def capabilities(model: dict, kind: str) -> dict:
    """The full task-parameter interface visible to the planner model."""
    field_names = [name for name in Quantum.model_fields if name not in {"atoms", "version"}]
    defaults = {}
    for name in field_names:
        default = Quantum.model_fields[name].default
        if type(default).__name__ != "PydanticUndefinedType":
            defaults[name] = default
    task_names = _literals(Quantum.model_fields["task"].annotation)
    basis_names = _literals(Quantum.model_fields["basis"].annotation)
    return {
        "version": VERSION_V2,
        "legacy_version": VERSION,
        "structure": structure_context(model, kind),
        "quantum_options": {
            "task": {
                "values": task_names,
                "descriptions": {k: v[0] for k, v in RECIPES.items()},
            },
            "method": {"values": _literals(Quantum.model_fields["method"].annotation)},
            "basis": {"values": basis_names, "element_coverage": COVERAGE},
            "final_basis": {"values": basis_names, "null": "no refinement"},
            "solvent": {
                "values": _literals(Quantum.model_fields["solvent"].annotation),
                "null": "gas phase",
            },
            "charge": {**_bounds("charge"), "must_equal_structure_charge": model.get("charge")},
            "multiplicity": {
                **_bounds("multiplicity"),
                "allowed_here": [1],
                "note": "the graph-structure entry only supports closed-shell singlets",
            },
            "cores": _bounds("cores"),
            "memory_gb": _bounds("memory_gb"),
            "npa": {"type": "boolean", "default": False},
            "cubes": {"values": _literals(Quantum.model_fields["cubes"].annotation)},
        },
        "batch_options": {
            "conformers": {"minimum": 1, "maximum": 24, "default": 4},
            "follow_basis": {
                "values": basis_names,
                "null": "no extra single point",
                "note": "adds one geometry-derived SP per conformer at this basis",
            },
            "parallel": {"minimum": 1, "maximum": 8, "default": 1},
            "label": {"max_length": 120},
            "conformer_seed": 1729,
            "max_jobs": "computed: number of generated conformers plus follow-up SP steps",
        },
        "plan_v2": {
            "top_level_fields": [
                "version",
                "label",
                "summary",
                "checks",
                "variants",
                "parallel",
            ],
            "variant_fields": ["name", "options", "conformers", "follow_basis"],
            "variants": {"minimum": 1, "maximum": 24},
            "total_steps": {
                "maximum": 100,
                "formula": "sum(conformers * (1 + (follow_basis is not null)))",
            },
            "variation": "each variant.options is an independent full quantum_options object; every field may differ",
        },
        "defaults": defaults,
        "constraints": [
            "Use only fields in quantum_options inside plan.options (plan-v1) or each variant.options (plan-v2); never atoms or version.",
            "Every variant is free to use a different task/method/basis/solvent/resources; no shared-setting restriction.",
            "charge must equal structure.charge; multiplicity must be 1 for this graph entry.",
            "ts, irc-forward and irc-reverse require a reviewed XYZ and are rejected on this entry.",
            "final_basis is required exactly for task=refine and must differ from basis.",
            "td currently exposes exactly ten singlet excitation states.",
            "Every generated step is fixed gaussian-v1; no arbitrary route, command, path or filename.",
            "The planner cannot submit, cancel, raise a budget or change confirmed structure.",
        ],
    }


_INSTRUCTIONS = "\n".join(  # noqa: FLY002 - one rule per line keeps the prompt reviewable
    [
        (
            "你是 MolRelay 的量子化学研究规划助手。用户已在 ChemDraw 中确认一个分子结构，"
            "并用自然语言描述研究目标。你只负责选择计算参数和说明理由；本地确定性程序会校验"
            "并生成 Gaussian 输入和批次预览。"
        ),
        "必须遵守：",
        (
            "1. 使用 <capabilities> 中 quantum_options 的全部字段、允许值与范围；不要编造"
            "未提供的字段。现在每个 variant 的 options 都可以独立选择全部参数（task、"
            "method、basis、final_basis、solvent、charge、multiplicity、cores、memory_gb、"
            "npa、cubes）；不同 variant 可以自由使用不同的溶剂、基组、方法或任务类型。"
            "不要再假设所有构象必须共享同一组参数。"
        ),
        (
            "2. 结构由用户确认，不可改写。不得输出或猜测原子坐标、SMILES、键级、立体化学、"
            "文件路径、输出文件名、可执行文件、任意 Gaussian route 或命令。"
        ),
        (
            "3. 该入口从图结构生成候选构象，只支持闭壳层单重态 (multiplicity=1)，"
            "charge 必须等于 structure.charge（若省略将按结构电荷填入）。task 为 ts、"
            "irc-forward 或 irc-reverse 时本地校验会拒绝。"
        ),
        "4. 目标明确且参数齐全时，只输出一个 JSON 代码块，使用 plan-v2：",
        (
            '{"status":"ready","plan":{"version":"plan-v2","label":"简短批次名",'
            '"summary":"给用户看的 2–4 句计划说明","checks":["提交前应确认的科学限制"],'
            '"variants":['
            '{"name":"水相 B3LYP","options":{"task":"optfreq","method":"B3LYP",'
            '"basis":"6-31G(d)","solvent":"Water"},"conformers":4,'
            '"follow_basis":"Def2TZVP"},'
            '{"name":"乙腈 wB97XD","options":{"task":"optfreq","method":"wB97XD",'
            '"basis":"6-31G(d)","solvent":"Acetonitrile"},"conformers":4,'
            '"follow_basis":null}'
            '],"parallel":2}}'
        ),
        (
            "5. 若信息不足或目标无法用这些字段表达，只输出："
            '{"status":"needs_input","question":"最少的必要问题"}。不要瞎猜。'
        ),
        (
            "6. plan-v2 顶层只能有 version、label、summary、checks、variants、parallel。"
            "每个 variant 只能有 name（可选，≤40 字）、options、conformers（1–24）、"
            "follow_basis；options 只放 quantum_options 字段。未给出的字段使用 defaults。"
        ),
        (
            "7. 每个 variant 生成 conformers 个候选构象；follow_basis 非空时每个候选再生成"
            "一个 geometry-derived SP，所以每个 variant 的步数为 conformers × (follow_basis "
            "非空 ? 2 : 1)。全部 variant 合计最多 100 步，超过会被拒绝。variants 最多 24 项。"
        ),
        (
            "8. summary 用简体中文；checks 写 1–4 条科学限制（如非全局最低点、优化后需核对"
            "频率或收敛）。不要编造数值结果。"
        ),
        "9. 只返回这一个 JSON 代码块。不要 Markdown 标题，不要额外文字。",
    ]
)


def build_messages(
    model: dict, kind: str, messages: list[dict[str, str]]
) -> list[dict[str, str]]:
    caps = capabilities(model, kind)
    evidence = json.dumps(caps, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    system = _INSTRUCTIONS + "\n\n<capabilities>\n" + evidence + "\n</capabilities>"
    return [{"role": "system", "content": system}, *messages]


def validate_messages(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list) or not raw:
        raise PlanError("请先输入研究目标。")
    if len(raw) > MAX_MESSAGES:
        raise PlanError("对话过长，请开始新对话。")
    try:
        rows = TypeAdapter(list[PlanMessage]).validate_python(raw)
    except ValidationError as exc:
        raise PlanError("对话格式无效。") from exc
    if sum(len(row.content) for row in rows) > MAX_MESSAGE_CHARS:
        raise PlanError("对话过长，请开始新对话。")
    if rows[-1].role != "user":
        raise PlanError("请先输入研究目标。")
    return [row.model_dump() for row in rows]


def _json_candidates(text: str) -> list[str]:
    candidates = [
        match.group(1).strip()
        for match in re.finditer(r"```(?:json)?\s*([\s\S]*?)```", text or "", re.IGNORECASE)
    ]
    stripped = (text or "").strip()
    if stripped.startswith("{"):
        candidates.append(stripped)
    first, last = stripped.find("{"), stripped.rfind("}")
    if 0 <= first < last:
        candidates.append(stripped[first : last + 1])
    return candidates


def parse_reply(text: str) -> ReadyReply | ReadyReplyV2 | NeedsInputReply:
    """Parse the model's single JSON block without trusting its prose."""
    for candidate in reversed(_json_candidates(text)):
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        status = data.get("status")
        try:
            if status == "needs_input":
                return TypeAdapter(NeedsInputReply).validate_python(data)
            if status == "ready":
                plan = data.get("plan")
                if isinstance(plan, dict) and plan.get("version") == "plan-v2":
                    return TypeAdapter(ReadyReplyV2).validate_python(data)
                return TypeAdapter(ReadyReply).validate_python(data)
        except ValidationError as exc:
            raise PlanError("模型返回的 plan-v1 字段无效：" + _error_summary(exc)) from exc
    raise PlanError("模型没有返回可解析的 plan-v1 JSON 方案。")


def _error_summary(error: ValidationError) -> str:
    parts = []
    for detail in error.errors()[:4]:
        location = ".".join(str(item) for item in detail.get("loc", ()))
        message = str(detail.get("msg", "invalid"))
        parts.append(f"{location or 'plan'} {message}")
    return "；".join(parts)[:1200]


def validate_preview(
    model: dict, kind: str, source_text: str, plan: PlanPayload | PlanPayloadV2
) -> dict:
    """Run the strict deterministic path and return the exact batch preview."""
    from .operator_ui import BatchDraft, batch_preview

    if isinstance(plan, PlanPayloadV2):
        return validate_variant_preview(model, kind, source_text, plan)
    allowed = set(Quantum.model_fields) - {"atoms", "version"}
    extra = sorted(set(plan.options) - allowed)
    if extra:
        raise PlanError("options 含不支持的字段：" + "、".join(extra))
    options = dict(plan.options)
    # The native editor fills this from the imported structure. Do the same
    # only when omitted; an explicitly conflicting charge still fails closed.
    options.setdefault("charge", model.get("charge", 0))
    try:
        draft = BatchDraft.model_validate(
            {
                "kind": kind,
                "text": source_text,
                "options": options,
                "conformers": plan.conformers,
                "embed": False,
                "records": None,
                "follow_basis": plan.follow_basis,
                "parallel": plan.parallel,
                "label": plan.label,
            }
        )
        preview = batch_preview(draft)
    except ValidationError as exc:
        raise PlanError("方案参数未通过本地校验：" + _error_summary(exc)) from exc
    except PlanError:
        raise
    except (ValueError, TypeError, KeyError) as exc:
        raise PlanError("方案参数未通过本地校验：" + str(exc)[:600]) from exc
    preview["draft"] = draft.model_dump(exclude={"text"})
    return preview


def validate_variant_preview(
    model: dict, kind: str, source_text: str, plan: PlanPayloadV2
) -> dict:
    """Build a free-form plan-v2 batch: every variant has independent options."""
    from .batchcli import batch_summary, build_batch, conformers_from_model
    from .batches import Batch, Budget
    from .deck import deck
    from .templates import qualified_recipe

    allowed = set(Quantum.model_fields) - {"atoms", "version"}
    estimated = sum(
        variant.conformers * (2 if variant.follow_basis else 1) for variant in plan.variants
    )
    if estimated > 100:
        raise PlanError(
            f"方案合计最多 100 步，这个方案会生成 {estimated} 步，请减少变体或构象数。"
        )
    steps = []
    for index, variant in enumerate(plan.variants, 1):
        extra = sorted(set(variant.options) - allowed)
        if extra:
            raise PlanError("options 含不支持的字段：" + "、".join(extra))
        options = dict(variant.options)
        options.setdefault("charge", model.get("charge", 0))
        try:
            candidates = conformers_from_model(model, variant.conformers, 1729, options)
            prefixed = [(f"v{index}-{key}", job) for key, job in candidates]
            built = build_batch(
                prefixed,
                label=plan.label,
                max_parallel=plan.parallel,
                follow_basis=variant.follow_basis,
            )
        except ValidationError as exc:
            raise PlanError("方案参数未通过本地校验：" + _error_summary(exc)) from exc
        except PlanError:
            raise
        except (ValueError, TypeError, KeyError) as exc:
            raise PlanError("方案参数未通过本地校验：" + str(exc)[:600]) from exc
        steps.extend(built.steps)
    if len(steps) > 100:
        raise PlanError("方案合计最多 100 步，请减少变体或构象数。")
    try:
        batch = Batch(
            label=plan.label,
            budget=Budget(max_jobs=len(steps), max_parallel=plan.parallel),
            steps=steps,
        )
    except ValidationError as exc:
        raise PlanError("批次方案未通过本地校验：" + _error_summary(exc)) from exc
    rows = [
        {
            "key": step.key,
            "task": step.job.task,
            "method": step.job.method,
            "basis": step.job.basis,
            "final_basis": step.job.final_basis,
            "after": step.after,
            "geometry_from": step.geometry_from,
            "cubes": step.job.cubes,
            "atoms": len(step.job.atoms),
        }
        for step in batch.steps
    ]
    summary = {**batch_summary(batch), "preview": rows}
    return {
        "id": batch.id,
        "batch": batch.model_dump_json(),
        "summary": summary,
        "structure": model,
        "deck": deck(batch.steps[0].job),
        "template": qualified_recipe(batch.steps[0].job),
    }


def _save_plan(record: dict) -> Path:
    base = explain.store_dir() / "plans"
    base.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = base / (stamp + "-" + record.get("prompt_sha256", "")[:12])
    counter = 1
    while True:
        try:
            target.mkdir()
            break
        except FileExistsError:
            counter += 1
            target = base / (stamp + "-" + record.get("prompt_sha256", "")[:12] + f"-{counter}")
    path = target / "plan.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def answer_plan(
    *,
    model: dict,
    kind: str,
    source_text: str,
    messages: list[dict[str, str]],
    settings: dict[str, str],
    api_key: str,
    on_delta: Callable[[str, str], None] | None = None,
) -> dict:
    """Stream a plan from the configured LLM, validate it and preview the batch."""
    built = build_messages(model, kind, messages)
    started = time.perf_counter()
    reply = explain.chat_completion_stream(
        built,
        endpoint=settings["endpoint"],
        model=settings["model"],
        api_key=api_key,
        on_delta=on_delta or (lambda *_: None),
    )
    result: dict[str, Any] = {
        "reply": reply["text"],
        "reasoning_text": reply.get("reasoning_text") or "",
        "model": reply.get("model") or settings["model"],
        "usage": reply.get("usage"),
        "finish_reason": reply.get("finish_reason"),
        "elapsed_seconds": round(time.perf_counter() - started, 2),
        "prompt_sha256": hashlib.sha256(
            json.dumps(built, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest(),
        "context_sha256": hashlib.sha256(
            json.dumps(capabilities(model, kind), ensure_ascii=False, sort_keys=True).encode(
                "utf-8"
            )
        ).hexdigest(),
    }
    try:
        parsed = parse_reply(reply["text"])
    except PlanError as exc:
        result.update({"kind": "invalid", "error": str(exc)})
    else:
        if isinstance(parsed, NeedsInputReply):
            result.update({"kind": "needs_input", "question": parsed.question})
        else:
            result["plan"] = parsed.plan.model_dump()
            try:
                result["preview"] = validate_preview(model, kind, source_text, parsed.plan)
                result["kind"] = "plan"
            except PlanError as exc:
                result.update({"kind": "invalid", "error": str(exc)})
    saved = _save_plan({**result, "messages": built})
    result["saved"] = str(saved)
    return result


__all__ = [
    "VERSION",
    "NeedsInputReply",
    "PlanMessage",
    "PlanPayload",
    "ReadyReply",
    "answer_plan",
    "build_messages",
    "capabilities",
    "parse_reply",
    "structure_context",
    "validate_messages",
    "validate_preview",
]
