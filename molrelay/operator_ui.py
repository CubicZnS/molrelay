"""Native panel actions. No remote shell or externally supplied Gaussian route."""

import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import Field, TypeAdapter, ValidationError

from . import (
    discussion,
    evidence_files,
    explain,
    local_results,
    log_tools,
    research_artifacts,
    research_ops,
    research_report,
    research_state,
)
from .client import Client, Rejected, download_result
from .contracts import WINDOWS_SLOTS, Id, Recovery, RecoveryAll, Strict, Submission, digest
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


class LLMConfig(Strict):
    endpoint: str = Field(min_length=1, max_length=300)
    model: str = Field(min_length=1, max_length=120)
    api_key: str = Field(default="", max_length=512)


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
    """Remove matching Windows attempts/processes after controller cancellation."""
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
    """Cancel an unfinished job and remove its Windows attempt files/processes."""
    job_id = TypeAdapter(Id).validate_python(job_id)
    info = api.request(f"/jobs/{job_id}")
    state = info.get("state") if isinstance(info, dict) else None
    if state == "succeeded":
        raise PlanError("已完成的任务不能取消。")
    if state == "failed":
        raise PlanError("失败的任务不能取消。")
    reply = api.request(f"/jobs/{job_id}/cancel", Strict())
    cleanup = {"ok": True, "attempts": 0, "removed": 0, "killed": 0, "pending": 0, "errors": []}
    if reply.get("worker") in WINDOWS_SLOTS:
        cleanup = _windows_cleanup(job_id)
    receipt = Path.home() / "Library/Application Support/MolRelay/previews" / (job_id + ".json")
    try:
        receipt.unlink()
    except OSError:
        pass
    return {"id": job_id, "state": reply.get("state"), "cleanup": cleanup}


def cancel_batch(api: Client, batch_id: str) -> dict:
    """Cancel every unfinished step of one batch, then clean the cancelled Windows attempts."""
    batch_id = TypeAdapter(Id).validate_python(batch_id)
    view = api.request(f"/batches/{batch_id}")
    if not isinstance(view, dict) or not isinstance(view.get("steps"), list):
        raise PlanError("控制端没有返回该批次的步骤。")
    active = [
        step
        for step in view["steps"]
        if isinstance(step, dict) and step.get("state") in ("waiting", "queued", "running")
    ]
    if not active:
        raise PlanError("这个批次没有未完成的步骤可停止。")
    reply = api.request(f"/batches/{batch_id}/cancel", Strict())
    cleanup: dict[str, Any] = {
        "ok": True,
        "attempts": 0,
        "removed": 0,
        "killed": 0,
        "pending": 0,
        "errors": [],
    }
    # Use the cancellation transaction's owners. A slot can claim or finish
    # between the initial preview and cancellation.
    cancelled = {
        step["job_id"]: step.get("worker")
        for step in reply["steps"]
        if step["state"] == "cancelled"
    }
    previews = Path.home() / "Library/Application Support/MolRelay/previews"
    count = 0
    for step in active:
        job_id = step.get("job_id")
        if not isinstance(job_id, str) or job_id not in cancelled:
            continue
        TypeAdapter(Id).validate_python(job_id)
        count += 1
        try:
            (previews / (job_id + ".json")).unlink()
        except OSError:
            pass
        if cancelled[job_id] in WINDOWS_SLOTS:
            row = _windows_cleanup(job_id)
            for key in ("attempts", "removed", "killed", "pending"):
                cleanup[key] += int(row.get(key, 0))
            cleanup["errors"].extend(str(item)[:200] for item in row.get("errors") or [])
            cleanup["ok"] = cleanup["ok"] and bool(row.get("ok"))
    return {
        "id": batch_id,
        "state": "cancelled",
        "cancelled_steps": count,
        "counts": reply.get("counts") if isinstance(reply, dict) else None,
        "cleanup": cleanup,
    }


def _windows_python(source: str, timeout: int = 60):
    """Run a fixed local Python source over the existing win SSH alias."""
    return subprocess.run(
        [
            "/usr/bin/ssh",
            "-T",
            "-oBatchMode=yes",
            "-oStrictHostKeyChecking=yes",
            "-oClearAllForwardings=yes",
            "-oConnectTimeout=8",
            "win",
            r"D:\MolRelay\.venv\Scripts\python.exe -IB -",
        ],
        input=source.encode("ascii"),
        capture_output=True,
        check=True,
        timeout=timeout,
    )


