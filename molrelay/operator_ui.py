"""Native panel actions. No remote shell or externally supplied Gaussian route."""

import json
import re
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Literal

from pydantic import Field, TypeAdapter, ValidationError

from .client import Client, Rejected, download_result
from .contracts import Id, Strict, Submission, digest
from .deck import Quantum, deck
from .planner import PlanError, interpret, lookup
from .structure import from_xyz_text
from .templates import catalog, preflight


class Draft(Strict):
    mode: Literal["text", "cas", "smiles", "xyz", "mol", "cdxml"]
    use_3d: bool = False
    selection: list[int] = Field(default_factory=list, max_length=2)
    text: str = Field(min_length=1, max_length=262144)
    options: dict | None = None


def preview(draft: Draft, catalog: Path) -> dict:
    text = draft.text.strip()
    if draft.mode in ("text", "cas", "smiles") and len(text) > 500:
        raise PlanError("描述过长，请简化计算要求。")
    identity = "XYZ · Å"
    inferred: dict = {}
    if draft.mode in ("text", "cas"):
        if draft.mode == "text":
            cas, inferred = interpret(text)
        else:
            cas = re.sub(r"^cas(?:号|rn)?\s*[:：]?\s*", "", text, flags=re.IGNORECASE)
        text, identity = lookup(cas, catalog)
    elif draft.mode == "smiles":
        identity = "SMILES · " + text
    options = inferred if draft.options is None else draft.options
    if options.keys() - (Quantum.model_fields.keys() - {"atoms", "version"}):
        raise PlanError("计算参数不受支持。")
    model = None
    try:
        if draft.mode == "xyz":
            job = from_xyz_text(text, options)
        else:
            from .drawing import drawing, to_job

            kind = draft.mode if draft.mode in ("mol", "cdxml") else "smiles"
            model = drawing(kind, draft.text if kind != "smiles" else text, draft.use_3d)
            if kind != "smiles":
                identity = model["format"] + " · " + model["formula"]
                options = {"charge": model["charge"], **options}
            job = to_job(model, options)
        if draft.selection:
            if not model or not all(1 <= i <= len(job.atoms) for i in draft.selection):
                raise PlanError("选中的原子不存在。")
            if len(draft.selection) == 2 and not any(
                {b["a"], b["b"]} == set(draft.selection) for b in model["bonds"]
            ):
                raise PlanError("选中的键不存在。")
            model["selection"] = draft.selection
        template = preflight(job, draft.mode)
    except PlanError:
        raise
    except ValidationError as exc:
        raise PlanError(
            "请检查电子数与自旋、基组、资源范围和原子坐标。每个任务最多 250 个原子。"
        ) from exc
    except (ValueError, RuntimeError) as exc:
        raise PlanError("请使用单帧 XYZ 文件，保留原子数和第二行注释。") from exc
    body = Submission(job=job)
    return {
        "id": body.id,
        "identity": identity,
        "structure": model,
        "template": template,
        "options": job.model_dump(exclude={"version", "atoms"}),
        "deck": deck(job),
        "atoms": len(job.atoms),
        # Preserve float precision across the native bridge.
        "submission": body.model_dump_json(),
    }


def submit(api: Client, body: Submission) -> dict:
    if not isinstance(body.job, Quantum):
        raise PlanError("仅支持 Gaussian 计算。")
    reply = api.request("/jobs", body)
    if (
        not isinstance(reply, dict)
        or reply.get("id") != body.id
        or reply.get("state") not in {"queued", "running", "succeeded", "failed", "cancelled"}
        or Quantum.model_validate(reply.get("job")) != body.job
    ):
        raise ValueError("Unexpected submission response")
    return {"id": body.id, "state": reply["state"]}


def record_preview(body: Submission, receipt: dict, path: Path):
    if (
        not isinstance(body.job, Quantum)
        or receipt["id"] != body.id
        or receipt["deck_sha256"] != digest(deck(body.job))
    ):
        raise PlanError("预览不匹配，请重新预览。")
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    dest = path / (body.id + ".json")
    if dest.exists():
        if json.loads(dest.read_bytes()) != receipt:
            raise PlanError("任务 ID 已绑定其他预览。")
        return
    with tempfile.NamedTemporaryFile(dir=path, delete=False) as tmp:
        tmp.write(json.dumps(receipt, allow_nan=False).encode())
    Path(tmp.name).replace(dest)


