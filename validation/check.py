"""Run from the repository root with python -m validation.check CACHE."""

import csv
import hashlib
import json
import logging
import sys
import urllib.request
from collections import Counter
from pathlib import Path

import cclib
import numpy as np

from molrelay.glog import parse

REV = "fe0f0f7fa4a36e3693a6ec36c5ce6250627bd7cf"
BASE = f"https://raw.githubusercontent.com/cclib/cclib-data/{REV}/Gaussian/Gaussian"
HERE = Path(__file__).parent


def compare(path):
    parsed = parse(path.read_text(encoding="latin1"))
    segments = parsed["sections"]
    row = {"sample": path.name, "state": parsed["status"], "segments": len(segments)}
    try:
        ref = cclib.io.ccread(str(path), loglevel=logging.CRITICAL)
        if ref is None:
            raise ValueError
    except (ValueError, IndexError, AttributeError, AssertionError, StopIteration) as exc:
        row["reference"] = type(exc).__name__
        return row
    row["reference"] = "parsed"

    def last(key):
        return next((s[key] for s in reversed(segments) if s.get(key)), [])

    def check(key, a, b, atol):
        if len(b):
            row[key] = (
                "match"
                if np.shape(a) == np.shape(b) and np.allclose(a, b, atol=atol, rtol=0)
                else "different"
            )

    energies = getattr(ref, "scfenergies", [])
    if len(energies):
        check(
            "last_scf",
            last("scf_hartree")[-1:],
            cclib.parser.utils.convertor(energies[-1:], "eV", "hartree"),
            1e-6,
        )
    check("frequencies", last("frequencies_cm_inverse"), getattr(ref, "vibfreqs", []), 0.001)
    check("ir", last("ir_km_mol"), getattr(ref, "vibirs", []), 0.001)
    check(
        "mulliken",
        last("mulliken_e"),
        getattr(ref, "atomcharges", {}).get("mulliken", []),
        1e-5,
    )
    if hasattr(ref, "atomcoords") and len(ref.atomcoords):
        check(
            "geometry",
            [a[1:] for a in last("geometry_atomic_number_angstrom")],
            ref.atomcoords[-1],
            1e-5,
        )
    return row


def main(folder):
    folder.mkdir(exist_ok=True, parents=True)
    rows = []
    for name, expected in json.loads((HERE / "sources.json").read_text()).items():
        path = folder / name
        if not path.exists():
            with urllib.request.urlopen(
                BASE + name.replace("_", "/", 1), timeout=60
            ) as response:
                raw = response.read(2_000_000)
            if hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError(name)
            path.write_bytes(raw)
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(name)
        rows.append(compare(path))
    keys = [
        "sample",
        "state",
        "segments",
        "reference",
        "last_scf",
        "frequencies",
        "ir",
        "mulliken",
        "geometry",
    ]
    with (folder / "comparison.csv").open("w", newline="", encoding="utf8") as out:
        writer = csv.DictWriter(out, keys, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for key in keys[1:]:
        print(key, Counter(r.get(key, "unavailable") for r in rows))
    baseline = HERE / "comparison.csv"
    if baseline.exists() and baseline.read_bytes() != (folder / "comparison.csv").read_bytes():
        sys.exit("Comparison changed. Review the CSV diff.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
