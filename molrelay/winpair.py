"""Read local Windows topology and memory without altering machine policy."""

import ctypes
import json
import re
import struct
import sys
import time
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

import psutil

from .contracts import WINDOWS_SLOTS, Claim


def partition(
    topology: list[tuple[int, int, int]], allowed: list[int], worker: str, threads: int
) -> list[int]:
    """Divide whole cores, retaining the last logical CPU for Gaussian 16W."""
    physical: dict[tuple[int, int], list[int]] = defaultdict(list)
    for logical, core, efficiency in topology:
        physical[efficiency, core].append(logical)
    if not allowed or sorted(allowed) != sorted(cpu for cpu, _, _ in topology):
        return allowed
    groups: dict[tuple[int, int], list[list[int]]] = defaultdict(list)
    for (efficiency, _), siblings in sorted(physical.items()):
        groups[efficiency, len(siblings)].append(siblings)
    if any(len(group) % 2 for group in groups.values()):
        return allowed
    slot = WINDOWS_SLOTS.index(worker)
    mask = sorted(cpu for group in groups.values() for pair in group[slot::2] for cpu in pair)
    if len(mask) < threads:
        return allowed
    # 16W A.03 crashes in g16 and its links when the highest CPU is
    # excluded. Keep that core available without splitting SMT siblings.
    last = max(allowed)
    shared = next(siblings for siblings in physical.values() if last in siblings)
    return sorted(set(mask).union(shared))


def topology() -> list[tuple[int, int, int]]:
    # SYSTEM_CPU_SET_INFORMATION has a variable record size. Only group 0
    # is supported by the workstation's single-group affinity mask.
    if sys.platform != "win32":
        return []
    data = ctypes.create_string_buffer(8192)
    size = ctypes.c_uint()
    if not ctypes.windll.kernel32.GetSystemCpuSetInformation(
        data, len(data), ctypes.byref(size), None, 0
    ):
        return []
    result = []
    offset = 0
    while offset < size.value:
        length, kind, _, group, logical, core, _, _, efficiency = struct.unpack_from(
            "<IIIH5B", data, offset
        )
        if group or kind or length < 19 or offset + length > size.value:
            return []
        result.append((logical, core, efficiency))
        offset += length
    return result


@contextmanager
def slot_affinity(worker: str, threads: int):
    """Child processes inherit the slot mask. Never retarget an existing Gaussian PID."""
    process = psutil.Process()
    try:
        original = process.cpu_affinity()
        mask = partition(topology(), original, worker, threads)
        if mask != original:
            process.cpu_affinity(mask)
    except (OSError, psutil.Error, ValueError, AttributeError):
        print("Slot placement unavailable, using OS scheduling", file=sys.stderr, flush=True)
        yield
        return
    if mask == original:
        yield
        return
    print(f"{worker} logical CPUs: {mask}", file=sys.stderr, flush=True)
    try:
        yield
    finally:
        process.cpu_affinity(original)


def commit_free() -> int:
    """GetPerformanceInfo returns counts in native pages, including the pagefile."""

    class PerformanceInfo(ctypes.Structure):
        _fields_ = [
            ("size", ctypes.c_uint32),
            ("total", ctypes.c_size_t),
            ("limit", ctypes.c_size_t),
            ("peak", ctypes.c_size_t),
            ("physical", ctypes.c_size_t),
            ("available", ctypes.c_size_t),
            ("cache", ctypes.c_size_t),
            ("kernel", ctypes.c_size_t * 3),
            ("page_size", ctypes.c_size_t),
            ("counts", ctypes.c_uint32 * 3),
        ]

    if sys.platform != "win32":
        raise OSError("Windows commit accounting requires Windows")
    info = PerformanceInfo()
    if not ctypes.windll.psapi.GetPerformanceInfo(ctypes.byref(info), ctypes.sizeof(info)):
        raise OSError("Cannot measure Windows commit headroom")
    return max(0, (info.limit - info.total) * info.page_size)


def _verified_process(proc: psutil.Process, folder: Path) -> bool:
    try:
        return Path(proc.cwd()) == folder
    except psutil.AccessDenied:
        # During a rolling session change, only the older session may be
        # able to verify cwd. Never trust a reported byte count or PID alone.
        proof = folder.parent.parent / "handover-processes.json"
        try:
            if not 0 <= time.time() - proof.stat().st_mtime <= 10:
                return False
            with proof.open("rb") as source:
                record = json.loads(source.read(4096))
            return (
                record["attempt"] == folder.parent.name
                and record["processes"][str(proc.pid)] == proc.create_time()
            )
        except (OSError, KeyError, ValueError, TypeError, psutil.Error):
            return False


def peer_usage(root: Path, worker: str) -> tuple[str | None, int]:
    """Helpers can outlive their parent. Count only the peer's exact task directory."""
    peer = WINDOWS_SLOTS[1 - WINDOWS_SLOTS.index(worker)]
    for pending in root.parent.glob("*/pending.json"):
        try:
            claim = Claim.model_validate_json(pending.read_bytes())
        except (ValueError, OSError):
            continue
        if claim.worker != peer or claim.engine != "gaussian-v1":
            continue
        folder = pending.parent / claim.attempt / "run"
        used = 0
        for proc in psutil.process_iter(["name"]):
            try:
                name = (proc.info["name"] or "").lower()
                if re.fullmatch(
                    r"(?:g16|l[0-9]+|formchk|cubegen)\.exe", name
                ) and _verified_process(proc, folder):
                    used += proc.memory_info().private
            except (psutil.Error, OSError):
                continue
        return claim.attempt, used
    return None, 0


def commit_snapshot(root: Path, worker: str) -> tuple[int, str | None, int]:
    # Bracket the peer sample so memory released mid-scan cannot be credited twice.
    before = commit_free()
    attempt, used = peer_usage(root, worker)
    return min(before, commit_free()), attempt, used
