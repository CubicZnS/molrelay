"""Offline, finite Chinese grammar for one reviewed Gaussian calculation."""

import re
import sqlite3
import unicodedata
from contextlib import closing
from pathlib import Path
from typing import get_args

from .deck import Basis, Quantum

# Chinese and English shortcuts. The CAS field can also query the bundled catalog.
COMPOUNDS = {
    "7732-18-5": ("水", "water", "O"),
    "64-17-5": ("乙醇", "ethanol", "CCO"),
    "67-56-1": ("甲醇", "methanol", "CO"),
    "74-82-8": ("甲烷", "methane", "C"),
    "74-84-0": ("乙烷", "ethane", "CC"),
    "106-97-8": ("正丁烷", "butane", "CCCC"),
    "110-54-3": ("正己烷", "hexane", "CCCCCC"),
    "71-43-2": ("苯", "benzene", "c1ccccc1"),
    "108-88-3": ("甲苯", "toluene", "Cc1ccccc1"),
    "108-95-2": ("苯酚", "phenol", "Oc1ccccc1"),
    "62-53-3": ("苯胺", "aniline", "Nc1ccccc1"),
    "110-86-1": ("吡啶", "pyridine", "n1ccccc1"),
    "67-64-1": ("丙酮", "acetone", "CC(=O)C"),
    "75-05-8": ("乙腈", "acetonitrile", "CC#N"),
    "75-09-2": ("二氯甲烷", "dichloromethane", "ClCCl"),
    "64-19-7": ("乙酸", "aceticacid", "CC(=O)O"),
    "7664-41-7": ("氨", "ammonia", "N"),
    "124-38-9": ("二氧化碳", "co2", "O=C=O"),
    "50-78-2": ("阿司匹林", "aspirin", "CC(=O)Oc1ccccc1C(=O)O"),
    "58-08-2": ("咖啡因", "caffeine", "Cn1c(=O)c2c(ncn2C)n(C)c1=O"),
}
NAMES = {name: cas for cas, row in COMPOUNDS.items() for name in row[:2]}
NAMES.update({"h2o": "7732-18-5", "醋酸": "64-19-7", "nh3": "7664-41-7", "ch4": "74-82-8"})
CAS = r"[1-9][0-9]{1,6}-[0-9]{2}-[0-9]"
SOLVENTS = {
    "水": "Water",
    "甲苯": "Toluene",
    "乙腈": "Acetonitrile",
    "乙醇": "Ethanol",
    "二氯甲烷": "Dichloromethane",
}


class PlanError(ValueError):
    """Messages safe to show without returning the user's text or any server output."""


def valid_cas(cas: str) -> bool:
    if not re.fullmatch(CAS, cas):
        return False
    digits = cas.replace("-", "")
    return sum(i * int(n) for i, n in enumerate(reversed(digits[:-1]), 1)) % 10 == int(
        digits[-1]
    )


def lookup(cas: str, catalog: Path) -> tuple[str, str]:
    if not valid_cas(cas):
        raise PlanError("CAS 号格式或校验位有误，请核对数字和连字符。")
    if cas in COMPOUNDS:
        name, _, smiles = COMPOUNDS[cas]
    else:
        with closing(
            sqlite3.connect(catalog.as_uri() + "?mode=ro&immutable=1", uri=True)
        ) as db:
            row = db.execute(
                "SELECT name,smiles,inchi_key FROM molecules WHERE cas=?", (cas,)
            ).fetchone()
        if not row:
            raise PlanError("离线库没有唯一匹配。请核对 CAS 号或改用 SMILES、XYZ。")
        name, smiles, key = row
        if "." in smiles:
            raise PlanError("查到多组分物质，请确定计算对象后使用 XYZ 文件。")
        from rdkit import Chem, rdBase

        with rdBase.BlockLogs():
            molecule = Chem.MolFromSmiles(smiles)
            if molecule is None or Chem.MolToInchiKey(molecule) != key:
                raise PlanError("结构与库中 InChIKey 不一致，请改用已核实的结构。")
    return smiles, f"{name} · {cas} · {smiles}"


def interpret(text: str) -> tuple[str, dict]:
    """Consume the entire input. Unrecognized or conflicting instructions block preview."""
    words = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).lower())
    values: dict = {}

    def put(key, value):
        if key in values and (values[key] != value or key == "cas"):
            raise PlanError("检测到多个分子或冲突的参数。请一次只描述一个计算任务。")
        values[key] = value

    tokens: dict[str, tuple[str, object]] = {name: ("cas", cas) for name, cas in NAMES.items()}
    for key, items in [
        ("basis", get_args(Basis)),
        ("method", get_args(Quantum.model_fields["method"].annotation)),
    ]:
        tokens.update({s.lower(): (key, s) for s in items})
    for name, solvent in SOLVENTS.items():
        for phrase in (
            f"在{name}中",
            f"{name}溶剂",
            f"溶剂为{name}",
            f"溶剂{name}",
            f"在{name}溶液中",
        ):
            tokens[phrase] = ("solvent", solvent)
    for task, phrases in {
        "opt": ("结构优化", "几何优化", "优化结构", "优化", "opt"),
        "freq": ("振动频率", "频率分析", "频率", "freq"),
        "optfreq": ("优化+频率", "结构优化+频率", "opt+freq", "优化加频率"),
        "sp": ("单点", "单点能", "sp"),
        "td": ("激发态", "td", "td-dft"),
        "ts": ("过渡态", "过渡态优化", "ts"),
    }.items():
        tokens.update({s: ("task", task) for s in phrases})
    tokens.update(
        {
            "气相": ("solvent", None),
            "水相": ("solvent", "Water"),
            "npa": ("npa", True),
            "npa布居分析": ("npa", True),
            "单重态": ("multiplicity", 1),
            "双重态": ("multiplicity", 2),
            "三重态": ("multiplicity", 3),
            "中性": ("charge", 0),
        }
    )
    keys = sorted(tokens, key=len, reverse=True)
    filler = re.compile(
        r"请|帮我|计算一下|算一下|计算|算|一下|进行|做|用|采用|使用|对|给|分子|的|和|与|并|及|再|基组|方法|水平|在|下|中|内存|[,、。/;]"
    )
    numeric = re.compile(r"(\d+)(核|线程|gb|g)|((?:自旋)?多重度|电荷)(?:为|=|:)?([+-]?\d+)")
    registry = re.compile(rf"(?:cas(?:号|rn)?[:=]?)?({CAS})")
    while words:
        if match := registry.match(words):
            put("cas", match[1])
        elif match := numeric.match(words):
            if match[1]:
                put("cores" if match[2] in ("核", "线程") else "memory_gb", int(match[1]))
            else:
                put("charge" if match[3] == "电荷" else "multiplicity", int(match[4]))
        elif token := next((k for k in keys if words.startswith(k)), None):
            key, value = tokens[token]
            if key == "task" and {values.get(key), value} == {"opt", "freq"}:
                values[key] = "optfreq"
            else:
                put(key, value)
            words = words[len(token) :]
            continue
        elif not (match := filler.match(words)):
            raise PlanError(
                "有未识别的分子或要求。试试“计算乙醇在水中的优化和频率，4 核，8 GB”，也可用 CAS、SMILES 或 XYZ。"
            )
        words = words[match.end() :]
    if "cas" not in values:
        raise PlanError("请指定一个分子名称或 CAS 号。")
    return values.pop("cas"), values
