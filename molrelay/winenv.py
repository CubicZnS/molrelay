"""Discover a local Gaussian 16W installation and prove its execution environment."""

from __future__ import annotations

import configparser
import os
import re
import shutil
import sys
from pathlib import Path

import psutil

# Locations tried on Windows when the caller did not supply an executable path.
INSTALL_DIRS = ("G16W", "Gaussian16", "Gaussian 16W", "Program Files\\G16W")


def _is_g16(path: Path) -> bool:
    return path.name.lower() == "g16.exe" and path.is_file()


def _default_candidates() -> list[Path]:
    if sys.platform != "win32":
        return []
    candidates = []
    for letter in "CDEFGH":
        root = Path(f"{letter}:\\")
        for name in INSTALL_DIRS:
            candidates.append(root / name / "g16.exe")
    return candidates


def find_gaussian(
    explicit: Path | None = None, candidates: list[Path] | None = None
) -> tuple[Path | None, str | None]:
    """Return (g16.exe, source). An invalid explicit path is an error, not a fallback."""
    if explicit is not None:
        path = Path(explicit)
        if not _is_g16(path):
            raise ValueError("--exe must point to an existing g16.exe")
        return path.resolve(), "explicit"
    configured = os.environ.get("MOLRELAY_G16_EXE")
    if configured:
        path = Path(configured)
        if not _is_g16(path):
            raise ValueError("MOLRELAY_G16_EXE must point to an existing g16.exe")
        return path.resolve(), "MOLRELAY_G16_EXE"
    exedir = os.environ.get("GAUSS_EXEDIR", "").strip('"')
    if exedir and _is_g16(Path(exedir) / "g16.exe"):
        return (Path(exedir) / "g16.exe").resolve(), "GAUSS_EXEDIR"
    for candidate in candidates if candidates is not None else _default_candidates():
        if _is_g16(candidate):
            return candidate.resolve(), "candidate"
    which = shutil.which("g16.exe")
    if which and _is_g16(Path(which)):
        return Path(which).resolve(), "PATH"
    return None, None


def gaussian_env(exe: Path) -> dict[str, str]:
    """Environment required by the Windows Gaussian 16 executable in files mode."""
    root = str(exe.resolve().parent)
    return {
        "GAUSS_EXEDIR": root,
        "PATH": root + os.pathsep + os.environ.get("PATH", ""),
    }


def cubegen_path(exe: Path) -> Path:
    """The cubegen helper beside g16.exe (g16.exe -> cubegen.exe)."""
    return exe.with_name("cubegen" + exe.suffix)


def _configured_scratch(exe: Path) -> Path | None:
    """Read ScratchDir_Path from the g16w.ini beside the executable, when present."""
    ini = exe.parent / "g16w.ini"
    if not ini.is_file():
        return None
    parser = configparser.ConfigParser()
    try:
        parser.read(ini, encoding="utf-8")
    except (OSError, configparser.Error, UnicodeDecodeError):
        return None
    value = parser.get("File", "ScratchDir_Path", fallback="").strip()
    return Path(value) if value else None


def _version(exe: Path) -> str | None:
    """Read the revision from Gaussian's own release notes beside the executable."""
    for path in sorted(exe.parent.glob("release_*.txt")):
        try:
            head = path.read_text(encoding="latin1").splitlines()[0]
        except (OSError, IndexError):
            continue
        match = re.search(r"Gaussian 16\s+Revision\s+([A-Za-z0-9.]+)", head)
        if match:
            return f"Gaussian 16 Revision {match.group(1)}"
    return None


def _writable(directory: Path) -> bool:
    if not directory.is_dir():
        return False
    probe = directory / f".molrelay-write-{os.getpid()}.tmp"
    try:
        with probe.open("xb") as stream:
            stream.write(b"probe")
        probe.unlink()
        return True
    except OSError:
        return False


def discover(explicit: Path | None = None, candidates: list[Path] | None = None) -> dict:
    """Describe a discovered installation without modifying it."""
    exe, source = find_gaussian(explicit, candidates)
    if exe is None:
        return {"found": False, "exe": None, "source": None, "warnings": []}
    scratch = _configured_scratch(exe)
    formchk = exe.parent / "formchk.exe"
    cubegen = cubegen_path(exe)
    warnings: list[str] = []
    if not formchk.is_file():
        warnings.append("formchk.exe not found beside g16.exe")
    if not cubegen.is_file():
        warnings.append("cubegen.exe not found beside g16.exe")
    if scratch is not None and not _writable(scratch):
        warnings.append("configured ScratchDir_Path is not a writable directory")
    return {
        "found": True,
        "exe": str(exe),
        "source": source,
        "version": _version(exe),
        "formchk": str(formchk) if formchk.is_file() else None,
        "cubegen": str(cubegen) if cubegen.is_file() else None,
        "scratch": str(scratch) if scratch else None,
        "g16w_ini": str(exe.parent / "g16w.ini")
        if (exe.parent / "g16w.ini").is_file()
        else None,
        "warnings": warnings,
    }


def resources(folder: Path | None = None) -> dict:
    """Machine limits relevant to admitting a Gaussian job."""
    memory = psutil.virtual_memory()
    return {
        "logical_cpu": os.cpu_count() or 1,
        "physical_cpu": psutil.cpu_count(logical=False) or 0,
        "total_memory_bytes": memory.total,
        "available_bytes": memory.available,
        "free_disk_bytes": shutil.disk_usage(folder or Path.cwd()).free,
    }
