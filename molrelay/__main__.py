"""Operator and worker entry points."""

import argparse
import getpass
import json
import os
import sys
import time
from importlib.util import find_spec
from pathlib import Path

import uvicorn
from pydantic import TypeAdapter, ValidationError

from . import __version__
from .client import Client, Rejected, export
from .contracts import Id, Job, Result, Strict, Submission, plan, uid
from .controller import create_app
from .local import calculate
from .worker import work


def local_store() -> Path:
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"]) / "MolRelay"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "MolRelay"
    return Path.home() / ".local" / "share" / "molrelay"


def prompt(role: str) -> str:
    if not sys.stdin.isatty():
        raise ValueError("Start from an interactive terminal")
    value = getpass.getpass(f"{role} passphrase (hidden): ")
    if (
        not value.isascii()
        or not value.isprintable()
        or value != value.strip()
        or len(value) < 24
    ):
        raise ValueError("Use 24+ random printable ASCII characters without surrounding spaces")
    return value


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="molrelay")
    p.add_argument("--version", action="version", version=__version__)
    commands = p.add_subparsers(dest="cmd", required=True)
    for name in (
        "plan",
        "demo",
        "serve",
        "worker",
        "submit",
        "run",
        "status",
        "cancel",
        "fetch",
        "list",
        "nodes",
        "doctor",
    ):
        cmd = commands.add_parser(name)
        if name in ("plan", "demo", "submit", "run"):
            cmd.add_argument("request", nargs="?")
            cmd.add_argument("--smiles")
            cmd.add_argument("--samples", type=int, default=64)
        if name in ("submit", "run"):
            cmd.add_argument(
                "--id", help="Reuse this submission ID after an ambiguous response"
            )
        if name in ("status", "cancel", "fetch"):
            cmd.add_argument("id")
        if name in ("demo", "fetch", "run"):
            cmd.add_argument("--out", type=Path)
        if name in ("serve", "worker"):
            cmd.add_argument("--data", type=Path, default=local_store())
        if name == "serve":
            cmd.add_argument("--port", type=int, default=8731)
        if name == "worker":
            cmd.add_argument("--name", default="win01")
            cmd.add_argument("--once", action="store_true")
            cmd.add_argument(
                "--engine", choices=("screen-v1", "gaussian-v1"), default="screen-v1"
            )
            cmd.add_argument("--exe", type=Path)
            cmd.add_argument("--mode", choices=("files", "stdio"), default="files")
            cmd.add_argument("--timeout", type=int, default=3600)
        if name not in ("serve", "demo", "plan", "doctor"):
            cmd.add_argument("--url", default="http://127.0.0.1:8731")
    return p


def show(value):
    print(json.dumps(value, ensure_ascii=False, indent=2), flush=True)


def collect(api: Client, id: str, dest: Path | None):
    path = dest or Path("results") / id
    result = Result.model_validate(api.request(f"/jobs/{id}/result"))
    export(result, path)
    if "job.gjf" in result.files:
        from .glog import analyze
        from .qreport import xyz_text
        from .transfer import fetch_files

        summary = json.loads(result.files["summary.json"].text)
        fetch_files(api, id, path, summary["artifacts"])
        parsed = analyze(path / "job.log", path / "analysis", summary["analysis"]["target"])
        (path / "request.json").write_text(
            json.dumps(summary["job"], allow_nan=False, indent=2) + "\n", encoding="utf-8"
        )
        if "execution" in summary:
            (path / "execution.json").write_text(
                json.dumps(summary["execution"], allow_nan=False, indent=2) + "\n",
                encoding="utf-8",
            )
        sections = parsed.get("sections") or []
        xyz = xyz_text(sections[-1]) if sections else None
        if xyz:
            (path / "optimized.xyz").write_text(xyz, encoding="ascii")
    show(
        {
            "id": id,
            "output": str(path.resolve()),
            "files": sorted(p.name for p in path.iterdir()),
        }
    )


