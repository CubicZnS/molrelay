"""Bounded conformer screening. No cloud calls or external chemistry executables."""

import io
import json
import math
import platform

from rdkit import Chem, rdBase
from rdkit.Chem import (
    rdDistGeom,
    rdForceFieldHelpers,
    rdMolAlign,
    rdMolDescriptors,
    rdMolTransforms,
)

from . import __version__
from .contracts import NAMES, Artifact, Job, Result, digest


def gaussian_deck(mol, cid: int) -> str:
    conf = mol.GetConformer(cid)
    rows = [
        "%chk=candidate.chk",
        "%nprocshared=2",
        "%mem=2GB",
        "#p B3LYP/6-31G(d) Opt Freq Int=UltraFine",
        "",
        "MolRelay screening candidate",
        "",
        "0 1",
    ]
    for atom in mol.GetAtoms():
        x, y, z = conf.GetAtomPosition(atom.GetIdx())
        rows.append(f"{atom.GetSymbol():2} {x:14.8f} {y:14.8f} {z:14.8f}")
    return "\n".join(rows) + "\n\n"


def screen(job: Job) -> Result:
    with rdBase.BlockLogs():
        base = Chem.MolFromSmiles(job.smiles)
    if base is None or not 2 <= base.GetNumHeavyAtoms() <= 40:
        return Result(error="invalid_molecule")
    if any(
        a.GetFormalCharge()
        or a.GetNumRadicalElectrons()
        or a.GetAtomicNum() not in (1, 6, 7, 8, 9, 15, 16, 17, 35)
        for a in base.GetAtoms()
    ):
        return Result(error="invalid_molecule")
    if any(
        s.specified == Chem.StereoSpecified.Unspecified for s in Chem.FindPotentialStereo(base)
    ):
        return Result(error="invalid_molecule")
    mol = Chem.AddHs(base)
    if not rdForceFieldHelpers.MMFFHasAllMoleculeParams(mol):
        return Result(error="invalid_molecule")
    params = rdDistGeom.ETKDGv3()
    params.randomSeed = job.seed
    params.numThreads = 1
    params.maxIterations = 100
    ids = list(rdDistGeom.EmbedMultipleConfs(mol, numConfs=job.samples, params=params))
    if not ids:
        return Result(error="no_minimum")
    # ETKDG alone can repeatedly seed just one carboxylic OH rotamer.
    hydroxyls = mol.GetSubstructMatches(Chem.MolFromSmarts("[!#1]~[#6]-[O;H1]-[H]"))
    seen: set[int] = set()
    for a, b, o, h in hydroxyls:
        if o in seen:
            continue
        for index, cid in enumerate(ids):
            if (index >> (len(seen) % 6)) & 1:
                conf = mol.GetConformer(cid)
                angle = rdMolTransforms.GetDihedralDeg(conf, a, b, o, h)
                rdMolTransforms.SetDihedralDeg(conf, a, b, o, h, angle + 180)
        seen.add(o)
    scores = rdForceFieldHelpers.MMFFOptimizeMoleculeConfs(
        mol, numThreads=1, maxIters=1000, mmffVariant="MMFF94s"
    )
    ranked = sorted(
        (energy, cid)
        for cid, (code, energy) in zip(ids, scores, strict=True)
        if code == 0 and math.isfinite(energy)
    )
    if not ranked:
        return Result(error="no_minimum")
    # Keep heteroatom H positions so OH flips survive clustering.
    heavy = Chem.RWMol(mol)
    for atom in reversed(list(mol.GetAtoms())):
        if atom.GetAtomicNum() == 1 and atom.GetNeighbors()[0].GetAtomicNum() == 6:
            heavy.RemoveAtom(atom.GetIdx())
    heavy.UpdatePropertyCache(strict=False)
    selected: list[int] = []
    rows = []
    sdf = io.StringIO()
    writer = Chem.SDWriter(sdf)
    name = next((k for k, v in NAMES.items() if v == job.smiles), "molecule")
    for energy, cid in ranked:
        if any(
            rdMolAlign.GetBestRMS(
                heavy,
                heavy,
                cid,
                other,
                maxMatches=1000,
                symmetrizeConjugatedTerminalGroups=False,
            )
            < 0.30
            for other in selected
        ):
            continue
        selected.append(cid)
        delta = energy - ranked[0][0]
        rows.append(
            {
                "rank": len(selected),
                "id": cid,
                "energy_kcal_mol": energy,
                "delta_kcal_mol": delta,
            }
        )
        mol.SetProp("_Name", f"{name} #{len(selected)}")
        mol.SetDoubleProp("MMFF94s_kcal_mol", energy)
        mol.SetDoubleProp("Delta_kcal_mol", delta)
        writer.write(mol, confId=cid)
        if len(selected) == 10:
            break
    writer.close()
    formula = rdMolDescriptors.CalcMolFormula(mol)
    canonical = Chem.MolToSmiles(base)
    record = {
        "job": job.model_dump(),
        "name": name,
        "canonical_smiles": canonical,
        "formula": formula,
        "charge": 0,
        "assumed_multiplicity": 1,
        "embedded": len(ids),
        "converged": len(ranked),
        "method": "ETKDGv3 / MMFF94s",
        "max_iters": 1000,
        "rmsd_excluding_carbon_h_angstrom": 0.30,
        "hydroxyl_flip_sites": len(seen),
        "rdkit": rdBase.rdkitVersion,
        "python": platform.python_version(),
        "molrelay": __version__,
        "candidates": rows,
    }
    tied = [str(row["id"]) for row in rows if row["delta_kcal_mol"] < 0.0001]
    ranking = (
        f"按 0.0001 kcal/mol 的报告精度，构象 {'、'.join(tied)} 并列最低，"
        if len(tied) > 1
        else f"本次采样中，构象 {selected[0]} 排名第一，"
    )
    report = [
        f"# {name.capitalize()} · {formula} 构象筛选",
        "",
        (
            f"{ranking}MMFF94s 能量为 {ranked[0][0]:.4f} kcal/mol。"
            "该值只用于同一分子、同一模型下的比较，不能据此认定全局最低构象或热力学优势。"
        ),
        "",
        f"中性分子，按单重态准备输入。SMILES 为 `{canonical}`。",
        "",
        (
            f"RDKit {rdBase.rdkitVersion} · ETKDGv3 · 随机种子 {job.seed}。请求 {job.samples} 个初始构象，"
            f"生成 {len(ids)} 个，优化收敛 {len(ranked)} 个。按能量升序，排除碳上氢原子后以 RMSD 0.30 Å 去重，最多导出 10 个，实际导出 {len(rows)} 个。"
        ),
        "",
        "| 排名 | 构象编号 | E (kcal/mol) | ΔE (kcal/mol) |",
        "|---:|---:|---:|---:|",
        *[
            f"| {r['rank']} | {r['id']} | {r['energy_kcal_mol']:.4f} | {r['delta_kcal_mol']:.4f} |"
            for r in rows
        ],
        "",
        (
            "SDF 按表中顺序保存。对匹配的羟基交替翻转初始取向，聚类时保留杂原子上的氢。未计算溶剂效应、频率或自由能。"
            "candidate.gjf 仅为首个候选的 Gaussian 输入草案，尚未执行。研究氢键时应另行保留并比较不同氢原子取向。"
        ),
        "",
    ]
    files = {
        "report.md": "\n".join(report),
        "summary.json": json.dumps(record, indent=2) + "\n",
        "conformers.sdf": sdf.getvalue().replace("\r\n", "\n"),
        "candidate.gjf": gaussian_deck(mol, selected[0]),
    }
    return Result(files={k: Artifact(text=v, sha256=digest(v)) for k, v in files.items()})
