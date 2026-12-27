"""Gaussian toolkit. Only a local operator may choose and start an executable."""

import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import Any

import psutil

from . import winenv
from .client import Client
from .contracts import Artifact, Claim, Delivery, Result, Submission, Ticket, digest, uid
from .deck import Quantum, deck
from .electronic import CAPABILITY as ELECTRONIC_CAPABILITY
from .electronic import (
    apply_to_result,
    missing_record,
)
from .electronic import generate as generate_electronic
from .electronic import report as electronic_report
from .glog import analyze
from .progress import Progress
from .qreport import xyz_text
from .review import assess
from .templates import catalog, preflight
from .transfer import upload
from .worker import save


def prepare(q: Quantum, folder: Path):
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    save(folder / "request.json", q)
    (folder / "job.gjf").write_bytes(deck(q).encode("ascii"))


def claim_job(api: Client, folder: Path, name: str):
    pending = folder / "assignment.json"
    if not folder.exists():
        folder.mkdir(mode=0o700, parents=True)
        save(
            pending,
            Claim(
                engine="gaussian-v1",
                worker=name,
                attempt=uid(),
                capabilities=[ELECTRONIC_CAPABILITY],
            ),
        )
    request = Claim.model_validate_json(pending.read_bytes())
    if request.worker != name:
        raise ValueError("Use the original worker name")
    if "electronic-v1" not in request.capabilities:
        request = request.model_copy(update={"capabilities": ["electronic-v1"]})
        save(pending, request)
    message = api.request("/claim", request)
    if not message:
        return None
    ticket = Ticket.model_validate(message)
    if (
        not isinstance(ticket.job, Quantum)
        or ticket.attempt != request.attempt
        or ticket.worker != name
    ):
        raise ValueError("Unexpected assignment")
    save(folder / "ticket.json", ticket)
    jobdir = folder / "run"
    if not jobdir.exists():
        prepare(ticket.job, jobdir)
    return ticket.id


def report_text(folder: Path, q: Quantum, result: dict) -> str:
    """Combine request context with the parser's own generated report."""
    lines = [
        f"# MolRelay Gaussian · {result['status']}",
        "",
        f"- Task: {q.task}; method: {q.method}/{q.basis}; final basis: {q.final_basis or '-'}",
        f"- Charge/multiplicity: {q.charge}/{q.multiplicity}; cores: {q.cores}; memory_gb: {q.memory_gb}",
        f"- Solvent: {q.solvent or 'gas phase'}; NPA: {q.npa}",
        "",
    ]
    detail = folder / "run" / "analysis" / "report.md"
    if detail.is_file():
        lines.append(detail.read_text(encoding="utf8"))
    else:
        lines.append("Review job.log and summary.json before scientific use.")
    if result.get("electronic"):
        lines += ["", electronic_report(result["electronic"])]
    return "\n".join(lines) + "\n"


def deliver(api: Client, folder: Path):
    ticket = Ticket.model_validate_json((folder / "ticket.json").read_bytes())
    q = ticket.job
    if not isinstance(q, Quantum):
        raise TypeError("Not a Gaussian assignment")
    outbox = folder / "delivery.json"
    if not outbox.exists():
        jobdir = folder / "run"
        gjf = deck(q)
        if (jobdir / "job.gjf").read_text(encoding="ascii") != gjf:
            raise ValueError("Input changed")
        log = jobdir / "job.log"
        if log.is_symlink() or log.stat().st_size > 128_000_000:
            raise ValueError("Invalid log")
        text = log.read_text(encoding="latin1")
        if gjf.splitlines()[5] not in text:
            raise ValueError("Wrong job signature")
        result = assess(q, text)
        if result["status"] == "incomplete":
            raise ValueError("Incomplete log. Wait for exit.")
        if q.cubes != "none":
            record = None
            electronic_path = jobdir / "electronic.json"
            if electronic_path.is_file():
                try:
                    record = json.loads(electronic_path.read_text(encoding="utf8"))
                except ValueError:
                    record = None
            if record is None:
                record = missing_record(q, "缺少可读取的 electronic.json")
            apply_to_result(result, record)
        execution = None
        execution_path = jobdir / "execution.json"
        if execution_path.exists():
            execution = json.loads(execution_path.read_bytes())
            if execution["process"] != "exited":
                result["status"] = "error"
        claim = Claim.model_validate_json((folder / "assignment.json").read_bytes())
        manifest = upload(api, ticket.id, claim, jobdir)
        state = result["status"]
        summary: dict[str, Any] = {
            "job": q.model_dump(),
            "artifacts": manifest,
            "analysis": result,
        }
        if q.cubes != "none":
            summary["electronic"] = result.get("electronic")
        sections = result.get("sections") or []
        if sections and sections[-1].get("geometry_atomic_number_angstrom"):
            # Batch continuations need the optimized geometry even when a large
            # analysis is replaced below by the bounded detail-only record.
            summary["final_geometry"] = sections[-1]["geometry_atomic_number_angstrom"]
        if execution is not None:
            summary["execution"] = execution
        if len(json.dumps(summary, allow_nan=False)) > 700000:
            summary["analysis"] = {
                "status": state,
                "target": result["target"],
                "detail": "See full job.log",
            }
        files = {
            "job.gjf": gjf,
            "summary.json": json.dumps(summary, allow_nan=False),
            "report.md": report_text(folder, q, result),
        }
        response = Result(
            files={k: Artifact(text=v, sha256=digest(v)) for k, v in files.items()}
        )
        save(outbox, Delivery(**claim.model_dump(), result=response))
    body = Delivery.model_validate_json(outbox.read_bytes())
    return api.request(f"/jobs/{ticket.id}/finish", body)


