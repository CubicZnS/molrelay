"""One explicit molecular graph per local import. No remote paths or XML resources."""

import json
import math
import re
from xml.etree import ElementTree as ET

from rdkit import Chem, rdBase
from rdkit.Chem import rdCIPLabeler, rdDepictor, rdDistGeom, rdMolDescriptors

from .contracts import digest
from .deck import Quantum
from .planner import PlanError

LIMIT = 262144
SEED = 1729


def _cdxml(text: str):
    # Strip the inert ChemDraw declaration before parsing. Never resolve a DTD.
    text = re.sub(
        r'<!DOCTYPE\s+CDXML\s+SYSTEM\s+"https?://(?:static\.chemistry\.revvitycloud\.com/cdxml|www\.cambridgesoft\.com/xml/cdxml)/CDXML\.dtd"\s*>',
        "",
        text,
        count=1,
    )
    if "<!" in text or "<?" in re.sub(r"^\s*<\?xml [^?]*\?>", "", text):
        raise PlanError("CDXML 含不支持的声明或外部资源。")
    root = ET.fromstring(text)
    if any(
        "EnhancedStereoType" in node.attrib or "EnhancedStereoGroupNum" in node.attrib
        for node in root.iter()
    ):
        raise PlanError("CDXML 含增强立体组，请在 ChemDraw 明确单一绝对构型后再导入。")
    allowed = {
        "CDXML": {"page", "fonttable", "colortable"},
        "fonttable": {"font"},
        "colortable": {"color"},
        "page": {"fragment"},
        "fragment": {"n", "b"},
        "n": {"t"},
        "t": {"s"},
    }
    if (
        root.tag != "CDXML"
        or len(root.findall("page")) != 1
        or len(root.findall("page/fragment")) != 1
        or any(c.tag not in allowed.get(p.tag, ()) for p in root.iter() for c in p)
    ):
        raise PlanError("CDXML 仅接受一个完整分子，不支持分组、反应箭头、缩写或其他对象。")
    nodes = root.findall("page/fragment/n")
    bonds = root.findall("page/fragment/b")
    if not 1 <= len(nodes) <= 100 or len(bonds) > 300:
        raise PlanError("CDXML 原子或键数量超限。")
    ids = [el.get("id", "") for el in nodes + bonds]
    if len(set(ids)) != len(ids) or not all(re.fullmatch(r"[1-9]\d{0,8}", i) for i in ids):
        raise PlanError("CDXML 对象编号无效或重复。")
    atom_fields = {
        "id",
        "p",
        "Z",
        "Element",
        "Charge",
        "NumHydrogens",
        "NodeType",
        "AS",
        "Geometry",
        "AtomID",
        "NeedsClean",
        "BondOrdering",
        "LabelDisplay",
        "color",
    }
    bond_fields = {
        "id",
        "Z",
        "B",
        "E",
        "Order",
        "Display",
        "BS",
        "DoublePosition",
        "BondCircularOrdering",
        "color",
        "LineWidth",
    }
    for n in nodes:
        xy = list(map(float, n.attrib["p"].split()))
        if (
            set(n.attrib) - atom_fields
            or n.get("NodeType", "Element") != "Element"
            or len(xy) != 2
            or not all(abs(x) < 30000 for x in xy)
            or not 1 <= int(n.get("Element", "6")) <= 36
        ):
            raise PlanError("CDXML 原子含查询、同位素、异常坐标或不支持的属性。")
        label = "".join(n.itertext()).strip().replace(" ", "")
        symbol = Chem.GetPeriodicTable().GetElementSymbol(int(n.get("Element", "6")))
        if label and not re.fullmatch(rf"(?:H\d*)?{symbol}(?:H\d*)?[+\-−]?", label):
            raise PlanError("无法核对原子标签，请展开缩写或另存为 MOL。")
    for b in bonds:
        if (
            set(b.attrib) - bond_fields
            or b.get("Order", "1") not in {"1", "2", "3"}
            or b.get("Display", "Solid")
            not in {"Solid", "WedgeBegin", "WedgeEnd", "WedgedHashBegin", "WedgedHashEnd"}
            or any(b.get(k) not in ids[: len(nodes)] for k in ("B", "E"))
        ):
            raise PlanError("CDXML 键级、方向或端点不明确。")
    mols = Chem.MolsFromCDXML(ET.tostring(root, encoding="unicode"), removeHs=False)
    if (
        len(mols) != 1
        or mols[0].GetNumAtoms() != len(nodes)
        or mols[0].GetNumBonds() != len(bonds)
    ):
        raise PlanError("CDXML 解析不完整，请改用 MOL。")
    mol = mols[0]
    for atom, node in zip(mol.GetAtoms(), nodes, strict=True):
        if (
            atom.GetAtomicNum() != int(node.get("Element", "6"))
            or atom.GetFormalCharge() != int(node.get("Charge", "0"))
            or (
                "NumHydrogens" in node.attrib
                and atom.GetTotalNumHs() != int(node.attrib["NumHydrogens"])
            )
        ):
            raise PlanError("CDXML 的元素、电荷或氢数不一致。")
        atom.SetIntProp("source_id", int(node.attrib["id"]))
        if "AtomID" in node.attrib:
            atom.SetIntProp("cdxml_atom_id", int(node.attrib["AtomID"]))
        if node.get("AS") in {"R", "S"} and (
            not atom.HasProp("_CIPCode") or atom.GetProp("_CIPCode") != node.get("AS")
        ):
            raise PlanError("CDXML 手性标识与楔线不一致。")
    # CIP assignment can change RDKit's bond stereo representation on the molecule.
    labeled = Chem.Mol(mol)
    rdCIPLabeler.AssignCIPLabels(labeled)
    for b in bonds:
        bond = labeled.GetBondBetweenAtoms(ids.index(b.attrib["B"]), ids.index(b.attrib["E"]))
        if bond is None or (
            not bond.GetIsAromatic() and bond.GetBondTypeAsDouble() != int(b.get("Order", "1"))
        ):
            raise PlanError("CDXML 键连接不一致。")
        if "BS" in b.attrib:
            annotation = b.attrib["BS"]
            cip = bond.GetProp("_CIPCode") if bond.HasProp("_CIPCode") else None
            if not (annotation == cip or (cip is None and annotation in {"N", "U"})):
                raise PlanError("CDXML 双键立体标识与结构不一致，请核对 E/Z。")
    return mol


