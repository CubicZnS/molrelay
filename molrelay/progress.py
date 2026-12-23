"""Incremental progress snapshots from Gaussian log text.

Unlike :mod:`molrelay.glog`, which parses a complete log statically, this module
consumes arbitrary chunks as a monitor reads a growing log.  Complete lines are
handled exactly once and an unfinished trailing line is kept for the next call.
Only values actually printed in the log are reported.
"""

from __future__ import annotations

import math
import re
from typing import Any

from .glog import ERRORS

__all__ = ["Progress", "snapshot_from_text"]

_NUM = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[DdEe][-+]?\d+)?"

_CYCLE = re.compile(r"^\s*Cycle\s+(\d+)\s+Pass\s+\d+")
_SCF_DONE = re.compile(r"SCF Done:\s+E\([^)]*\)\s*=\s*(" + _NUM + r")")
_SCF_CYCLES = re.compile(r"SCF Done:.*?after\s+(\d+)\s+cycles")
_STEP = re.compile(r"^\s*Step number\s+(\d+)\b")
_CONV_HEADER = re.compile(r"^\s*Item\s+Value\s+Threshold\s+Converged\?")
_CONV_ROW = re.compile(
    r"^\s*(Maximum\s+Force|RMS\s+Force|Maximum\s+Displacement|RMS\s+Displacement)"
    r"\s+(" + _NUM + r")\s+(" + _NUM + r")\s+(YES|NO)\b"
)
_FREQUENCIES = re.compile(r"^\s*Frequencies\s+--+\s*(.*)$")
_NORMAL = re.compile(r"^\s*Normal termination of Gaussian\b", re.IGNORECASE)
_ERROR = re.compile(r"^\s*Error termination\b", re.IGNORECASE)
_LINK1 = re.compile(r"\bLink1\b|\bEntering Link 1\b|\(Enter\s+\S*l1\.exe\)")
_STARTING = re.compile(r"Entering Gaussian System|^\s*Initial command:")
_TD = re.compile(
    r"\bTD(?:[-=]|\b)|^\s*Excited State\s+\d+\s*:|"
    r"Excitation energies and oscillator strengths"
)
_IRC = re.compile(r"\bIRC\b")
_JOB_CPU = re.compile(r"Job cpu time:\s*(.*)$", re.IGNORECASE)
_ELAPSED = re.compile(r"Elapsed time:\s*(.*)$", re.IGNORECASE)
_DAYS = re.compile(r"(\d+)\s+days?\b", re.IGNORECASE)
_HOURS = re.compile(r"(\d+)\s+hours?\b", re.IGNORECASE)
_MINUTES = re.compile(r"(\d+)\s+minutes?\b", re.IGNORECASE)
_SECONDS = re.compile(r"(" + _NUM + r")\s+seconds?\b", re.IGNORECASE)

_CONV_FIELDS = (
    "max_force",
    "rms_force",
    "max_displacement",
    "rms_displacement",
)
_CONV_KEYS = {
    "Maximum Force": "max_force",
    "RMS Force": "rms_force",
    "Maximum Displacement": "max_displacement",
    "RMS Displacement": "rms_displacement",
}
_ERROR_PATTERNS = [(code, re.compile(pattern, re.IGNORECASE)) for code, pattern, _ in ERRORS]


def _number(text: str) -> float | None:
    try:
        value = float(text.replace("D", "E").replace("d", "e"))
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _duration(text: str) -> float | None:
    seconds = _SECONDS.search(text)
    if seconds is None:
        return None
    value = _number(seconds.group(1))
    if value is None:
        return None
    total = value
    for pattern, scale in ((_DAYS, 86400.0), (_HOURS, 3600.0), (_MINUTES, 60.0)):
        part = pattern.search(text)
        if part is not None:
            total += int(part.group(1)) * scale
    return total