def resources(folder: Path):
    return winenv.resources(folder)


def _iso_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _tree_stats(process: psutil.Process) -> tuple[int, float, float]:
    """Best-effort current RSS, CPU percent and CPU seconds for one process tree."""
    try:
        children = process.children(recursive=True)
    except psutil.Error:
        children = []
    rss = 0
    cpu = 0.0
    cpu_seconds = 0.0
    for item in [process, *children]:
        try:
            rss += item.memory_info().rss
            cpu += item.cpu_percent(None)
            times = item.cpu_times()
            cpu_seconds += times.user + times.system
        except psutil.Error:
            continue
    return rss, cpu, cpu_seconds


def _terminate_tree(proc: subprocess.Popen, folder: Path) -> None:
    """Kill this Gaussian tree, including helpers that race the parent's exit."""
    try:
        children = psutil.Process(proc.pid).children(recursive=True)
    except psutil.Error:
        children = []
    procs = [*children]
    try:
        procs.append(psutil.Process(proc.pid))
    except psutil.Error:
        pass
    for item in procs:
        try:
            item.kill()
        except psutil.Error:
            pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except OSError:
            pass

    # A snapshot taken before the parent dies can miss grandchildren spawned by
    # a helper. Gaussian names them Gau-<g16 pid>.inp and runs them in our cwd.
    marker = f"gau-{proc.pid}.inp"
    for _ in range(5):
        time.sleep(0.2)
        found: list[psutil.Process] = []
        for item in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                if item.pid == os.getpid():
                    continue
                args = item.info.get("cmdline") or []
                name = (item.info.get("name") or "").lower()
                # A peer PID can share a prefix, e.g. Gau-123 vs Gau-1234.
                ours = any(
                    PureWindowsPath(arg.strip('"')).name.lower() == marker for arg in args
                )
                if not ours and name.startswith("l") and name.endswith(".exe"):
                    try:
                        ours = Path(item.cwd()).resolve() == folder
                    except (psutil.Error, OSError):
                        ours = False
                if ours:
                    found.append(item)
            except (psutil.Error, OSError):
                continue
        if not found:
            break
        for item in found:
            try:
                item.kill()
            except psutil.Error:
                pass