def _mol(text: str):
    lines = text.splitlines()
    if (
        len(lines) < 5
        or lines[-1].strip() != "M  END"
        or text.count("M  END") != 1
        or "$$$$" in text
        or not lines[3].rstrip().endswith(("V2000", "V3000"))
    ):
        raise PlanError("请选择单条完整的 MOL V2000 或 V3000 文件，不支持 SDF。")
    if lines[3].rstrip().endswith("V2000"):
        atoms, bonds = int(lines[3][:3]), int(lines[3][3:6])
        if not (1 <= atoms <= 100 and 0 <= bonds <= 300):
            raise PlanError("MOL 原子或键数量超限。")
        end = 4 + atoms + bonds
        if any(not line.startswith("M  CHG") for line in lines[end:-1]):
            raise PlanError("MOL 含同位素、自由基、别名、查询或未展开基团。")
    elif (
        re.search(r"\b(?:SGROUP|COLLECTION|LINKNODE|RGROUP|OBJ3D)\b", text)
        or any(k not in {"CHG", "CFG"} for k in re.findall(r"(\w+)=", text))
        or any(line.endswith("-") for line in lines[4:])
    ):
        raise PlanError("V3000 含增强立体组、同位素、查询或其他不支持的属性。")
    else:
        counts = re.search(r"(?m)^M  V30 COUNTS (\d+) (\d+) ", text)
        if not counts or not 1 <= int(counts[1]) <= 100 or int(counts[2]) > 300:
            raise PlanError("V3000 原子或键数量无效。")
    return Chem.MolFromMolBlock(text, removeHs=False, strictParsing=True)


def _stereo(mol):
    for stereo in Chem.FindPotentialStereo(mol):
        if stereo.specified != Chem.StereoSpecified.Specified:
            kind = "双键 E/Z" if stereo.type == Chem.StereoType.Bond_Double else "手性中心"
            raise PlanError(f"请指定{kind} #{stereo.centeredOn + 1} 的构型。")
    if mol.GetStereoGroups() or Chem.GetMolSubstanceGroups(mol):
        raise PlanError("不支持立体组或聚合物。")
    if any(a.GetIsotope() for a in mol.GetAtoms()):
        raise PlanError("当前请求无法保留同位素。")
    if any(a.GetNumRadicalElectrons() for a in mol.GetAtoms()):
        raise PlanError("自由基需人工确认电子态，请改用经核对的 XYZ。")
    maps = [a.GetAtomMapNum() for a in mol.GetAtoms() if a.GetAtomMapNum()]
    if len(maps) != len(set(maps)):
        raise PlanError("原子映射编号重复。")