def _windows_append_cubes(job_id: str, fchk: Path, specs: list[dict]) -> dict:
    """Run cubegen for already-requested specs on a copy of the downloaded fchk."""
    remote = "D:\\MolRelayTests\\append-cubes\\" + job_id
    try:
        prep = (
            "import shutil\nfrom pathlib import Path\n"
            f"p = Path({remote!r})\n"
            "if p.exists():\n    shutil.rmtree(p)\n"
            "(p / 'scratch').mkdir(parents=True)\n"
        )
        _windows_python(prep)
        subprocess.run(
            [
                "/usr/bin/scp",
                "-q",
                "-o",
                "ConnectTimeout=8",
                str(fchk),
                "win:" + remote.replace("\\", "/") + "/job.fchk",
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
        payload = json.dumps([{"name": s["name"], "kind": s["kind"]} for s in specs])
        script = (
            "import json, os, subprocess, time\nfrom pathlib import Path\n"
            f"folder = Path({remote!r})\n"
            f"specs = {payload}\n"
            "env = os.environ.copy()\n"
            "env['GAUSS_EXEDIR'] = r'D:\\G16W'\n"
            "env['PATH'] = r'D:\\G16W' + os.pathsep + env.get('PATH', '')\n"
            "env['GAUSS_SCRDIR'] = str(folder / 'scratch')\n"
            "results = []\n"
            "for spec in specs:\n"
            "    t = time.monotonic()\n"
            "    try:\n"
            "        p = subprocess.run([r'D:\\G16W\\cubegen.exe', '0', spec['kind'],"
            " 'job.fchk', spec['name'], '0', 'h'], cwd=folder,"
            " stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=600)\n"
            "        out = folder / spec['name']\n"
            "        results.append({'name': spec['name'], 'rc': p.returncode,"
            " 'size': out.stat().st_size if out.is_file() else 0,"
            " 'elapsed': round(time.monotonic() - t, 2)})\n"
            "    except Exception as exc:\n"
            "        results.append({'name': spec['name'], 'rc': -1,"
            " 'size': 0, 'error': str(exc)[:200]})\n"
            "print(json.dumps(results))\n"
        )
        done = _windows_python(script, timeout=600)
        records = json.loads(done.stdout.decode().strip().splitlines()[-1])
        if any(item.get("rc") != 0 or not item.get("size") for item in records):
            return {"ok": False, "error": json.dumps(records)[:400]}
        for spec in specs:
            target = fchk.parent / spec["name"]
            subprocess.run(
                [
                    "/usr/bin/scp",
                    "-q",
                    "-o",
                    "ConnectTimeout=8",
                    "win:" + remote.replace("\\", "/") + "/" + spec["name"],
                    str(target),
                ],
                check=True,
                capture_output=True,
                timeout=120,
            )
        _windows_python(
            "import shutil\n" + f"shutil.rmtree({remote!r}, ignore_errors=True)\n",
            timeout=30,
        )
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": str(exc)[:300]}
    return {"ok": True, "records": records}


def append_cubes(api: Client, job_id: str, mode: str, folder: str) -> dict:
    """Append cubes to a completed cubes=none job using its downloaded fchk."""
    from .cube import CubeError, read_cube
    from .deck import ELEMENTS
    from .electronic import _file_facts, cube_plan, validate_cube

    job_id = TypeAdapter(Id).validate_python(job_id)
    if mode not in ("density", "frontier", "density+frontier"):
        raise PlanError("请选择电子结构文件类型。")
    dest = Path(folder)
    if not dest.is_dir():
        raise PlanError("请选择该任务已下载的结果文件夹。")
    needed = [dest / name for name in ("job.fchk", "request.json", "summary.json")]
    if not all(item.is_file() for item in needed):
        raise PlanError(
            "这不是该任务已下载的结果文件夹（缺 job.fchk / request.json / summary.json）。"
        )
    try:
        local_q = Quantum.model_validate_json((dest / "request.json").read_bytes())
        summary = json.loads((dest / "summary.json").read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise PlanError("下载目录里的 request.json / summary.json 无法读取。") from exc
    info = api.request(f"/jobs/{job_id}")
    if not isinstance(info, dict) or info.get("state") != "succeeded":
        raise PlanError("只有已回传的任务才能追加生成电子结构文件。")
    q = Quantum.model_validate(info.get("job"))
    if q != local_q:
        raise PlanError("下载目录的 request.json 与当前任务不一致。")
    if q.cubes != "none":
        raise PlanError("该任务已请求过电子结构文件。")
    wanted = q.model_copy(update={"cubes": mode})
    analysis = summary.get("analysis") if isinstance(summary, dict) else {}
    analysis = analysis if isinstance(analysis, dict) else {}
    sections = analysis.get("sections") or []
    section = sections[-1] if sections else None
    if mode != "density" and not section:
        raise PlanError("摘要没有轨道信息，无法确定 HOMO/LUMO；请选择电子密度。")
    specs = cube_plan(wanted, section)
    if not specs:
        raise PlanError("摘要缺少所需的轨道或自旋通道，无法生成。")
    geometry = (section or {}).get("geometry_atomic_number_angstrom") or summary.get(
        "final_geometry"
    )
    blocked = [s["name"] for s in specs if (dest / s["name"]).exists()]
    if blocked:
        raise PlanError("已存在：" + "、".join(blocked) + "（不会覆盖）。")
    result = _windows_append_cubes(job_id, dest / "job.fchk", specs)
    if not result.get("ok"):
        raise PlanError("cubegen 未成功：" + str(result.get("error"))[:200])
    electrons = sum(ELEMENTS.index(atom[0]) for atom in q.atoms) - q.charge
    facts = {}
    problems = []
    for spec in specs:
        try:
            cube = read_cube(dest / spec["name"])
        except (CubeError, OSError) as exc:
            problems.append(f"{spec['name']}: {exc}")
            continue
        issues = validate_cube(wanted, spec, cube, geometry)
        item = _file_facts(cube, spec, electrons)
        item["bytes"] = (dest / spec["name"]).stat().st_size
        item["ok"] = not issues
        facts[spec["name"]] = item
        problems.extend(f"{spec['name']}: {issue}" for issue in issues)
    record_path = dest / "electronic.json"
    previous: dict = {}
    if record_path.is_file():
        try:
            previous = json.loads(record_path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            previous = {}
    prior_files: dict = {}
    if isinstance(previous, dict) and isinstance(previous.get("files"), dict):
        prior_files = dict(previous["files"])
    prior_files.update(facts)
    spins: set[str] = set()
    for spec in specs:
        spin = spec.get("spin")
        if isinstance(spin, str):
            spins.add(spin)
    record = {
        "version": "electronic-v1",
        "appended": True,
        "requested": mode,
        "charge": q.charge,
        "multiplicity": q.multiplicity,
        "electron_count": electrons,
        "spin_channels": sorted(spins),
        "files": prior_files,
        "commands": result.get("records", []),
        "issues": problems,
    }
    record_path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if problems:
        raise PlanError("追加生成完成但校验未通过：" + problems[0][:200])
    return {"saved": str(dest), "files": [spec["name"] for spec in specs], "problems": []}


def _save_explanation(digest: dict, record: dict) -> Path:
    base = explain.store_dir() / "analyses" / str(digest["batch"]["id"])
    base.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = base / stamp
    counter = 1
    while True:
        try:
            target.mkdir()
            break
        except FileExistsError:
            counter += 1
            target = base / f"{stamp}-{counter}"
    (target / "digest.json").write_text(
        json.dumps(digest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (target / "analysis.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (target / "analysis.md").write_text(
        explain.analysis_markdown(digest, record), encoding="utf-8"
    )
    return target


def _effective_batch_view(view: dict) -> dict:
    """Substitute a recovered step's current state for evidence building only.

    The controller's /batches/{id} view still counts the original failed row
    (the batch history is immutable). Each detail step can carry recovered_by:
    the latest recovery child. Its state and science replace the old ones in a
    copy used for the digest, so a discussion is not frozen at an old snapshot.
    """
    steps = view.get("steps")
    if not isinstance(steps, list):
        return view
    changed = False
    effective: list[dict] = []
    for step in steps:
        if not isinstance(step, dict):
            effective.append(step)
            continue
        recovery = step.get("recovered_by")
        if not isinstance(recovery, dict) or not isinstance(recovery.get("job_id"), str):
            effective.append(step)
            continue
        changed = True
        copy = dict(step)
        for field in (
            "job_id",
            "state",
            "scientific_status",
            "error",
            "worker",
            "updated",
            "blocked_reason",
        ):
            if field in recovery:
                copy[field] = recovery[field]
        copy.pop("recovered_by", None)
        effective.append(copy)
    if not changed:
        return view
    return _summarize_steps(view, effective)


def _summarize_steps(view: dict, effective: list[dict]) -> dict:
    counts: dict[str, int] = {}
    for step in effective:
        state = str(step.get("state") or "unknown")
        counts[state] = counts.get(state, 0) + 1
    missing = [
        {
            "key": step.get("key"),
            "state": step.get("state"),
            "reason": step.get("blocked_reason")
            or step.get("error")
            or step.get("scientific_status")
            or "not delivered",
        }
        for step in effective
        if step.get("state") != "succeeded" or step.get("scientific_status") != "normal"
    ]
    result = {**view, "steps": effective, "counts": counts, "missing": missing}
    if view.get("cancelled"):
        result["state"] = "cancelled"
    elif any(step.get("state") in ("waiting", "queued", "running") for step in effective):
        result["state"] = "open"
    elif not missing:
        result["state"] = "complete"
    else:
        result["state"] = "incomplete"
    updates = [
        float(step["updated"])
        for step in effective
        if isinstance(step.get("updated"), (int, float))
    ]
    base = view.get("updated")
    if not isinstance(base, (int, float)):
        base = 0
    if updates:
        result["updated"] = max([base, *updates])
    return result


def _panel_digest(kind: str, target: str) -> dict:
    try:
        view, summaries = evidence_files.snapshot(kind, target)
    except (OSError, ValueError, KeyError) as exc:
        raise PlanError(
            "无法通过只读连接取得结果，请检查 Mac mini 的 SSH 连接或本地下载。"
        ) from exc
    if not summaries:
        raise PlanError("尚无成功回传的结果。")
    digest = explain.build_digest(_summarize_steps(view, view["steps"]), summaries)
    digest["target"] = {"kind": kind, "id": target}
    return digest


def _batch_digest(api: Client, batch_id: str) -> dict:
    """Build the digest from the latest controller evidence for this batch."""
    view = api.request(f"/batches/{batch_id}")
    steps = view.get("steps")
    if not isinstance(steps, list):
        raise PlanError("控制端没有返回该批次的步骤。")
    view = _effective_batch_view(view)
    summaries: dict[str, dict] = {}
    for step in view["steps"]:
        if step.get("state") != "succeeded":
            continue
        result = api.request(f"/jobs/{step['job_id']}/result")
        try:
            summary = json.loads(result["files"]["summary.json"]["text"])
        except (KeyError, TypeError, ValueError):
            continue
        if isinstance(summary, dict):
            summaries[str(step.get("key"))] = summary
    if not summaries:
        raise PlanError("该批次还没有成功回传的结果可供解读。")
    digest = explain.build_digest(view, summaries)
    digest["target"] = {"kind": "batch", "id": batch_id}
    return digest


def batch_explain(
    api: Client, batch_id: str, progress: Callable[..., None] | None = None
) -> dict:
    """Fetch per-step worker summaries, build the grounded digest and ask the LLM."""
    expected = _revision({"kind": "batch", "id": batch_id})
    digest = _batch_digest(api, batch_id)
    if progress is not None:
        progress({"phase": "digest", "digest": digest})
    return _explain_digest(digest, progress, expected=expected)


def _memory_view(state: dict | None) -> dict:
    if not isinstance(state, dict):
        return {}
    return {
        k: state[k]
        for k in ("revision", "memory", "memory_warning", "evidence_start")
        if k in state
    }


def _revision(target: dict) -> str:
    return (local_results.load_discussion(target) or {}).get("revision", "")


def _check_current(target: dict, expected: str) -> None:
    if _revision(target) != expected:
        raise local_results.Changed("讨论已更新，请重新打开讨论。")


def result_refresh(
    api: Client, batch_id: str, progress: Callable[..., None] | None = None
) -> dict:
    """Return the latest digest after queue changes, without calling the LLM."""
    batch_id = TypeAdapter(Id).validate_python(batch_id)
    expected = _revision({"kind": "batch", "id": batch_id})
    digest = _batch_digest(api, batch_id)
    updated = local_results.replace_digest(digest, expected=expected)
    if progress is not None:
        progress({"phase": "digest", "digest": digest})
    return {"digest": digest, **_memory_view(updated)}


def _explain_digest(
    digest: dict,
    progress: Callable[..., None] | None = None,
    paths: list[str] | None = None,
    expected: str | None = None,
) -> dict:
    target = local_results._target_of(digest)
    previous = local_results.load_discussion(target) or {}
    if expected is None:
        expected = previous.get("revision", "")
    if previous.get("memory_warning"):
        raise local_results.Changed(previous["memory_warning"])
    evidence = digest
    if previous:
        m = research_state.Memory.model_validate(previous["memory"])
        research_state.bind_reviews(m, digest)
        research_state.refresh(m, digest)
        evidence = {
            **digest,
            "research": previous.get("research", {}),
            "research_memory": research_state.context(m.model_dump()),
        }
    api_key = explain.read_api_key()
    if not api_key:
        return {"error": "尚未配置大模型 API Key。", "code": "llm_config_required"}
    settings = explain.load_llm_settings()
    if progress is None:
        record = explain.analyze_digest(
            evidence, settings, api_key, retrieval=partial(log_tools.augment, progress=progress)
        )
    else:
        pending: dict = {"field": "", "parts": [], "last": time.monotonic()}

        def flush() -> None:
            if pending["parts"]:
                progress({"phase": pending["field"], "text": "".join(pending["parts"])})
                pending["parts"] = []
                pending["last"] = time.monotonic()

        def send_delta(field: str, text: str) -> None:
            if not text:
                return
            if pending["field"] and pending["field"] != field:
                flush()
            pending["field"] = field
            pending["parts"].append(text)
            if time.monotonic() - pending["last"] >= 0.08:
                flush()

        try:
            record = explain.analyze_digest(
                evidence,
                settings,
                api_key,
                on_delta=send_delta,
                retrieval=partial(log_tools.augment, progress=progress),
            )
        finally:
            flush()
    _check_current(target, expected)
    saved = _save_explanation(digest, record)
    state = local_results.save_initial(digest, record, str(saved), paths, expected=expected)
    if progress is not None:
        progress({"phase": "done", "saved": str(saved)})
    return {
        "digest": digest,
        "analysis": record,
        "saved": str(saved),
        "research": state["research"],
        **_memory_view(state),
    }


def job_explain(api: Client, job_id: str, progress: Callable[..., None] | None = None) -> dict:
    """Build a one-step evidence digest for a standalone result discussion."""
    expected = _revision({"kind": "job", "id": job_id})
    info = api.request(f"/jobs/{job_id}")
    if not isinstance(info, dict) or not isinstance(info.get("job"), dict):
        raise PlanError("控制端没有返回该任务的信息。")
    if info.get("state") != "succeeded":
        raise PlanError("这个任务还没有成功回传的结果，暂时不能讨论。")
    result = api.request(f"/jobs/{job_id}/result")
    try:
        summary = json.loads(result["files"]["summary.json"]["text"])
    except (KeyError, TypeError, ValueError) as exc:
        raise PlanError("该任务的 summary.json 无法读取，暂时不能讨论。") from exc
    if not isinstance(summary, dict):
        raise PlanError("该任务的 summary.json 无效，暂时不能讨论。")
    q = info["job"]
    scientific = info.get("scientific_status")
    view = {
        "id": job_id,
        "version": "batch-v1",
        "label": f"单任务 · {job_id[:8]}",
        "state": "complete" if scientific == "normal" else "incomplete",
        "cancelled": False,
        "created": info.get("created"),
        "updated": info.get("updated"),
        "budget": {"max_jobs": 1, "max_parallel": 1},
        "counts": {info.get("state"): 1},
        "missing": []
        if scientific == "normal"
        else [
            {
                "key": "job",
                "state": info.get("state"),
                "reason": scientific or info.get("error") or "not normal",
            }
        ],
        "steps": [
            {
                "key": "job",
                "job_id": job_id,
                "state": info.get("state"),
                "after": info.get("after") or [],
                "geometry_from": None,
                "blocked_reason": info.get("blocked_reason"),
                "error": info.get("error"),
                "worker": info.get("worker"),
                "scientific_status": scientific,
                "task": q.get("task"),
                "method": q.get("method"),
                "basis": q.get("basis"),
                "final_basis": q.get("final_basis"),
                "updated": info.get("updated"),
            }
        ],
    }
    digest = explain.build_digest(view, {"job": summary})
    digest["target"] = {"kind": "job", "id": job_id}
    if progress is not None:
        progress({"phase": "digest", "digest": digest})
    return _explain_digest(digest, progress, expected=expected)


def result_followup(request: dict, progress: Callable[..., None] | None = None) -> dict:
    """Continue an evidence-bound discussion from the local panel digest."""
    from .agent_plan import validate_messages

    digest = request.get("digest")
    if not isinstance(digest, dict) or digest.get("version") != explain.VERSION:
        raise PlanError("证据摘要无效，请重新打开这个结果。")
    batch = digest.get("batch")
    if not isinstance(batch, dict) or not isinstance(digest.get("steps"), list):
        raise PlanError("证据摘要无效，请重新打开这个结果。")
    try:
        size = len(json.dumps(digest, ensure_ascii=False, allow_nan=False).encode("utf-8"))
    except (TypeError, ValueError) as exc:
        raise PlanError("证据摘要无效，请重新打开这个结果。") from exc
    if size > 800000:
        raise PlanError("证据摘要过大，无法继续讨论。")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", str(batch.get("id") or "")):
        raise PlanError("无效的结果编号。")
    target = local_results._target_of(digest)
    if target["id"] != batch["id"]:
        raise PlanError("讨论与结果不匹配。")
    state = local_results.load_discussion(target) or {}
    expected = state.get("revision", "")
    if request.get("revision", expected) != expected or state.get("memory_warning"):
        raise local_results.Changed(
            state.get("memory_warning") or "讨论已更新，请重新打开讨论。"
        )
    # Only the locally persisted result can grant access to delivered job IDs.
    retrieval = None
    if state.get("target") == target:
        digest = state["digest"]
        retrieval = partial(log_tools.augment, progress=progress)
    incoming = request.get("history")
    if isinstance(incoming, list) and len(incoming) > 24:
        # Compatibility with an older panel that sent its entire transcript.
        incoming = incoming[-1:]
    history = validate_messages(incoming)
    if state.get("history"):
        history = [*state["history"], history[-1]]
    start = max(state.get("evidence_start", 0), state.get("context_start", 0))
    model_history = history[start:]
    evidence = dict(digest)
    evidence.pop("display_context", None)
    view = research_artifacts.display_context(state, request.get("artifact_id"))
    if view:
        evidence["display_context"] = view
    if state.get("research"):
        evidence["research"] = state["research"]
    if state.get("memory"):
        evidence["research_memory"] = research_state.context(state["memory"])
    if request.get("recompute"):
        item = next(
            (
                i
                for i in state.get("memory", {}).get("items", [])
                if i["id"] == request["recompute"] and i["status"] == "stale" and i["request"]
            ),
            None,
        )
        if not item:
            raise PlanError("没有可重新核算的记录。")
        query = research_ops.AnalysisRequest.model_validate(item["request"])
        result = research_ops.analyze(digest, query)
        record = {
            "text": research_report.render(result),
            "model": "local",
            "research_results": [result.model_dump()],
        }
        updated = local_results.save_followup(digest, history, record, expected=expected)
        return {"analysis": record, **_memory_view(updated)}
    if state and discussion.observation(evidence, history[-1]["content"]):
        record = explain.analyze_discussion(
            evidence, model_history, {"model": "local", "endpoint": "local"}, ""
        )
        updated = local_results.save_followup(digest, history, record, expected=expected)
        return {"analysis": record, **_memory_view(updated)}
    refreshed = bool(start and len(model_history) == 1)
    api_key = explain.read_api_key()
    if not api_key:
        return {"error": "尚未配置大模型 API Key。", "code": "llm_config_required"}
    settings = explain.load_llm_settings()
    on_delta = None
    if progress is not None:
        pending: dict = {"field": "", "parts": [], "last": time.monotonic()}

        def flush() -> None:
            if pending["parts"]:
                progress({"phase": pending["field"], "text": "".join(pending["parts"])})
                pending["parts"] = []
                pending["last"] = time.monotonic()

        def send_delta(field: str, text: str) -> None:
            if not text:
                return
            if pending["field"] and pending["field"] != field:
                flush()
            pending["field"] = field
            pending["parts"].append(text)
            if time.monotonic() - pending["last"] >= 0.08:
                flush()

        on_delta = send_delta
        try:
            record = explain.analyze_discussion(
                evidence,
                model_history,
                settings,
                api_key,
                on_delta=on_delta,
                refreshed=refreshed,
                retrieval=retrieval,
            )
        finally:
            flush()
    else:
        record = explain.analyze_discussion(
            evidence, model_history, settings, api_key, refreshed=refreshed, retrieval=retrieval
        )
    if state:
        _check_current(target, expected)
    saved = _save_explanation(evidence, record)
    if state:
        state = local_results.save_followup(
            digest, history, record, str(saved), expected=expected
        )
    if progress is not None:
        progress({"phase": "done", "saved": str(saved)})
    return {"analysis": record, "saved": str(saved), **_memory_view(state)}


def result_open(request: dict, progress: Callable[..., None] | None = None) -> dict:
    """Open a result discussion: saved state first, then local files, then remote."""
    target = request.get("target")
    if not isinstance(target, dict):
        raise PlanError("结果引用无效。")
    kind, target_id = target.get("kind"), target.get("id")
    if (
        kind not in {"job", "batch"}
        or not isinstance(target_id, str)
        or not re.fullmatch(r"[0-9a-f]{32}", target_id)
    ):
        raise PlanError("结果引用无效。")
    target = {"kind": kind, "id": target_id}
    if request.get("force") is not True:
        state = local_results.load_discussion(target)
        if state is not None:
            return {"state": state}
    expected = _revision(target)
    found = local_results.local_digest(target)
    if found is None:
        return {"remote_required": True}
    digest, paths = found
    if progress is not None:
        progress({"phase": "digest", "digest": digest})
    local_paths = [str(path) for path in paths]
    result = _explain_digest(digest, progress, local_paths, expected)
    result["local_paths"] = local_paths
    return result


def agent_structure(request: dict) -> dict:
    """Validate a typed structure intended for the research planner."""
    from .drawing import drawing

    kind = request.get("kind")
    text = request.get("text")
    if kind not in {"mol", "cdxml", "smiles"} or not isinstance(text, str):
        raise PlanError("请选择单个 ChemDraw 结构或输入 SMILES。")
    model = drawing(kind, text, bool(request.get("use_3d", False)))
    return {
        "structure": model,
        "source": {"kind": kind, "text": text, "use_3d": False},
    }


def agent_plan(request: dict, progress: Callable[..., None] | None = None) -> dict:
    """Stream a full-parameter plan-v1 proposal and build its batch preview.

    Nothing here contacts the controller.  The returned preview still needs the
    operator's explicit confirmation before the existing batchSubmit path.
    """
    from . import agent_plan as planner
    from .drawing import drawing

    source = request.get("structure")
    if not isinstance(source, dict):
        raise PlanError("请先选择一个已确认的 ChemDraw 结构。")
    kind, text = source.get("kind"), source.get("text")
    if kind not in {"mol", "cdxml", "smiles"} or not isinstance(text, str):
        raise PlanError("请先选择一个已确认的 ChemDraw 结构。")
    if len(text.encode("utf-8")) > 262144:
        raise PlanError("结构必须为不超过 256 KiB 的 UTF-8 文本。")
    model = drawing(kind, text, False)
    messages = planner.validate_messages(request.get("messages"))
    api_key = explain.read_api_key()
    if not api_key:
        return {"error": "尚未配置大模型 API Key。", "code": "llm_config_required"}
    settings = explain.load_llm_settings()
    on_delta = None
    pending: dict = {"field": "", "parts": [], "last": time.monotonic()}

    def flush() -> None:
        if progress is not None and pending["parts"]:
            progress({"phase": pending["field"], "text": "".join(pending["parts"])})
            pending["parts"] = []
            pending["last"] = time.monotonic()

    def send_delta(field: str, text: str) -> None:
        if not text:
            return
        if pending["field"] and pending["field"] != field:
            flush()
        pending["field"] = field
        pending["parts"].append(text)
        if time.monotonic() - pending["last"] >= 0.08:
            flush()

    if progress is not None:
        on_delta = send_delta
    try:
        result = planner.answer_plan(
            model=model,
            kind=kind,
            source_text=text,
            messages=messages,
            settings=settings,
            api_key=api_key,
            on_delta=on_delta,
        )
    finally:
        flush()
    result["structure_summary"] = planner.structure_context(model, kind)
    return result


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


@contextmanager
def _windows_relay(origin: str):
    """Route controller requests through SSH via the Windows node when possible.

    A Windows SSH jump gives this Mac a ~7 ms direct Tailscale path to the Mac mini where
    the campus network blocks MacBook-to-mini direct connections. Yields the local endpoint
    or None; while active, sockets for the pinned controller host are redirected to the tunnel.
    """
    if sys.platform != "darwin" or os.environ.get("MOLRELAY_DISABLE_WINDOWS_RELAY") == "1":
        yield None
        return
    parsed = urlsplit(origin)
    host, port = parsed.hostname, parsed.port
    if not host or not port:
        yield None
        return
    try:
        records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        addresses = [str(record[4][0]) for record in records]
    except OSError:
        yield None
        return
    address = next((item for item in addresses if ":" not in item), None)
    if address is None:
        yield None
        return
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind(("127.0.0.1", 0))
        local_port = int(probe.getsockname()[1])
    finally:
        probe.close()
    command = [
        "/usr/bin/ssh",
        "-N",
        "-T",
        "-oBatchMode=yes",
        "-oStrictHostKeyChecking=yes",
        "-oConnectTimeout=10",
        "-oExitOnForwardFailure=yes",
        "-oServerAliveInterval=15",
        "-J",
        "win",
        "-L",
        f"127.0.0.1:{local_port}:{address}:{port}",
        "mac-mini",
    ]
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        yield None
        return
    original = socket.getaddrinfo
    ready = False
    try:
        for _ in range(60):
            if process.poll() is not None:
                break
            try:
                socket.create_connection(("127.0.0.1", local_port), timeout=0.2).close()
                ready = True
                break
            except OSError:
                time.sleep(0.1)
        if ready:

            def redirected(host, port, *args, **kwargs):
                if host == parsed.hostname and port == parsed.port:
                    return original("127.0.0.1", local_port, *args, **kwargs)
                return original(host, port, *args, **kwargs)

            socket.getaddrinfo = redirected
        yield (host, port, local_port) if ready else None
    finally:
        socket.getaddrinfo = original
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)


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
        try:
            info = api.request(f"/jobs/{job_id}")
            batch = info.get("batch") if isinstance(info, dict) else None
            view = api.request(f"/batches/{batch}") if batch else None
            local_results.remember_download(
                job_id,
                dest,
                batch=batch if isinstance(batch, str) else None,
                step=info.get("step") if isinstance(info, dict) else None,
                view=view if isinstance(view, dict) else None,
            )
        except (Rejected, OSError, ValueError, KeyError, TypeError):
            pass
        return {"saved": str(dest), **response}


def handle(request: dict, resources: Path, progress: Callable[..., None] | None = None) -> dict:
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
        if action == "llmSettings":
            settings = explain.load_llm_settings()
            return {**settings, "key_present": explain.api_key_exists()}
        if action == "llmConfig":
            try:
                config = LLMConfig.model_validate(
                    {
                        key: request[key]
                        for key in ("endpoint", "model", "api_key")
                        if key in request
                    }
                )
            except ValidationError as exc:
                raise PlanError("模型设置无效。") from exc
            return explain.save_llm_settings(
                config.endpoint, config.model, config.api_key or None
            )
        if action == "agentStructure":
            return agent_structure(request)
        if action == "agentPlan":
            return agent_plan(request, progress)
        if action == "resultArtifact":
            return local_results.edit_artifact(
                request["target"], request["revision"], request["command"]
            )
        if action == "resultContext":
            updated = local_results.save_research(
                request["target"],
                request["research"],
                expected=request.get("revision"),
                change=request.get("edit"),
            )
            return {
                "research": updated["research"],
                **_memory_view(updated),
            }
        if action == "resultFollowup":
            return result_followup(request, progress)
        if action == "resultOpen":
            return result_open(request, progress)
        if (
            action in {"batchExplain", "jobExplain", "resultRefresh"}
            and "passphrase" not in request
        ):
            expected = _revision(
                {"kind": "job" if action == "jobExplain" else "batch", "id": request["id"]}
            )
            digest_data = _panel_digest(
                "job" if action == "jobExplain" else "batch", request["id"]
            )
            if progress:
                progress({"phase": "digest", "digest": digest_data})
            if action == "resultRefresh":
                refreshed_state = local_results.replace_digest(digest_data, expected=expected)
                return {"digest": digest_data, **_memory_view(refreshed_state)}
            return _explain_digest(digest_data, progress, expected=expected)
        origin = (resources / "controller.txt").read_text(encoding="ascii").strip()
        if not re.fullmatch(r"https://[a-zA-Z0-9.-]+\.ts\.net:8443", origin):
            raise PlanError("未配置受信任的控制端地址。")
        api = Client(origin, request["passphrase"])
        receipts = Path.home() / "Library/Application Support/MolRelay/previews"
        if action == "batchExplain":
            return batch_explain(api, request["id"], progress)
        if action == "resultRefresh":
            return result_refresh(api, request["id"], progress)
        if action == "jobExplain":
            return job_explain(api, request["id"], progress)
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
        if action == "batchCancel":
            return cancel_batch(api, request["id"])
        if action == "appendCubes":
            return append_cubes(api, request["id"], request["mode"], request["folder"])
        if action == "download":
            with _windows_relay(origin) as relay:
                reply = download(
                    api,
                    request["id"],
                    Path(request["folder"]),
                    receipts,
                    request.get("attempt"),
                    progress,
                )
            return {**reply, "via": "windows-relay"} if relay else reply
        raise PlanError("不支持该操作。")
    except log_tools.RetrievalCancelled:
        return {"cancelled": True}
    except local_results.Changed as exc:
        return {"error": str(exc)}
    except PlanError as exc:
        return {"error": str(exc)}
    except explain.ExplainError as exc:
        return {"error": str(exc)}
    except Rejected as exc:
        if exc.status == 401:
            return {"error": "Operator 口令不正确，请重新输入。"}
        return {"error": f"控制端拒绝了请求（HTTP {exc.status}），请刷新并核对任务状态。"}
    except (ValueError, KeyError, OSError, TypeError, sqlite3.Error) as exc:
        if isinstance(exc, (OSError, sqlite3.Error)) and action in {
            "resultOpen",
            "resultFollowup",
            "resultContext",
            "resultRefresh",
            "batchExplain",
            "jobExplain",
        }:
            return {"error": "读取或保存失败，本次更改未确认。请重新打开讨论核对。"}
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
        if action == "batchCancel":
            return {"error": "停止批次未确认，请刷新队列核对。"}
        if action == "appendCubes":
            return {"error": "追加生成未完成。请检查下载目录后重试。"}
        if action == "batchExplain":
            return {"error": "批次解读未完成。请检查网络和模型设置后重试。"}
        if action == "jobExplain":
            return {"error": "任务结果讨论未完成。请检查网络和模型设置后重试。"}
        if action == "resultArtifact":
            return {"error": "未保存修改。请检查所选范围、指标、分组和证据版本。"}
        if action == "resultContext":
            return {"error": "研究背景保存失败，请检查内容或重新打开讨论。"}
        if action == "resultFollowup":
            return {"error": "结果讨论未完成。请检查网络和模型设置后重试。"}
        if action == "resultOpen":
            return {"error": "无法打开这个结果讨论。请再试一次。"}
        if action == "resultRefresh":
            return {"error": "刷新证据未完成。请检查网络后重试。"}
        if action == "agentPlan":
            return {"error": "研究规划未完成。请检查网络和模型设置后重试。"}
        if action == "llmConfig":
            return {"error": "模型设置保存失败。"}
        return {"error": "无法生成预览，请检查输入和本机结构库。"}


def main(resources: Path):
    request = json.load(sys.stdin)
    progress = None
    if request.get("progress"):

        def report(*args: object) -> None:
            if len(args) == 3:
                payload: object = {"done": args[0], "total": args[1], "file": args[2]}
            elif len(args) == 1 and isinstance(args[0], dict):
                payload = args[0]
            else:
                raise TypeError("unsupported progress payload")
            print(json.dumps({"progress": payload}, allow_nan=False), flush=True)

        progress = report
    print(json.dumps(handle(request, resources, progress), allow_nan=False))
