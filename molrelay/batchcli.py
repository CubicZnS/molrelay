"""Operator-side research batch builder and CLI (batch-v1)."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

from .batches import MAX_STEPS, Batch, BatchStep, Budget
from .client import Client, download_result
from .contracts import Strict, uid
from .deck import Quantum
from .drawing import drawing, to_job
from .planner import PlanError
from .templates import preflight

MAX_CONFORMERS = 24
SDF_LIMIT = 4 * 1024 * 1024
BATCH_JSON_LIMIT = 1_500_000


def choose_records(spec: str | None, count: int) -> list[int]:
    """Parse 1-based SDF record selections such as 1,3-5."""
    if spec is None:
        return list(range(1, count + 1))
    if not spec.strip():
        raise ValueError("Choose SDF records like 1,3-5")
    chosen: list[int] = []
    for part in spec.split(","):
        match = re.fullmatch(r"\s*(\d+)(?:\s*-\s*(\d+))?\s*", part)
        if not match:
            raise ValueError("Choose SDF records like 1,3-5")
        start = int(match[1])
        end = int(match[2] or start)
        if start < 1 or end < start or end > count:
            raise ValueError(f"SDF record selection is outside 1-{count}")
        chosen.extend(range(start, end + 1))
    if not chosen or len(set(chosen)) != len(chosen):
        raise ValueError("Choose each SDF record once")
    return chosen


def split_sdf(text: str) -> list[str]:
    """Split an SDF by its explicit record terminator, without dropping records."""
    if "\x00" in text or len(text.encode()) > SDF_LIMIT:
        raise PlanError("SDF 必须为不超过 4 MiB 的 UTF-8 文本。")
    records: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        if line.strip() == "$$$$":
            if any(item.strip() for item in current):
                records.append("\n".join(current))
            current = []
        else:
            current.append(line)
    if any(item.strip() for item in current):
        records.append("\n".join(current))
    return records


def mol_block(record: str) -> str:
    """Keep the MOL block of one SDF record and drop its property fields."""
    lines = record.splitlines()
    for index, line in enumerate(lines):
        if line.strip() == "M  END":
            return "\n".join(lines[: index + 1]) + "\n"
    raise PlanError("SDF 记录缺少 M  END，无法确认完整分子。")


def from_sdf(
    path: Path, records: str | None, embed: bool, options: dict
) -> list[tuple[str, Quantum]]:
    """Read selected records; 3D source coordinates are never silently replaced."""
    return from_sdf_text(path.read_text(encoding="utf-8-sig"), records, embed, options)


def from_sdf_text(
    text: str, records: str | None, embed: bool, options: dict
) -> list[tuple[str, Quantum]]:
    blocks = split_sdf(text)
    if not blocks:
        raise PlanError("SDF 中没有分子记录。")
    chosen = choose_records(records, len(blocks))
    candidates: list[tuple[str, Quantum]] = []
    for record in chosen:
        model = drawing("mol", mol_block(blocks[record - 1]), not embed)
        if "charge" in options and options["charge"] != model["charge"]:
            raise PlanError("设置电荷与 SDF 记录的形式电荷不一致。")
        job = to_job(model, {**options, "charge": model["charge"]})
        preflight(job, "graph")
        candidates.append((f"r{record:03d}", job))
    return candidates


def from_conformers(
    smiles: str, count: int, seed: int, options: dict
) -> list[tuple[str, Quantum]]:
    """Embed several ETKDGv3 candidate geometries; no MMFF or energy ranking."""
    base = drawing("smiles", smiles)
    return conformers_from_model(base, count, seed, options)


def conformers_from_model(
    base: dict, count: int, seed: int, options: dict
) -> list[tuple[str, Quantum]]:
    """Embed candidate conformers from one validated structure-v1 model."""
    from rdkit import Chem, rdBase
    from rdkit.Chem import rdDistGeom

    if not 1 <= count <= MAX_CONFORMERS:
        raise ValueError(f"Choose 1-{MAX_CONFORMERS} candidate conformers")
    if options.get("charge", base["charge"]) != base["charge"]:
        raise PlanError("设置电荷与源图形式电荷不一致。")
    options = {**options, "charge": base["charge"]}
    mol = Chem.MolFromMolBlock(base["graph"], removeHs=False)
    if mol is None:
        raise PlanError("无法创建多构象搜索的分子图。")
    mol.RemoveAllConformers()
    params = rdDistGeom.ETKDGv3()
    params.randomSeed = seed
    params.maxIterations = 200
    params.timeout = 30
    params.pruneRmsThresh = -1.0
    with rdBase.BlockLogs():
        ids = list(rdDistGeom.EmbedMultipleConfs(mol, numConfs=count, params=params))
    if not ids:
        raise PlanError("未生成候选构象，请改用单构象或经核对的 XYZ。")
    candidates: list[tuple[str, Quantum]] = []
    for index, conf in enumerate(ids, 1):
        block = Chem.MolToMolBlock(mol, confId=conf, forceV3000=True)
        model = drawing("mol", block, True)
        job = to_job(model, options)
        preflight(job, "graph")
        candidates.append((f"c{index:03d}", job))
    return candidates


def build_batch(
    candidates: list[tuple[str, Quantum]],
    *,
    batch_id: str | None = None,
    label: str = "",
    max_parallel: int = 1,
    max_jobs: int | None = None,
    follow_basis: str | None = None,
    follow_npa: bool = True,
) -> Batch:
    """Build explicit fixed steps and optional geometry-derived SP followers."""
    if not candidates or len(candidates) > MAX_STEPS:
        raise ValueError(f"A batch needs 1-{MAX_STEPS} candidate steps")
    steps: list[BatchStep] = []
    for key, job in candidates:
        steps.append(BatchStep(key=key, job=job))
        if follow_basis:
            child = Quantum.model_validate(
                {
                    **job.model_dump(),
                    "task": "sp",
                    "basis": follow_basis,
                    "final_basis": None,
                    "npa": follow_npa,
                }
            )
            preflight(child, "xyz")
            steps.append(
                BatchStep(
                    key=key + "-sp",
                    job=child,
                    after=[key],
                    geometry_from=key,
                )
            )
    if max_jobs is None:
        max_jobs = len(steps)
    if len(steps) > max_jobs:
        raise ValueError("max_jobs 小于已生成的步骤数。")
    return Batch(
        id=batch_id or uid(),
        label=label[:120],
        budget=Budget(max_jobs=max_jobs, max_parallel=max_parallel),
        steps=steps,
    )


def batch_summary(batch: Batch) -> dict:
    return {
        "id": batch.id,
        "label": batch.label,
        "steps": len(batch.steps),
        "budget": batch.budget.model_dump(),
        "tasks": sorted({step.job.task for step in batch.steps}),
        "dependencies": sum(bool(step.after) for step in batch.steps),
    }


def _write_batch(batch: Batch, output: Path) -> dict:
    text = batch.model_dump_json(indent=2) + "\n"
    if len(text.encode()) > BATCH_JSON_LIMIT:
        raise ValueError("Batch JSON is too large for the controller's request limit")
    output.write_text(text, encoding="utf-8")
    return {**batch_summary(batch), "out": str(output)}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="molrelay batch")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="write a reviewed batch JSON without contacting the queue")
    source = b.add_mutually_exclusive_group(required=True)
    source.add_argument("--sdf", type=Path)
    source.add_argument("--smiles")
    b.add_argument("--records", help="1-based SDF selection, e.g. 1,3-5 (default: all)")
    b.add_argument("--conformers", type=int)
    b.add_argument("--seed", type=int, default=1729)
    b.add_argument(
        "--embed",
        action="store_true",
        help="embed 2D SDF records instead of using 3D source coordinates",
    )
    b.add_argument("--task", default="optfreq")
    b.add_argument("--method", default="B3LYP")
    b.add_argument("--basis", default="6-31G(d)")
    b.add_argument("--final-basis")
    b.add_argument("--solvent")
    b.add_argument("--charge", type=int)
    b.add_argument("--multiplicity", type=int, default=1)
    b.add_argument("--cores", type=int, default=2)
    b.add_argument("--memory-gb", type=int, default=2)
    b.add_argument("--npa", action="store_true")
    b.add_argument(
        "--cubes",
        choices=("none", "density", "frontier", "density+frontier"),
        default="none",
        help="request fixed electron-density and/or frontier-orbital cube files",
    )
    b.add_argument("--follow-basis", help="add one geometry-derived SP follower per candidate")
    b.add_argument("--parallel", type=int, default=1)
    b.add_argument("--max-jobs", type=int)
    b.add_argument("--id")
    b.add_argument("--label", default="")
    b.add_argument("--out", type=Path, required=True)

    for name in ("submit", "status", "cancel", "wait", "fetch"):
        c = sub.add_parser(name)
        c.add_argument("--url", default="http://127.0.0.1:8731")
        if name == "submit":
            c.add_argument("path", type=Path)
        else:
            c.add_argument("id")
        if name == "wait":
            c.add_argument("--interval", type=float, default=3.0)
        if name == "fetch":
            c.add_argument("--out", type=Path, required=True)
    cf = sub.add_parser(
        "conformers", help="summarize relative free energies from a fetched conformer batch"
    )
    cf.add_argument("path", type=Path)
    cf.add_argument("--out", type=Path, required=True)
    cf.add_argument(
        "--steps",
        help="comma-separated candidate step keys (default: every root optfreq step)",
    )
    cf.add_argument(
        "--degeneracy",
        action="append",
        default=[],
        metavar="KEY=N",
        help="explicit g for a distinct-group representative; repeatable",
    )
    cf.add_argument("--rmsd-tolerance", type=float, default=0.05)
    cf.add_argument("--duplicate-energy-tol-kcal", type=float, default=0.1)
    ex = sub.add_parser(
        "explain", help="build a grounded digest and explain a fetched batch with an LLM"
    )
    ex.add_argument("path", type=Path)
    ex.add_argument("--out", type=Path, required=True)
    ex.add_argument("--endpoint")
    ex.add_argument("--model")
    ex.add_argument("--digest-only", action="store_true")
    sub.add_parser("list").add_argument("--url", default="http://127.0.0.1:8731")
    return p


def fetch_batch(api: Client, id: str, out: Path) -> dict:
    view = api.request(f"/batches/{id}")
    if view["state"] == "open":
        raise ValueError("Batch is still open. Use batch wait first.")
    out.mkdir(parents=True, exist_ok=False)
    downloaded: list[str] = []
    for step in view["steps"]:
        if step["state"] != "succeeded":
            continue
        download_result(api, step["job_id"], out / step["key"])
        downloaded.append(step["key"])
    (out / "batch.json").write_text(
        json.dumps(view, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {
        "id": view["id"],
        "state": view["state"],
        "out": str(out),
        "downloaded": downloaded,
        "missing": view["missing"],
    }


def cli(argv, prompt):
    args = parser().parse_args(argv)
    if args.cmd == "explain":
        from . import explain

        digest = explain.digest_from_folder(args.path)
        settings = explain.load_llm_settings()
        if args.endpoint:
            settings["endpoint"] = args.endpoint
        if args.model:
            settings["model"] = args.model
        settings = explain.checked_settings(settings["endpoint"], settings["model"])
        args.out.mkdir(parents=True, exist_ok=False)
        (args.out / "digest.json").write_text(
            json.dumps(digest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        summary = {
            "batch": digest["batch"]["id"],
            "state": digest["batch"]["state"],
            "coverage": digest["coverage"],
            "conformer_v1": (digest.get("conformer_v1") or {}).get("status"),
            "eligible_subset": (digest.get("eligible_subset") or {}).get("status"),
            "symmetry_diagnostics": digest.get("symmetry_diagnostics") is not None,
            "out": str(args.out),
        }
        if args.digest_only:
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return
        api_key = os.environ.get("MOLRELAY_LLM_API_KEY") or explain.read_api_key()
        if not api_key:
            raise ValueError(
                "No LLM API key: set MOLRELAY_LLM_API_KEY or save a key in the panel settings."
            )
        record = explain.analyze_digest(digest, settings, api_key)
        (args.out / "llm-analysis.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (args.out / "llm-analysis.md").write_text(
            explain.analysis_markdown(digest, record), encoding="utf-8"
        )
        summary.update(
            {
                "model": record["model"],
                "text_chars": len(record["text"]),
                "files": sorted(path.name for path in args.out.iterdir()),
            }
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return
    if args.cmd == "conformers":
        from .conformers import parse_degeneracy, summarize, write_report

        keys = None
        if args.steps:
            keys = [part.strip() for part in args.steps.split(",") if part.strip()]
        result = summarize(
            args.path,
            keys,
            parse_degeneracy(args.degeneracy),
            args.rmsd_tolerance,
            args.duplicate_energy_tol_kcal,
        )
        paths = write_report(result, args.out)
        print(
            json.dumps(
                {
                    "batch": result["batch"]["id"],
                    "status": result["status"],
                    "out": str(args.out),
                    "files": [path.name for path in paths],
                    "ranking": [
                        {
                            "rank": row["rank"],
                            "representative": row["representative"],
                            "delta_g_kj_mol": row["delta_g_kj_mol"],
                            "weight_percent": row["weight_percent"],
                        }
                        for row in result["ranking"]
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        if result["status"] != "complete":
            sys.exit(2)
        return
    if args.cmd == "build":
        options = {
            "task": args.task,
            "method": args.method,
            "basis": args.basis,
            "final_basis": args.final_basis,
            "solvent": args.solvent,
            "multiplicity": args.multiplicity,
            "cores": args.cores,
            "memory_gb": args.memory_gb,
            "npa": args.npa,
            "cubes": args.cubes,
        }
        if args.charge is not None:
            options["charge"] = args.charge
        if args.sdf is not None:
            if args.conformers is not None:
                raise ValueError("--conformers is only for --smiles")
            candidates = from_sdf(args.sdf, args.records, args.embed, options)
            label = args.label or args.sdf.name
        else:
            if args.records is not None or args.embed:
                raise ValueError("--records/--embed are only for --sdf")
            if args.conformers is None:
                raise ValueError("--smiles requires --conformers")
            candidates = from_conformers(args.smiles, args.conformers, args.seed, options)
            label = args.label or "SMILES conformers"
        batch = build_batch(
            candidates,
            batch_id=args.id,
            label=label,
            max_parallel=args.parallel,
            max_jobs=args.max_jobs,
            follow_basis=args.follow_basis,
        )
        print(json.dumps(_write_batch(batch, args.out), ensure_ascii=False, indent=2))
        return
    api = Client(args.url, prompt("Operator"))
    if args.cmd == "list":
        print(json.dumps(api.request("/batches"), ensure_ascii=False, indent=2))
        return
    if args.cmd == "submit":
        batch = Batch.model_validate_json(args.path.read_bytes())
        for step in batch.steps:
            preflight(step.job, "xyz")
        print(batch.id, flush=True)
        print(json.dumps(api.request("/batches", batch), ensure_ascii=False, indent=2))
        return
    if args.cmd == "status":
        print(json.dumps(api.request(f"/batches/{args.id}"), ensure_ascii=False, indent=2))
        return
    if args.cmd == "cancel":
        print(
            json.dumps(
                api.request(f"/batches/{args.id}/cancel", Strict()),
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    if args.cmd == "wait":
        while True:
            view = api.request(f"/batches/{args.id}")
            if view["state"] != "open":
                break
            time.sleep(args.interval)
        print(json.dumps(view, ensure_ascii=False, indent=2))
        if view["state"] != "complete":
            sys.exit(2)
        return
    if args.cmd == "fetch":
        print(json.dumps(fetch_batch(api, args.id, args.out), ensure_ascii=False, indent=2))
        return
    raise AssertionError(args.cmd)