def embed(mol):
    params = rdDistGeom.ETKDGv3()
    params.randomSeed = SEED
    params.maxIterations = 100
    params.timeout = 8
    if rdDistGeom.EmbedMolecule(mol, params) < 0:
        raise PlanError("三维构象生成失败，请改用经核对的 XYZ。")


def geometry_issues(mol) -> list[str]:
    issues = []
    check = Chem.Mol(mol)
    Chem.RemoveStereochemistry(check)
    Chem.AssignStereochemistryFrom3D(check)
    if Chem.MolToSmiles(check) != Chem.MolToSmiles(mol):
        issues.append("三维构型与源图手性或双键构型不一致")
    conf = mol.GetConformer()
    table = Chem.GetPeriodicTable()
    for i, a in enumerate(mol.GetAtoms()):
        for j in range(i):
            d = math.dist(conf.GetAtomPosition(i), conf.GetAtomPosition(j))
            r = table.GetRcovalent(a.GetAtomicNum()) + table.GetRcovalent(
                mol.GetAtomWithIdx(j).GetAtomicNum()
            )
            bonded = mol.GetBondBetweenAtoms(i, j) is not None
            if (
                not math.isfinite(d)
                or (bonded and not 0.55 * r < d < 1.4 * r)
                or (not bonded and d < 1.08 * r)
            ):
                issues.append(f"原子 {j + 1}–{i + 1} 距离异常，检查成键或解离")
                return issues
    return issues


def drawing(kind: str, text: str, use_3d=False) -> dict:
    if len(text.encode()) > LIMIT or "\x00" in text:
        raise PlanError("结构必须为不超过 256 KiB 的 UTF-8 文本。")
    try:
        with rdBase.BlockLogs():
            return _drawing(kind, text, use_3d)
    except PlanError:
        raise
    except (
        ET.ParseError,
        ValueError,
        KeyError,
        RuntimeError,
        IndexError,
        OverflowError,
        TypeError,
    ) as exc:
        raise PlanError("结构损坏或无法完整解析，请另存为单分子 MOL。") from exc