def compact(review: dict) -> dict:
    # Keep all raw arrays on disk. Bound the native response independently.
    copied = {
        k: review[k] for k in ("revision", "status", "worker_status", "parser", "template")
    }
    copied["issues"] = review["issues"][:40]
    copied["sections"] = []
    for s in review["sections"][:12]:
        row = {
            k: s.get(k)
            for k in (
                "step",
                "termination",
                "basis",
                "charge",
                "multiplicity",
                "temperature_K",
                "pressure_atm",
                "scf_method",
                "imaginary_modes",
                "zpe_hartree",
                "enthalpy_hartree",
                "gibbs_hartree",
                "optimization_completed",
                "dipole_debye",
                "alpha_frontier",
                "beta_frontier",
                "polarizability_bohr3",
                "issues",
            )
        }
        row["scf_hartree"] = s["scf_hartree"][-1] if s["scf_hartree"] else None
        row["route"] = s.get("route", "")[:400]
        for k in (
            "frequencies_cm_inverse",
            "ir_km_mol",
            "mulliken_e",
            "npa_e",
            "geometry_atomic_number_angstrom",
            "excitations",
        ):
            row[k] = s[k][:750]
        copied["sections"].append(row)
    return copied


def download(
    api: Client,
    job_id: str,
    folder: Path,
    receipts: Path | None = None,
    attempt: str | None = None,
) -> dict:
    job_id = TypeAdapter(Id).validate_python(job_id)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".molrelay-") as staging:
        work = Path(staging) / "result"
        receipt_path = receipts / (job_id + ".json") if receipts else None
        receipt = (
            json.loads(receipt_path.read_bytes())
            if receipt_path and receipt_path.is_file()
            else None
        )
        if attempt is not None:
            TypeAdapter(Id).validate_python(attempt)
        result = download_result(api, job_id, work, receipt, attempt)
        response = (
            {
                "review": compact(result),
                "attempt": attempt,
                "structure": receipt.get("structure") if receipt else None,
            }
            if result
            else {}
        )
        dest = folder / f"MolRelay-{job_id}"
        if dest.exists():
            dest = folder / f"MolRelay-{job_id}-{Path(staging).name[-8:]}"
        if dest.exists():
            raise FileExistsError
        work.rename(dest)
        return {"saved": str(dest), **response}


def handle(request: dict, resources: Path) -> dict:
    action = request["action"]
    try:
        if action == "catalog":
            return catalog()
        if action == "structure":
            from .drawing import drawing

            draft = Draft.model_validate(request["draft"])
            return {"structure": drawing(draft.mode, draft.text, draft.use_3d)}
        if action == "preview":
            data = preview(Draft.model_validate(request["draft"]), resources / "catalog.sqlite")
            receipt = {
                k: data[k] for k in ("id", "structure", "template", "options", "identity")
            }
            receipt["deck_sha256"] = digest(data["deck"])
            data["receipt"] = json.dumps(receipt)
            return data
        origin = (resources / "controller.txt").read_text(encoding="ascii").strip()
        if not re.fullmatch(r"https://[a-zA-Z0-9.-]+\.ts\.net:8443", origin):
            raise PlanError("未配置受信任的控制端地址。")
        api = Client(origin, request["passphrase"])
        receipts = Path.home() / "Library/Application Support/MolRelay/previews"
        if action == "submit":
            submission = Submission.model_validate_json(request["submission"])
            if "receipt" in request:
                record_preview(submission, json.loads(request["receipt"]), receipts)
            return submit(api, submission)
        if action == "download":
            return download(
                api, request["id"], Path(request["folder"]), receipts, request.get("attempt")
            )
        raise PlanError("不支持该操作。")
    except PlanError as exc:
        return {"error": str(exc)}
    except Rejected as exc:
        if exc.status == 401:
            return {"error": "Operator 口令不正确，请重新输入。"}
        return {"error": f"控制端拒绝了请求（HTTP {exc.status}），请刷新并核对任务状态。"}
    except (ValueError, KeyError, OSError, TypeError, sqlite3.Error):
        if action == "submit":
            return {"error": "未收到可靠回执。请核对队列，原样重试将沿用同一任务 ID。"}
        if action == "download":
            return {"error": "下载或文件校验失败。请检查网络、保存权限和可用空间后重试。"}
        return {"error": "无法生成预览，请检查输入和本机结构库。"}


def main(resources: Path):
    request = json.load(sys.stdin)
    print(json.dumps(handle(request, resources), allow_nan=False))
