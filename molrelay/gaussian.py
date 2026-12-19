"""Local-only Gaussian 16W qualification. The HTTP worker cannot launch this module."""

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

WATER = """%chk=water.chk
%nprocshared=2
%mem=1GB
#p B3LYP/6-31G(d) Opt Freq Int=UltraFine

MolRelay H2O qualification

0 1
O  0.000000  0.000000  0.000000
H  0.758602  0.000000  0.504284
H -0.758602  0.000000  0.504284

"""


def number(value: str) -> float:
    n = float(value.replace("D", "E"))
    if not math.isfinite(n):
        raise ValueError("Nonfinite value")
    return n


def inspect_log(text: str) -> dict:
    """Validate one neutral H2O opt/freq log, including the final Link1 step."""
    if "Error termination" in text or not re.search(
        r"Normal termination of Gaussian 16[^\n]*\s*\Z", text
    ):
        raise ValueError("Error termination or incomplete final step")
    if set(re.findall(r"^\s*Stoichiometry\s+(\S+)", text, re.MULTILINE)) != {"H2O"} or set(
        re.findall(r"Charge\s*=\s*(-?\d+)\s+Multiplicity\s*=\s*(\d+)", text)
    ) != {("0", "1")}:
        raise ValueError("Expected neutral singlet water")
    opt = text.find("Optimization completed.")
    modes = list(re.finditer(r"^\s*Frequencies --[ \t]+([^\n]+)", text, re.MULTILINE))
    if len(modes) != 1 or opt < 0 or modes[0].start() <= opt:
        raise ValueError("Expected one optimization followed by three frequencies")
    frequencies = [number(s) for s in modes[0][1].split()]
    if len(frequencies) != 3 or min(frequencies) <= 0:
        raise ValueError("Missing, imaginary or zero water mode")
    energies = re.findall(r"SCF Done:\s+E\(([^)]+)\)\s*=\s*(\S+)", text[: modes[0].start()])
    if not energies:
        raise ValueError("Missing SCF energy")
    thermal = re.findall(
        r"Sum of electronic and thermal Free Energies=\s*(\S+)", text[modes[0].end() :]
    )
    if len(thermal) != 1:
        raise ValueError("Missing or ambiguous thermal result")
    return {
        "formula": "H2O",
        "method": energies[-1][0],
        "scf_hartree": number(energies[-1][1]),
        "frequencies_cm_inverse": frequencies,
        "gibbs_hartree": number(thermal[0]),
        "imaginary_modes": 0,
    }


def prepare(folder: Path):
    folder.mkdir(parents=True, mode=0o700, exist_ok=False)
    (folder / "water.gjf").write_bytes(WATER.encode("ascii"))


def qualify(folder: Path) -> dict:
    log = folder / "water.log"
    if log.stat().st_size > 16_000_000:
        raise ValueError("Unexpectedly large water log")
    text = log.read_text(encoding="ascii", errors="replace")
    data = inspect_log(text)
    if (
        "MolRelay H2O qualification" not in text
        or data["method"].upper() != "RB3LYP"
        or not re.search(r"(?i)B3LYP/6-31G\(d\)", text)
    ):
        raise ValueError("Not the MolRelay B3LYP/6-31G(d) probe")
    chk = folder / "water.chk"
    if not chk.is_file() or chk.stat().st_size == 0:
        raise ValueError("Missing or empty checkpoint")
    data["checkpoint_bytes"] = chk.stat().st_size
    return data


def launch(folder: Path, exe: Path, mode: str):
    if (
        sys.platform != "win32"
        or not exe.is_absolute()
        or exe.name.lower() != "g16.exe"
        or not exe.is_file()
    ):
        raise ValueError("Expected a locally verified absolute path to Gaussian 16W g16.exe")
    prepare(folder)
    (folder / "scratch").mkdir()
    env = {**os.environ, "GAUSS_SCRDIR": str((folder / "scratch").resolve())}
    # Candidate interfaces only. Select the one documented for this installation.
    with (
        (folder / "water.gjf").open("rb") as source,
        (folder / "console.txt").open("xb") as console,
    ):
        if mode == "stdio":
            with (folder / "water.log").open("xb") as log:
                subprocess.run(
                    [str(exe)],
                    stdin=source,
                    stdout=log,
                    stderr=console,
                    cwd=folder,
                    env=env,
                    check=True,
                    timeout=900,
                )
        else:
            subprocess.run(
                [str(exe), "water.gjf", "water.log"],
                stdin=subprocess.DEVNULL,
                stdout=console,
                stderr=console,
                cwd=folder,
                env=env,
                check=True,
                timeout=900,
            )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["prepare", "check", "launch", "inspect"])
    p.add_argument(
        "path", type=Path, help="New run folder, existing check folder or a log for inspect"
    )
    p.add_argument("--exe", type=Path)
    p.add_argument("--mode", choices=["files", "stdio"])
    p.add_argument("--delay", type=int, choices=range(121), metavar="SECONDS", default=0)
    args = p.parse_args()
    if args.action == "prepare":
        prepare(args.path)
        print("Input prepared. No calculation performed.")
        return
    if args.action == "inspect":
        if args.path.stat().st_size > 16_000_000:
            raise ValueError("Unexpectedly large log")
        data = inspect_log(args.path.read_text(encoding="ascii", errors="replace"))
        data["scope"] = "log only"
    else:
        if args.action == "launch":
            if not args.exe or not args.mode:
                p.error("launch requires --exe and --mode")
            print("Starting a local water calculation after the selected delay.", flush=True)
            time.sleep(args.delay)
            launch(args.path, args.exe, args.mode)
        data = qualify(args.path)
        (args.path / "validation.json").write_text(
            json.dumps(data, indent=2) + "\n", encoding="utf-8"
        )
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    try:
        main()
    except subprocess.TimeoutExpired:
        sys.exit("Timed out. Inspect Gaussian child processes before any retry.")
    except subprocess.CalledProcessError:
        sys.exit("Nonzero exit. Inspect local console and log before any retry.")
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
