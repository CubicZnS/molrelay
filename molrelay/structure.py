"""Geometry preparation only. No molecular mechanics or energy calculation."""

from pathlib import Path

from .deck import Quantum


def from_xyz(path: Path, options: dict) -> Quantum:
    return from_xyz_text(path.read_text(encoding="utf8"), options)


def from_xyz_text(text: str, options: dict) -> Quantum:
    lines = text.splitlines()
    if not lines or int(lines[0]) != len(lines) - 2:
        raise ValueError("Supply one counted XYZ block with a comment line")
    atoms = []
    for line in lines[2:]:
        element, x, y, z = line.split()
        atoms.append((element, float(x), float(y), float(z)))
    return Quantum(version="gaussian-v1", atoms=atoms, **options)


def from_smiles(smiles: str, options: dict) -> Quantum:
    from rdkit import Chem, rdBase

    from .drawing import embed

    if len(smiles) > 250 or any(c.isspace() for c in smiles) or "." in smiles:
        raise ValueError("Supply one SMILES")
    with rdBase.BlockLogs():
        molecule = Chem.MolFromSmiles(smiles)
    if molecule is None or not 1 <= molecule.GetNumAtoms() <= 100:
        raise ValueError("Invalid or oversized molecule")
    if any(a.GetIsotope() for a in molecule.GetAtoms()):
        raise ValueError("Isotope labels cannot be represented by the Gaussian contract")
    if any(
        s.specified == Chem.StereoSpecified.Unspecified
        for s in Chem.FindPotentialStereo(molecule)
    ):
        raise ValueError("Specify stereochemistry")
    if Chem.GetFormalCharge(molecule) != options.get("charge", 0):
        raise ValueError("SMILES formal charge differs from requested charge")
    mol = Chem.AddHs(molecule)
    embed(mol)
    coords = mol.GetConformer()
    atoms = [
        (atom.GetSymbol(), *coords.GetAtomPosition(atom.GetIdx())) for atom in mol.GetAtoms()
    ]
    return Quantum(version="gaussian-v1", atoms=atoms, **options)