def monitor(
    folder: Path,
    command: list[str],
    mode: str,
    timeout: int,
    heartbeat: Callable[[], bool] | None = None,
    extra_env: dict[str, str] | None = None,
):
    """Run one local Gaussian process in a new directory and record evidence.

    The caller supplies a fixed argument list; no shell is involved. Structured
    progress is appended to progress.jsonl only when values change. Timeout or a
    failed heartbeat kills only this process tree.
    """
    folder = folder.resolve()
    log = folder / "job.log"
    if any(
        (folder / name).exists() for name in ("job.log", "job.chk", "job.fchk", "console.txt")
    ):
        raise FileExistsError("Choose an unused workspace")
    scratch = folder / "scratch"
    scratch.mkdir()
    started = time.monotonic()
    started_at = _iso_now()
    last = started - 10
    sampled = started - 10
    offset = steps = 0
    remainder = ""
    state = "running"
    peak_rss = 0
    peak_cpu = 0.0
    peak_cpu_seconds = 0.0
    peak_system_cpu = 0.0
    pid: int | None = None
    progress = Progress()
    progress_path = folder / "progress.jsonl"
    progress_path.write_text("", encoding="ascii")
    snapshot = progress.snapshot()
    with (
        (folder / "job.gjf").open("rb") as source,
        (folder / "console.txt").open("xb") as console,
    ):
        out = log.open("xb") if mode == "stdio" else console
        with (
            out,
            subprocess.Popen(
                command + ([] if mode == "stdio" else ["job.gjf", "job.log"]),
                cwd=folder,
                stdin=source if mode == "stdio" else subprocess.DEVNULL,
                stdout=out,
                stderr=console,
                env={**os.environ, **(extra_env or {}), "GAUSS_SCRDIR": str(scratch)},
            ) as proc,
        ):
            pid = proc.pid
            (folder / "started.json").write_text(
                json.dumps(
                    {
                        "pid": pid,
                        "started_at": started_at,
                        "command": command,
                        "timeout_s": timeout,
                    }
                ),
                encoding="ascii",
            )
            try:
                while True:
                    now = time.monotonic()
                    if log.exists():
                        with log.open("rb") as stream:
                            stream.seek(offset)
                            chunk = stream.read(1024 * 1024)
                            offset = stream.tell()
                        if chunk:
                            decoded = chunk.decode("latin1")
                            lines = (remainder + decoded).split("\n")
                            remainder = lines.pop()[-500:]
                            steps += sum("SCF Done:" in line for line in lines)
                            snapshot = progress.update(decoded)
                            if snapshot["changed"]:
                                with progress_path.open("a", encoding="ascii") as logfile:
                                    logfile.write(json.dumps(snapshot) + "\n")
                    if proc.poll() is not None:
                        if log.exists() and offset < log.stat().st_size:
                            continue
                        state = "exited" if proc.returncode == 0 else "nonzero_exit"
                        break
                    if now - started >= timeout:
                        state = "timeout"
                        break
                    if now - sampled >= 2:
                        sampled = now
                        peak_system_cpu = max(peak_system_cpu, psutil.cpu_percent(None))
                        try:
                            rss, cpu, cpu_seconds = _tree_stats(psutil.Process(proc.pid))
                        except psutil.Error:
                            rss, cpu, cpu_seconds = 0, 0.0, 0.0
                        peak_rss = max(peak_rss, rss)
                        peak_cpu = max(peak_cpu, cpu)
                        peak_cpu_seconds = max(peak_cpu_seconds, cpu_seconds)
                    if now - last >= 5:
                        last = now
                        if heartbeat:
                            try:
                                if not heartbeat():
                                    state = "cancelled"
                                    break
                            except OSError:
                                pass
                        print(
                            json.dumps(
                                {
                                    "elapsed_s": round(now - started),
                                    "scf_events": steps,
                                    "bytes": offset,
                                    "phase": snapshot["phase"],
                                    "optimization_step": snapshot["optimization_step"],
                                    "scf_energy_hartree": snapshot["scf_energy_hartree"],
                                }
                            ),
                            flush=True,
                        )
                    time.sleep(0.2)
            finally:
                if proc.poll() is None:
                    _terminate_tree(proc, folder)
    final = progress.flush()
    if final["changed"]:
        with progress_path.open("a", encoding="ascii") as logfile:
            logfile.write(json.dumps(final) + "\n")
    record = {
        "process": state,
        "returncode": proc.returncode,
        "scf_events": steps,
        "elapsed_s": round(time.monotonic() - started, 2),
        "timeout_s": timeout,
        "pid": pid,
        "started_at": started_at,
        "finished_at": _iso_now(),
        "peak_rss_bytes": peak_rss,
        "peak_cpu_percent": round(peak_cpu, 1),
        "peak_cpu_seconds": round(peak_cpu_seconds, 2),
        "peak_system_cpu_percent": round(peak_system_cpu, 1),
        "log_bytes": log.stat().st_size if log.exists() else 0,
        "last_progress": final,
    }
    (folder / "execution.json").write_text(json.dumps(record), encoding="ascii")
    return record