def _drawing(kind: str, text: str, use_3d: bool) -> dict:
    if kind == "mol":
        mol = _mol(text.rstrip() + "\n")
        fmt = text.splitlines()[3].split()[-1]
    elif kind == "cdxml":
        mol = _cdxml(text)
        fmt = "CDXML"
    elif kind == "smiles" and len(text) <= 250 and not re.search(r"[\s.|]", text):
        mol = Chem.MolFromSmiles(text)
        fmt = "SMILES"
    else:
        raise PlanError("请粘贴单条 SMILES、MOL 或 CDXML。图片和 CDX 请另存为 MOL。")
    if mol is None or not 1 <= mol.GetNumAtoms() <= 100:
        raise PlanError("解析失败或超过 100 个源原子。")
    if len(Chem.GetMolFrags(mol)) != 1:
        raise PlanError("检测到多个片段，请检查盐、溶剂或多个分子，不会自动丢弃片段。")
    if any(
        a.HasQuery() or not 1 <= a.GetAtomicNum() <= 36 or a.HasProp("molFileAlias")
        for a in mol.GetAtoms()
    ) or any(
        b.HasQuery() or b.GetBondTypeAsDouble() not in {1, 1.5, 2, 3} for b in mol.GetBonds()
    ):
        raise PlanError("不支持查询键、R 基、配位键或未知元素。")
    _stereo(mol)
    count = mol.GetNumAtoms()
    has3d = bool(mol.GetNumConformers() and mol.GetConformer().Is3D())
    if (
        use_3d
        and has3d
        and count >= 4
        and all(abs(p[2]) < 1e-8 for p in mol.GetConformer().GetPositions())
    ):
        raise PlanError("源坐标全部位于 XY 平面，请生成候选构象或使用经核对的 XYZ。")
    if use_3d and not has3d:
        raise PlanError("源文件没有三维坐标。")
    if count + sum(a.GetTotalNumHs() for a in mol.GetAtoms()) > 250:
        raise PlanError("补氢后超过 250 个原子。")
    full = Chem.AddHs(mol, addCoords=use_3d)
    if not use_3d:
        embed(full)
    issues = geometry_issues(full)
    if issues:
        raise PlanError(issues[0] + "。请检查结构或改用 XYZ。")
    if has3d or not mol.GetNumConformers():
        rdDepictor.Compute2DCoords(mol)
    xy = [list(p[:2]) for p in mol.GetConformer().GetPositions()]
    if len(set(map(tuple, xy))) != count:
        raise PlanError("二维原子位置重叠，请整理源图。")
    # Keep the input layout. Place newly added H without moving source atoms.
    layout = Chem.Mol(full)
    scale = 1.5 / (
        math.dist(xy[0], xy[mol.GetAtomWithIdx(0).GetNeighbors()[0].GetIdx()])
        if count > 1
        else 1.5
    )
    from rdkit.Geometry import Point2D

    rdDepictor.Compute2DCoords(
        layout,
        coordMap={i: Point2D(x * scale, y * scale) for i, (x, y) in enumerate(xy)},
        canonOrient=False,
    )
    coords = full.GetConformer().GetPositions().tolist()
    labels = []
    for i, a in enumerate(full.GetAtoms()):
        labels.append(
            {
                "id": i + 1,
                "element": a.GetSymbol(),
                "charge": a.GetFormalCharge(),
                "map": a.GetAtomMapNum(),
                "cdxml_atom_id": a.GetIntProp("cdxml_atom_id")
                if a.HasProp("cdxml_atom_id")
                else None,
                "source": (a.GetIntProp("source_id") if a.HasProp("source_id") else i + 1)
                if i < count
                else None,
                "parent": a.GetNeighbors()[0].GetIdx() + 1 if i >= count else None,
                "stereo": a.GetProp("_CIPCode") if a.HasProp("_CIPCode") else "",
                "xy": list(layout.GetConformer().GetAtomPosition(i))[:2],
                "xyz": coords[i],
            }
        )
    bonds = [
        {
            "a": b.GetBeginAtomIdx() + 1,
            "b": b.GetEndAtomIdx() + 1,
            "order": b.GetBondTypeAsDouble(),
            "stereo": str(b.GetStereo()).removeprefix("STEREO").replace("NONE", ""),
        }
        for b in full.GetBonds()
    ]
    warnings = ["单个起始构象，未做能量优化。请核对质子化、手性和 E/Z。"]
    if (
        fmt == "V2000"
        and mol.HasProp("_MolFileChiralFlag")
        and not mol.GetIntProp("_MolFileChiralFlag")
        and any(a["stereo"] for a in labels)
    ):
        warnings.append("源文件未声明绝对构型。请确认楔线代表单一对映体，混合物请勿提交。")
    return {
        "version": "structure-v1",
        "graph": "\n".join(
            [
                "",
                "  MolRelay          3D",
                "",
                *Chem.MolToMolBlock(full, forceV3000=True).splitlines()[3:],
            ]
        )
        + "\n",
        "format": fmt,
        "source_sha256": digest(text),
        "record": 1,
        "parser": rdBase.rdkitVersion,
        "smiles": Chem.MolToSmiles(mol),
        "formula": rdMolDescriptors.CalcMolFormula(mol),
        "fragments": 1,
        "charge": Chem.GetFormalCharge(mol),
        "atoms": labels,
        "bonds": bonds,
        "has3d": has3d,
        "conformer": digest(json.dumps(coords)),
        "unit": "Å",
        "origin": "MOL 3D" if use_3d else "ETKDGv3",
        "seed": None if use_3d else SEED,
        "warnings": warnings,
    }


def to_job(model: dict, options: dict) -> Quantum:
    if options.get("charge", 0) != model["charge"]:
        raise PlanError("设置电荷与源图形式电荷不一致。")
    if options.get("multiplicity", 1) != 1:
        raise PlanError("图结构入口仅支持闭壳层单重态，请用 XYZ 核对其他电子态。")
    if options.get("task") in ("ts", "irc-forward", "irc-reverse"):
        raise PlanError("过渡态和 IRC 需要经核对的 XYZ，不能使用自动生成的构象。")
    return Quantum(
        version="gaussian-v1",
        atoms=[(a["element"], *a["xyz"]) for a in model["atoms"]],
        **options,
    )


def output_issues(structure: dict, geometry: list) -> list[str]:
    """Reconstruct in source order to compare stereo and interatomic contacts."""
    mol = Chem.MolFromMolBlock(structure["graph"], removeHs=False)
    if mol is None or len(geometry) != mol.GetNumAtoms():
        return ["无法核对输出结构"]
    for i, (_, x, y, z) in enumerate(geometry):
        mol.GetConformer().SetAtomPosition(i, (x, y, z))
    return geometry_issues(mol)