def demo(job: Job, dest: Path | None):
    job_id, result = calculate(job)
    path = dest or Path("results") / job_id
    export(result, path)
    show(
        {
            "id": job_id,
            "output": str(path.resolve()),
            "files": sorted(p.name for p in path.iterdir()),
        }
    )


def main():
    if sys.argv[1:2] == ["quantum"]:
        from .quantum import cli

        cli(sys.argv[2:], prompt)
        return
    args = parser().parse_args()
    cmd = args.cmd
    if cmd == "doctor":
        from .winenv import discover

        gaussian = discover()
        show(
            {
                "python": sys.version.split()[0],
                "platform": sys.platform,
                "rdkit": find_spec("rdkit") is not None,
                "default_store": str(local_store()),
                "gaussian_found": gaussian["found"],
                "gaussian": gaussian,
            }
        )
        return
    if cmd in ("plan", "demo", "submit", "run"):
        if (args.request is not None and args.smiles is not None) or args.smiles == "":
            raise ValueError("Supply one request or --smiles")
        text = args.request or ("aspirin" if cmd == "demo" else "")
        job = (
            Job(smiles=args.smiles, samples=args.samples)
            if args.smiles
            else plan(text, args.samples)
        )
        show(job.model_dump())
        if cmd == "plan":
            return
        if cmd == "demo":
            demo(job, args.out)
            return
    if cmd == "serve":
        operator = prompt("Operator")
        worker = prompt("Worker")
        app = create_app(args.data / "queue.sqlite", operator, worker)
        uvicorn.run(
            app,
            host="127.0.0.1",
            port=args.port,
            access_log=False,
            proxy_headers=False,
            ws="none",
            limit_concurrency=32,
        )
        return
    if cmd == "worker":
        api = Client(args.url, prompt("Worker"))
        if args.engine == "gaussian-v1":
            from .gworker import work as work_gaussian
            from .winenv import find_gaussian

            exe = args.exe
            if exe is None:
                exe, _ = find_gaussian()
            if exe is None:
                raise ValueError("Gaussian 16W not found; pass --exe or set GAUSS_EXEDIR")
            if not 1 <= args.timeout <= 604800:
                raise ValueError("Choose a timeout of 1 second to 7 days")
            work_gaussian(
                api, args.data / "worker", args.name, exe, args.mode, args.timeout, args.once
            )
            return
        if not find_spec("rdkit"):
            raise RuntimeError("Install requirements-worker.txt before claiming work")
        work(api, args.data / "worker", args.name, args.once)
        return
    api = Client(args.url, prompt("Operator"))
    if cmd in ("list", "nodes"):
        show(api.request("/jobs" if cmd == "list" else "/nodes"))
        return
    if cmd in ("submit", "run"):
        body = Submission(id=args.id or uid(), job=job)
        print(f"Submission ID: {body.id}", file=sys.stderr, flush=True)
        status = api.request("/jobs", body)
        show(status)
        if cmd == "submit":
            return
        while status["state"] in ("queued", "running"):
            time.sleep(3)
            status = api.request(f"/jobs/{body.id}")
            if status["stale"]:
                raise RuntimeError("Worker heartbeat overdue. Check status before retrying.")
        if status["state"] != "succeeded":
            show(status)
            raise RuntimeError("No successful output")
        collect(api, body.id, args.out)
        return
    id = TypeAdapter(Id).validate_python(args.id)
    if cmd == "status":
        show(api.request(f"/jobs/{id}"))
    elif cmd == "cancel":
        show(api.request(f"/jobs/{id}/cancel", Strict()))
    elif cmd == "fetch":
        collect(api, id, args.out)


if __name__ == "__main__":
    try:
        main()
    except ValidationError:
        sys.exit("Invalid input or damaged result. Check job fields, IDs and file hashes.")
    except (ValueError, RuntimeError, Rejected) as exc:
        sys.exit(str(exc))
    except FileExistsError:
        sys.exit("Output directory already exists. Choose a new --out path.")
    except OSError as exc:
        sys.exit(
            f"Connection or storage failure ({type(exc).__name__}). Check the endpoint and disk."
        )
    except KeyboardInterrupt:
        sys.exit(130)
