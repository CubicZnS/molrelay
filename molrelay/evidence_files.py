"""Fixed Mac mini reads and integrity-checked, per-job text cache."""

import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

from . import local_results
from .contracts import Artifact
from .transfer import NAMES

TEXT = (
    "job.log",
    "job.gjf",
    "summary.json",
    "report.md",
    *(n for n in NAMES if n.endswith((".fchk", ".cube"))),
)


def fetch(kind: str, target: str) -> bytes:
    if kind not in ("job", "batch", *TEXT) or not re.fullmatch("[0-9a-f]{32}", target):
        raise ValueError("Invalid result reference")
    # Only fixed tokens and a hex ID can reach the remote shell.
    command = (
        '"$HOME/Library/Application Support/MolRelay/venv/bin/python" -IB - '
        + kind
        + " "
        + target
    )
    try:
        return subprocess.run(
            [
                "/usr/bin/ssh",
                "-T",
                "-C",
                "-oBatchMode=yes",
                "-oStrictHostKeyChecking=yes",
                "-oClearAllForwardings=yes",
                "-oConnectTimeout=10",
                "mac-mini",
                command,
            ],
            input=Path(__file__).with_name("mini_evidence.py").read_bytes(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=60,
        ).stdout
    except subprocess.SubprocessError as exc:
        raise OSError("Mac mini evidence unavailable") from exc


def snapshot(kind: str, target: str) -> tuple[dict, dict]:
    data = json.loads(fetch(kind, target))
    view = data["view"]
    if view["id"] != target:
        raise ValueError("Wrong target")
    summaries = {
        k: json.loads(Artifact.model_validate(file).text)
        for k, file in data["summaries"].items()
    }
    return view, summaries


def verified(path: Path, expected: str) -> bool:
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 128_000_000:
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == expected


def read_file(job: str, name: str, required: str | None = None) -> tuple[Path, str]:
    if name not in TEXT or not re.fullmatch("[0-9a-f]{32}", job):
        raise ValueError("Invalid artifact")
    folder = local_results._root() / "evidence-cache" / job
    path = folder / name
    receipt = folder / (name + ".json")
    expected = (local_results._read_json(receipt) or {}).get("sha256", "")
    if expected and (not required or expected == required) and verified(path, expected):
        return path, expected
    local = local_results.local_path(job)
    if local and name in NAMES:
        summary = local_results._read_summary(local) or {}
        expected = summary.get("artifacts", {}).get(name, {}).get("sha256")
        if (
            expected
            and (not required or expected == required)
            and verified(local / name, expected)
        ):
            return local / name, expected
    header, _, data = fetch(name, job).partition(b"\n")
    sha = hashlib.sha256(data).hexdigest()
    if (
        not data
        or len(data) > 128_000_000
        or sha.encode() != header
        or (required and sha != required)
    ):
        raise ValueError("Artifact integrity failure")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
        f.write(data)
    Path(f.name).replace(path)
    local_results._write_json(receipt, {"sha256": sha})
    return path, sha
