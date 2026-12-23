"""Gaussian toolkit. Only a local operator may choose and start an executable."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import psutil

from .client import Client
from .contracts import Artifact, Claim, Delivery, Result, Submission, Ticket, digest, uid
from .deck import Quantum, deck
from .glog import analyze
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
        save(pending, Claim(engine="gaussian-v1", worker=name, attempt=uid()))
    request = Claim.model_validate_json(pending.read_bytes())
    if request.worker != name:
        raise ValueError("Use the original worker name")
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
        if (jobdir / "execution.json").exists() and json.loads(
            (jobdir / "execution.json").read_bytes()
        )["process"] != "exited":
            result["status"] = "error"
        claim = Claim.model_validate_json((folder / "assignment.json").read_bytes())
        manifest = upload(api, ticket.id, claim, jobdir)
        state = result["status"]
        summary = {"job": q.model_dump(), "artifacts": manifest, "analysis": result}
        if len(json.dumps(summary, allow_nan=False)) > 700000:
            summary["analysis"] = {
                "status": state,
                "target": result["target"],
                "detail": "See full job.log",
            }
        files = {
            "job.gjf": gjf,
            "summary.json": json.dumps(summary, allow_nan=False),
            "report.md": f"# Gaussian · {state}\n\nDelivery completed. Review job.log and summary.json before scientific use.\n",
        }
        response = Result(
            files={k: Artifact(text=v, sha256=digest(v)) for k, v in files.items()}
        )
        save(outbox, Delivery(**claim.model_dump(), result=response))
    body = Delivery.model_validate_json(outbox.read_bytes())
    return api.request(f"/jobs/{ticket.id}/finish", body)


def resources(folder: Path):
    return {
        "logical_cpu": os.cpu_count() or 1,
        "available_bytes": psutil.virtual_memory().available,
        "free_disk_bytes": shutil.disk_usage(folder).free,
    }


def monitor(
    folder: Path,
    command: list[str],
    mode: str,
    timeout: int,
    heartbeat: Callable[[], bool] | None = None,
):
    """Local argument list only. The process writes to a new directory, with no shell."""
    folder = folder.resolve()
    log = folder / "job.log"
    if any(
        (folder / name).exists() for name in ("job.log", "job.chk", "job.fchk", "console.txt")
    ):
        raise FileExistsError("Choose an unused workspace")
    scratch = folder / "scratch"
    scratch.mkdir()
    started = time.monotonic()
    last = started - 10
    offset = steps = 0
    remainder = ""
    state = "running"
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
                env={**os.environ, "GAUSS_SCRDIR": str(scratch)},
            ) as proc,
        ):
            try:
                while True:
                    now = time.monotonic()
                    if log.exists():
                        with log.open("rb") as stream:
                            stream.seek(offset)
                            chunk = stream.read(1024 * 1024)
                            offset = stream.tell()
                        lines = (remainder + chunk.decode("latin1")).split("\n")
                        remainder = lines.pop()[-500:]
                        steps += sum("SCF Done:" in line for line in lines)
                    if proc.poll() is not None:
                        if log.exists() and offset < log.stat().st_size:
                            continue
                        state = "exited" if proc.returncode == 0 else "nonzero_exit"
                        break
                    if now - started >= timeout:
                        state = "timeout"
                        break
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
                                }
                            ),
                            flush=True,
                        )
                    time.sleep(0.2)
            finally:
                if proc.poll() is None:
                    try:
                        children = psutil.Process(proc.pid).children(recursive=True)
                    except psutil.NoSuchProcess:
                        children = []
                    proc.kill()
                    for child in children:
                        try:
                            child.kill()
                        except psutil.NoSuchProcess:
                            pass
                    proc.wait()
    record = {
        "process": state,
        "returncode": proc.returncode,
        "scf_events": steps,
        "elapsed_s": round(time.monotonic() - started, 2),
    }
    (folder / "execution.json").write_text(json.dumps(record), encoding="ascii")
    return record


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
    record = monitor(folder, [str(exe)], mode, timeout, heartbeat)
    if record["process"] != "exited":
        raise RuntimeError(record["process"])
    log = folder / "job.log"
    return analyze(log, folder / "analysis", request=q)["status"]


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
        if name not in ("doctor", "templates"):
            p.add_argument("path", type=Path)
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
            p.add_argument("--exe", type=Path, required=True)
            p.add_argument("--mode", choices=["files", "stdio"], required=True)
            p.add_argument("--timeout", type=int, default=3600)
    a = parser.parse_args(argv)
    if a.cmd == "templates":
        print(json.dumps(catalog(), ensure_ascii=False, indent=2))
    elif a.cmd == "doctor":
        print(json.dumps(resources(Path.cwd())))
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

        state = run_local(a.path, a.exe, a.mode, a.timeout, check)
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