def finalize_run(folder: Path, q: Quantum, exe: Path) -> dict:
    """Write analysis artifacts, cubes, final geometry and formatted checkpoint evidence."""
    log = folder / "job.log"
    result = analyze(log, folder / "analysis", request=q)
    sections = result["sections"]
    xyz = xyz_text(sections[-1]) if sections else None
    if xyz:
        (folder / "optimized.xyz").write_text(xyz, encoding="ascii")
    record = json.loads((folder / "execution.json").read_text(encoding="ascii"))
    chk = folder / "job.chk"
    fchk = folder / "job.fchk"
    record["checkpoint_bytes"] = chk.stat().st_size if chk.is_file() else 0
    formchk = exe.parent / "formchk.exe"
    if chk.is_file() and chk.stat().st_size and formchk.is_file() and not fchk.exists():
        try:
            completed = subprocess.run(
                [str(formchk), "job.chk", "job.fchk"],
                cwd=folder,
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env={**os.environ, **winenv.gaussian_env(exe)},
                timeout=120,
            )
            record["formchk_returncode"] = completed.returncode
        except (OSError, subprocess.TimeoutExpired) as exc:
            record["formchk_error"] = type(exc).__name__
    record["fchk_bytes"] = fchk.stat().st_size if fchk.is_file() else 0
    if q.cubes != "none":
        electronic = generate_electronic(folder, q, exe, sections[-1] if sections else None)
        apply_to_result(result, electronic)
        record["electronic_cube_files"] = {
            name: item["bytes"] for name, item in electronic["files"].items()
        }
        record["electronic_issues"] = len(electronic["issues"])
    text = json.dumps(result, indent=2, allow_nan=False) + "\n"
    (folder / "analysis.json").write_text(text, encoding="utf8")
    (folder / "analysis" / "analysis.json").write_text(text, encoding="utf8")
    report = (folder / "analysis" / "report.md").read_text(encoding="utf8")
    if result.get("electronic"):
        report += "\n\n" + electronic_report(result["electronic"]) + "\n"
    (folder / "report.md").write_text(report, encoding="utf8")
    (folder / "execution.json").write_text(json.dumps(record), encoding="ascii")
    return result


def run_local(folder: Path, exe: Path, mode: str, timeout: int, heartbeat=None):
    q = Quantum.model_validate_json((folder / "request.json").read_bytes())
    if (folder / "job.gjf").read_text(encoding="ascii") != deck(q):
        raise ValueError("Input changed")
    info = resources(folder)
    if (
        q.cores > info["logical_cpu"]
        or q.memory_gb * 1024**3 > info["available_bytes"]
        or info["free_disk_bytes"] < 2 * 1024**3
    ):
        raise ValueError("Insufficient available resources")
    if (
        sys.platform != "win32"
        or not exe.is_absolute()
        or exe.name.lower() != "g16.exe"
        or not exe.is_file()
    ):
        raise ValueError("Provide the verified local Gaussian 16W executable")
    if heartbeat and not heartbeat():
        raise ValueError("Inactive assignment")
    record = monitor(folder, [str(exe)], mode, timeout, heartbeat, winenv.gaussian_env(exe))
    if record["process"] != "exited":
        raise RuntimeError(record["process"])
    return finalize_run(folder, q, exe)["status"]