class Progress:
    """Consume Gaussian log chunks and expose the latest values printed.

    ``changed`` compares the persistent state before and after the most recent
    call; ``updated_lines`` counts the complete lines consumed by that call.
    ``frequency_modes``, ``imaginary_modes`` and ``normal_terminations`` are
    cumulative across the whole log.  Timing values are the most recent ones
    printed.  Call :meth:`flush` when the final line has no newline.
    """

    def __init__(self) -> None:
        self._buffer = ""
        self._diagnoses: set[str] = set()
        self._conv_flags: dict[str, bool] = {}
        self._imaginary = 0
        self._data: dict[str, Any] = {
            "phase": "unknown",
            "scf_cycle": None,
            "scf_energy_hartree": None,
            "optimization_step": None,
            "max_force": None,
            "rms_force": None,
            "max_displacement": None,
            "rms_displacement": None,
            "converged": None,
            "optimization_completed": False,
            "frequency_modes": 0,
            "imaginary_modes": None,
            "normal_terminations": 0,
            "error_termination": False,
            "diagnosis": None,
            "job_cpu_seconds": None,
            "elapsed_seconds": None,
        }
        self._changed = False
        self._updated_lines = 0

    def snapshot(self) -> dict[str, Any]:
        """Return a copy of the latest snapshot; callers may mutate it."""
        result = dict(self._data)
        result["changed"] = self._changed
        result["updated_lines"] = self._updated_lines
        return result

    def update(self, chunk: str) -> dict[str, Any]:
        """Consume one arbitrary chunk and return the current snapshot."""
        before = dict(self._data)
        self._buffer += chunk
        lines = self._buffer.split("\n")
        self._buffer = lines.pop()
        for line in lines:
            self._consume_line(line.removesuffix("\r"))
        self._updated_lines = len(lines)
        self._changed = before != self._data
        return self.snapshot()

    def flush(self) -> dict[str, Any]:
        """Consume text left after the last newline, e.g. at end of file."""
        if not self._buffer:
            self._updated_lines = 0
            self._changed = False
            return self.snapshot()
        before = dict(self._data)
        line = self._buffer
        self._buffer = ""
        self._consume_line(line.removesuffix("\r"))
        self._updated_lines = 1
        self._changed = before != self._data
        return self.snapshot()

    def _set_phase(self, phase: str) -> None:
        if not self._data["error_termination"]:
            self._data["phase"] = phase

    def _note_diagnosis(self, line: str) -> None:
        added = False
        for code, pattern in _ERROR_PATTERNS:
            if code not in self._diagnoses and pattern.search(line):
                self._diagnoses.add(code)
                added = True
                break
        if not added:
            return
        for code, _, _ in ERRORS:
            if code in self._diagnoses:
                self._data["diagnosis"] = code
                return

    def _reset_convergence(self) -> None:
        self._conv_flags.clear()
        for field in _CONV_FIELDS:
            self._data[field] = None
        self._data["converged"] = None

    def _consume_convergence(self, match: re.Match[str]) -> None:
        label = " ".join(match.group(1).split())
        key = _CONV_KEYS[label]
        if len(self._conv_flags) == len(_CONV_FIELDS):
            self._reset_convergence()
        value = _number(match.group(2))
        if value is None:
            return
        self._data[key] = value
        self._conv_flags[key] = match.group(4) == "YES"
        if len(self._conv_flags) == len(_CONV_FIELDS):
            self._data["converged"] = all(self._conv_flags.values())

    def _consume_line(self, line: str) -> None:
        self._note_diagnosis(line)

        if _NORMAL.match(line):
            self._data["normal_terminations"] = int(self._data["normal_terminations"]) + 1
            self._set_phase("finished")
            return
        if _ERROR.match(line):
            self._data["error_termination"] = True
            self._data["phase"] = "error"
            return

        if _LINK1.search(line):
            self._set_phase("link1")

        match = _CYCLE.match(line)
        if match:
            self._data["scf_cycle"] = int(match.group(1))
            self._set_phase("scf")

        match = _SCF_DONE.search(line)
        if match:
            energy = _number(match.group(1))
            if energy is not None:
                self._data["scf_energy_hartree"] = energy
            cycles = _SCF_CYCLES.search(line)
            if cycles is not None:
                self._data["scf_cycle"] = int(cycles.group(1))
            self._set_phase("scf")

        match = _STEP.match(line)
        if match:
            self._data["optimization_step"] = int(match.group(1))
            self._set_phase("optimization")

        if _CONV_HEADER.match(line):
            self._reset_convergence()
            self._set_phase("optimization")

        match = _CONV_ROW.match(line)
        if match:
            self._consume_convergence(match)
            self._set_phase("optimization")

        if "Optimization completed." in line:
            self._data["optimization_completed"] = True
            self._set_phase("optimization")

        if (
            line.lstrip().startswith("GradGrad")
            or "Berny optimization." in line
            or "Search for a local minimum." in line
            or "Search for a transition state." in line
        ):
            self._set_phase("optimization")

        if "Harmonic frequencies" in line or line.lstrip().startswith("Low frequencies"):
            self._set_phase("frequency")

        match = _FREQUENCIES.match(line)
        if match:
            self._set_phase("frequency")
            values: list[float] = []
            for token in re.findall(_NUM, match.group(1)):
                value = _number(token)
                if value is not None:
                    values.append(value)
            self._data["frequency_modes"] = int(self._data["frequency_modes"]) + len(values)
            self._imaginary += sum(value < 0 for value in values)
            self._data["imaginary_modes"] = self._imaginary

        if _IRC.search(line):
            self._set_phase("irc")
        if _TD.search(line):
            self._set_phase("td")
        if _STARTING.search(line):
            self._set_phase("starting")

        match = _JOB_CPU.search(line)
        if match:
            value = _duration(match.group(1))
            if value is not None:
                self._data["job_cpu_seconds"] = value

        match = _ELAPSED.search(line)
        if match:
            value = _duration(match.group(1))
            if value is not None:
                self._data["elapsed_seconds"] = value


def snapshot_from_text(text: str) -> dict[str, Any]:
    """Return one snapshot for a complete log string, with or without a final newline."""
    progress = Progress()
    if text and not text.endswith("\n"):
        text += "\n"
    progress.update(text)
    return progress.snapshot()
