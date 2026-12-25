"""Native panel actions. No remote shell or externally supplied Gaussian route."""

import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import Field, TypeAdapter, ValidationError

from .client import Client, Rejected, download_result
from .contracts import Id, Recovery, RecoveryAll, Strict, Submission, digest
from .deck import Quantum, deck
from .planner import PlanError, interpret, lookup
from .structure import from_xyz_text
from .templates import catalog, preflight, qualified_recipe


class Draft(Strict):
    mode: Literal["text", "cas", "smiles", "xyz", "mol", "cdxml"]
    use_3d: bool = False
    selection: list[int] = Field(default_factory=list, max_length=2)
    text: str = Field(min_length=1, max_length=262144)
    options: dict | None = None


class BatchDraft(Strict):
    kind: Literal["sdf", "smiles", "cdxml", "mol"]
    text: str = Field(min_length=1, max_length=4_194_304)
    records: str | None = Field(default=None, max_length=200)
    conformers: int = Field(default=4, ge=1, le=24)
    embed: bool = False
    options: dict = Field(default_factory=dict)
    follow_basis: str | None = None
    parallel: int = Field(default=1, ge=1, le=8)
    label: str = Field(default="", max_length=120)


def batch_preview(draft: BatchDraft) -> dict:
    """Build an operator-reviewed batch-v1 document without contacting the controller."""
    from .batchcli import (
        BATCH_JSON_LIMIT,
        batch_summary,
        build_batch,
        conformers_from_model,
        from_sdf_text,
    )

    if draft.options.keys() - (Quantum.model_fields.keys() - {"atoms", "version"}):
        raise PlanError("计算参数不受支持。")
    options = dict(draft.options)
    structure = None
    if draft.kind == "sdf":
        candidates = from_sdf_text(draft.text, draft.records, draft.embed, options)
        label = draft.label or "SDF 批次"
    else:
        from .drawing import drawing

        text = draft.text.strip() if draft.kind == "smiles" else draft.text
        structure = drawing(draft.kind, text)
        candidates = conformers_from_model(structure, draft.conformers, 1729, options)
        label = draft.label or ("CDXML 多构象批次" if draft.kind != "smiles" else "多构象批次")
    batch = build_batch(
        candidates,
        label=label,
        max_parallel=draft.parallel,
        follow_basis=draft.follow_basis,
    )
    body = batch.model_dump_json()
    if len(body.encode()) > BATCH_JSON_LIMIT:
        raise PlanError("批次过大，超过控制端请求上限；请减少记录或构象数。")
    preview = [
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
    return {
        "id": batch.id,
        "batch": body,
        "summary": {**batch_summary(batch), "preview": preview},
        "structure": structure,
        "deck": deck(batch.steps[0].job),
        "template": qualified_recipe(batch.steps[0].job),
    }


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


def recover(api: Client, job_id: str, label: str = "") -> dict:
    """Fail an unfinished job and atomically queue the same work again.

    A batch step is replaced by a one-step batch with the same project label;
    standalone jobs stay standalone.  The controller derives deterministic new
    ids, so retrying an ambiguous recovery request returns the same task.
    """
    job_id = TypeAdapter(Id).validate_python(job_id)
    try:
        reply = api.request(f"/jobs/{job_id}/recover", Recovery(label=label.strip()[:120]))
    except Rejected as exc:
        if exc.status == 409:
            raise PlanError("该任务已完成或无法恢复。") from exc
        raise
    if (
        not isinstance(reply, dict)
        or not isinstance(reply.get("id"), str)
        or TypeAdapter(Id).validate_python(reply["id"]) != reply["id"]
    ):
        raise ValueError("Unexpected recovery response")
    return {
        "id": reply["id"],
        "old": job_id,
        "state": reply.get("state"),
        "batch": reply.get("batch"),
    }


_WIN01 = "win01"
_WORKER_TASK = "MolRelay Gaussian Worker"
_WINDOWS_START_TASK = 'import json, subprocess\ntry:\n    done = subprocess.run(\n        ["powershell.exe", "-NoProfile", "-Command",\n         "Start-ScheduledTask -TaskName \'MolRelay Gaussian Worker\' -ErrorAction Stop"],\n        capture_output=True, timeout=30)\n    print(json.dumps({"returncode": done.returncode, "stderr": done.stderr.decode("utf-8", "replace")[-300:]}))\nexcept Exception as exc:\n    print(json.dumps({"returncode": -1, "stderr": str(exc)}))'


def _start_windows_worker() -> tuple[bool, str]:
    """Run the fixed MolRelay logon task through the existing win SSH alias."""
    program = r"D:\MolRelay\.venv\Scripts\python.exe -IB -"
    try:
        done = subprocess.run(
            [
                "/usr/bin/ssh",
                "-T",
                "-oBatchMode=yes",
                "-oStrictHostKeyChecking=yes",
                "-oClearAllForwardings=yes",
                "-oConnectTimeout=8",
                "win",
                program,
            ],
            input=_WINDOWS_START_TASK.encode("ascii"),
            capture_output=True,
            check=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)[:200]
    try:
        record = json.loads(done.stdout.decode().strip().splitlines()[-1])
    except (ValueError, IndexError):
        return False, done.stderr.decode("utf-8", "replace")[-200:]
    return record.get("returncode") == 0, str(record.get("stderr") or "")[:200]


def _worker_state(api: Client) -> str:
    """Check win01 heartbeat, starting the logon task only if it has gone stale."""
    nodes = api.request("/nodes")
    node = next(
        (item for item in nodes if isinstance(item, dict) and item.get("name") == _WIN01),
        None,
    )
    if node is not None and time.time() - node.get("last_seen", 0) <= 60:
        return "online"
    started, _detail = _start_windows_worker()
    if not started:
        return "error"
    deadline = time.time() + 20
    while time.time() < deadline:
        time.sleep(1)
        nodes = api.request("/nodes")
        node = next(
            (item for item in nodes if isinstance(item, dict) and item.get("name") == _WIN01),
            None,
        )
        if node is not None and time.time() - node.get("last_seen", 0) <= 60:
            return "started"
    return "timeout"


def recover_all(api: Client, labels: dict | None = None) -> dict:
    """One-click outage recovery: recover interrupted jobs, ensure win01 runs."""
    clean = {}
    for key, value in (labels or {}).items():
        if (
            isinstance(key, str)
            and len(key) == 32
            and all(c in "0123456789abcdef" for c in key)
            and isinstance(value, str)
        ):
            clean[key] = value[:120]
    reply = api.request("/recover-all", RecoveryAll(labels=clean))
    if not isinstance(reply, dict) or not isinstance(reply.get("recovered"), list):
        raise TypeError("Unexpected recovery response")
    recovered = reply["recovered"]
    try:
        worker = _worker_state(api)
    except OSError:
        worker = "error"
    return {"count": len(recovered), "recovered": recovered, "worker": worker}


_CLEAN_WINDOWS_ATTEMPT = """
import json, os, shutil, time
from pathlib import Path

JOB = None
root = Path(os.environ["LOCALAPPDATA"]) / "MolRelay" / "worker"
import psutil


def processes_in(folder):
    target = os.path.normcase(os.path.abspath(str(folder)))
    found = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            cwd = proc.cwd()
        except Exception:
            continue
        if os.path.normcase(os.path.abspath(cwd)) == target:
            found.append(proc)
    return found


def kill_tree(proc):
    try:
        children = proc.children(recursive=True)
        procs = [proc] + children
        for item in procs:
            try:
                item.terminate()
            except Exception:
                pass
        gone, alive = psutil.wait_procs(procs, timeout=1.0)
        for item in alive:
            try:
                item.kill()
            except Exception:
                pass
        return proc.pid
    except Exception:
        return None


def main():
    attempts = []
    for ticket in root.glob("*/*/ticket.json"):
        try:
            if json.loads(ticket.read_text(encoding="utf-8")).get("id") == JOB:
                attempts.append(ticket.parent)
        except Exception:
            pass
    deadline = time.time() + 10
    while time.time() < deadline:
        if not any(processes_in(a / "run") for a in attempts):
            break
        time.sleep(0.5)
    killed = []
    for attempt in attempts:
        for proc in processes_in(attempt / "run"):
            pid = kill_tree(proc)
            if pid is not None:
                killed.append(pid)
    if attempts:
        time.sleep(0.5)
        for attempt in attempts:
            for proc in processes_in(attempt / "run"):
                pid = kill_tree(proc)
                if pid is not None:
                    killed.append(pid)
    errors = []
    removed = 0
    for attempt in attempts:
        last = ""
        for _ in range(10):
            try:
                shutil.rmtree(attempt)
                removed += 1
                break
            except Exception as exc:
                last = str(exc)
                time.sleep(0.2)
        else:
            errors.append(last)
    pending = 0
    if attempts:
        names = {a.name for a in attempts}
        p = root / "pending.json"
        if p.is_file():
            try:
                if json.loads(p.read_text(encoding="utf-8")).get("attempt") in names:
                    p.unlink()
                    pending = 1
            except Exception as exc:
                errors.append(str(exc))
    print(json.dumps({"attempts": len(attempts), "removed": removed,
                      "killed": killed, "pending": pending, "errors": errors}))


try:
    main()
except Exception as exc:
    print(json.dumps({"attempts": 0, "removed": 0, "killed": [], "pending": 0,
                      "errors": [str(exc)]}))
"""


def _windows_cleanup(job_id: str) -> dict:
    """Remove matching win01 attempts/processes after controller cancellation."""
    source = _CLEAN_WINDOWS_ATTEMPT.replace("JOB = None", "JOB = " + json.dumps(job_id))
    program = r"D:\MolRelay\.venv\Scripts\python.exe -IB -"
    try:
        done = subprocess.run(
            [
                "/usr/bin/ssh",
                "-T",
                "-oBatchMode=yes",
                "-oStrictHostKeyChecking=yes",
                "-oClearAllForwardings=yes",
                "-oConnectTimeout=8",
                "win",
                program,
            ],
            input=source.encode("ascii"),
            capture_output=True,
            check=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "ok": False,
            "attempts": 0,
            "removed": 0,
            "killed": 0,
            "pending": 0,
            "errors": [str(exc)[:200]],
        }
    try:
        record = json.loads(done.stdout.decode().strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {
            "ok": False,
            "attempts": 0,
            "removed": 0,
            "killed": 0,
            "pending": 0,
            "errors": [done.stderr.decode("utf-8", "replace")[-200:]],
        }
    errors = [str(item) for item in (record.get("errors") or [])][:4]
    return {
        "ok": not errors,
        "attempts": int(record.get("attempts", 0)),
        "removed": int(record.get("removed", 0)),
        "killed": len(record.get("killed") or []),
        "pending": int(record.get("pending", 0)),
        "errors": errors,
    }


def cancel_job(api: Client, job_id: str) -> dict:
    """Cancel an unfinished job and remove its win01 attempt files/processes."""
    job_id = TypeAdapter(Id).validate_python(job_id)
    info = api.request(f"/jobs/{job_id}")
    state = info.get("state") if isinstance(info, dict) else None
    if state == "succeeded":
        raise PlanError("已完成的任务不能取消。")
    if state == "failed":
        raise PlanError("失败的任务不能取消。")
    reply = api.request(f"/jobs/{job_id}/cancel", Strict())
    cleanup = {"ok": True, "attempts": 0, "removed": 0, "killed": 0, "pending": 0, "errors": []}
    if isinstance(info, dict) and info.get("worker") == _WIN01:
        cleanup = _windows_cleanup(job_id)
    receipt = Path.home() / "Library/Application Support/MolRelay/previews" / (job_id + ".json")
    try:
        receipt.unlink()
    except OSError:
        pass
    return {"id": job_id, "state": reply.get("state"), "cleanup": cleanup}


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
    electronic = review.get("electronic")
    if isinstance(electronic, dict):
        copied["electronic"] = {
            "version": electronic.get("version"),
            "requested": electronic.get("requested"),
            "charge": electronic.get("charge"),
            "multiplicity": electronic.get("multiplicity"),
            "electron_count": electronic.get("electron_count"),
            "spin_channels": electronic.get("spin_channels"),
            "issues": list(electronic.get("issues") or [])[:40],
            "files": [
                {
                    "name": name,
                    **{
                        key: row.get(key)
                        for key in (
                            "role",
                            "kind",
                            "ok",
                            "grid",
                            "value_unit",
                            "integral_electrons",
                            "expected_electrons",
                            "integral_squared",
                            "orbital_number",
                            "bytes",
                        )
                    },
                }
                for name, row in (electronic.get("files") or {}).items()
            ],
        }
    return copied


def download(
    api: Client,
    job_id: str,
    folder: Path,
    receipts: Path | None = None,
    attempt: str | None = None,
    progress: Callable[[int, int, str], None] | None = None,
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
        result = download_result(api, job_id, work, receipt, attempt, progress)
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


def handle(
    request: dict, resources: Path, progress: Callable[[int, int, str], None] | None = None
) -> dict:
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
        if action == "batchPreview":
            return batch_preview(BatchDraft.model_validate(request["draft"]))
        origin = (resources / "controller.txt").read_text(encoding="ascii").strip()
        if not re.fullmatch(r"https://[a-zA-Z0-9.-]+\.ts\.net:8443", origin):
            raise PlanError("未配置受信任的控制端地址。")
        api = Client(origin, request["passphrase"])
        receipts = Path.home() / "Library/Application Support/MolRelay/previews"
        if action == "batchSubmit":
            from .batches import Batch

            try:
                batch = Batch.model_validate_json(request["batch"])
            except ValidationError as exc:
                raise PlanError("批次预览无效，请重新生成。") from exc
            if batch.id != request.get("id"):
                raise PlanError("批次预览不匹配，请重新生成。")
            reply = api.request("/batches", batch)
            return {"id": batch.id, "state": reply.get("state"), "counts": reply.get("counts")}
        if action == "submit":
            submission = Submission.model_validate_json(request["submission"])
            if "receipt" in request:
                record_preview(submission, json.loads(request["receipt"]), receipts)
            return submit(api, submission)
        if action == "recover":
            return recover(api, request["id"], request.get("label", ""))
        if action == "recoverAll":
            return recover_all(api, request.get("labels"))
        if action == "cancel":
            return cancel_job(api, request["id"])
        if action == "download":
            return download(
                api,
                request["id"],
                Path(request["folder"]),
                receipts,
                request.get("attempt"),
                progress,
            )
        raise PlanError("不支持该操作。")
    except PlanError as exc:
        return {"error": str(exc)}
    except Rejected as exc:
        if exc.status == 401:
            return {"error": "Operator 口令不正确，请重新输入。"}
        return {"error": f"控制端拒绝了请求（HTTP {exc.status}），请刷新并核对任务状态。"}
    except (ValueError, KeyError, OSError, TypeError, sqlite3.Error):
        if action == "batchSubmit":
            return {"error": "未收到可靠回执。请核对队列，原样重试将沿用同一批次 ID。"}
        if action == "submit":
            return {"error": "未收到可靠回执。请核对队列，原样重试将沿用同一任务 ID。"}
        if action == "download":
            return {"error": "下载或文件校验失败。请检查网络、保存权限和可用空间后重试。"}
        if action == "recover":
            return {"error": "未收到可靠回执。原样重试会沿用同一个恢复结果。"}
        if action == "recoverAll":
            return {"error": "一键恢复未完成。请刷新队列后重试。"}
        if action == "cancel":
            return {"error": "取消任务未确认，请刷新队列核对。"}
        return {"error": "无法生成预览，请检查输入和本机结构库。"}


def main(resources: Path):
    request = json.load(sys.stdin)
    progress = None
    if request.get("progress"):

        def report(done: int, total: int, name: str) -> None:
            payload = {"progress": {"done": done, "total": total, "file": name}}
            print(json.dumps(payload, allow_nan=False), flush=True)

        progress = report
    print(json.dumps(handle(request, resources, progress), allow_nan=False))