def cli(argv, prompt):
    parser = argparse.ArgumentParser(prog="molrelay quantum")
    cmds = parser.add_subparsers(dest="cmd", required=True)
    for name in (
        "templates",
        "draft",
        "prepare",
        "analyze",
        "submit",
        "claim",
        "launch",
        "deliver",
        "doctor",
    ):
        p = cmds.add_parser(name)
        if name == "draft":
            src = p.add_mutually_exclusive_group(required=True)
            src.add_argument("--xyz", type=Path)
            src.add_argument("--smiles")
            src.add_argument("--drawing", type=Path)
            p.add_argument("--use-3d", action="store_true")
            p.add_argument("--task", default="optfreq")
            p.add_argument("--method", default="B3LYP")
            p.add_argument("--basis", default="6-31G(d)")
            p.add_argument("--final-basis")
            p.add_argument("--solvent")
            p.add_argument("--charge", type=int, default=0)
            p.add_argument("--multiplicity", type=int, default=1)
            p.add_argument("--npa", action="store_true")
            p.add_argument(
                "--cubes",
                choices=("none", "density", "frontier", "density+frontier"),
                default="none",
                help="request fixed electron-density and/or frontier-orbital cube files",
            )
        if name not in ("doctor", "templates"):
            p.add_argument("path", type=Path)
        if name == "doctor":
            p.add_argument("--exe", type=Path)
        if name in ("prepare", "analyze"):
            p.add_argument("output", type=Path)
        if name == "analyze":
            target_group = p.add_mutually_exclusive_group()
            target_group.add_argument("--request", type=Path)
            target_group.add_argument(
                "--target", choices=["minimum", "ts", "inspect"], default="inspect"
            )
        if name == "claim":
            p.add_argument("--name", default="g16w")
        if name == "submit":
            p.add_argument("--id")
        if name in ("submit", "claim", "deliver", "launch"):
            p.add_argument("--url")
        if name == "launch":
            p.add_argument("--exe", type=Path)
            p.add_argument("--mode", choices=["files", "stdio"], default="files")
            p.add_argument("--timeout", type=int, default=604800)
            p.add_argument("--delay", type=int, choices=range(121), default=0)
    a = parser.parse_args(argv)
    if a.cmd == "templates":
        print(json.dumps(catalog(), ensure_ascii=False, indent=2))
    elif a.cmd == "doctor":
        info = resources(Path.cwd())
        info["gaussian"] = winenv.discover(a.exe)
        print(json.dumps(info))
    elif a.cmd == "draft":
        from .structure import from_smiles, from_xyz

        options = {k: v for k, v in vars(a).items() if k in Quantum.model_fields}
        model = None
        if a.drawing:
            from .drawing import LIMIT, drawing, to_job

            if not a.drawing.is_file() or a.drawing.stat().st_size > LIMIT:
                raise ValueError("Expected a small drawing file")
            model = drawing(
                a.drawing.suffix.lower()[1:], a.drawing.read_bytes().decode(), a.use_3d
            )
            q = to_job(model, options)
        else:
            if a.use_3d:
                raise ValueError("--use-3d requires --drawing")
            q = from_xyz(a.xyz, options) if a.xyz else from_smiles(a.smiles, options)
        preflight(q, "xyz" if a.xyz else "graph")
        prepare(q, a.path)
        if model:
            (a.path / "structure.json").write_text(json.dumps(model), encoding="utf8")
        print(a.path / "job.gjf")
    elif a.cmd == "analyze":
        d = analyze(
            a.path,
            a.output,
            a.target,
            request=Quantum.model_validate_json(a.request.read_bytes()) if a.request else None,
        )
        print(json.dumps({"status": d["status"], "sections": len(d["sections"])}))
        if d["status"] != "normal":
            sys.exit(2)
    elif a.cmd == "prepare":
        q = Quantum.model_validate_json(a.path.read_bytes())
        preflight(q, "xyz")
        prepare(q, a.output)
        print(a.output / "job.gjf")
    elif a.cmd == "launch":
        if not 1 <= a.timeout <= 604800:
            raise ValueError("Choose a timeout of 1 second to 7 days")
        check = None
        if a.url:
            api = Client(a.url, prompt("Worker"))
            ticket = Ticket.model_validate_json((a.path.parent / "ticket.json").read_bytes())
            body = Claim.model_validate_json((a.path.parent / "assignment.json").read_bytes())

            def check():
                return api.request(f"/jobs/{ticket.id}/heartbeat", body)["state"] == "running"

        exe = a.exe
        if exe is None:
            exe, _ = winenv.find_gaussian()
            if exe is None:
                raise ValueError("Gaussian 16W not found; pass --exe or set GAUSS_EXEDIR")
        if a.delay:
            print(f"Starting after a {a.delay}s delay.", flush=True)
            time.sleep(a.delay)
        state = run_local(a.path, exe, a.mode, a.timeout, check)
        print(state)
        if state != "normal":
            sys.exit(2)
    else:
        api = Client(
            a.url or "http://127.0.0.1:8731",
            prompt("Operator" if a.cmd == "submit" else "Worker"),
        )
        if a.cmd == "submit":
            submission = Submission(
                id=a.id or uid(), job=Quantum.model_validate_json(a.path.read_bytes())
            )
            if isinstance(submission.job, Quantum):
                preflight(submission.job, "xyz")
            print(submission.id, flush=True)
            print(json.dumps(api.request("/jobs", submission)))
        elif a.cmd == "claim":
            print(claim_job(api, a.path, a.name) or "idle")
        else:
            print(json.dumps(deliver(api, a.path)))
