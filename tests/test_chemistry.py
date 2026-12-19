import io
import json
import unittest

from rdkit import Chem

from molrelay.chemistry import screen
from molrelay.contracts import Job, Result, plan


class TestScreen(unittest.TestCase):
    def test_aspirin(self):
        job = plan("帮我算一下阿司匹林分子的最佳构象")
        result = screen(job)
        data = json.loads(result.files["summary.json"].text)
        self.assertEqual(data["formula"], "C9H8O4")
        self.assertEqual(data["hydroxyl_flip_sites"], 1)
        rows = data["candidates"]
        self.assertGreaterEqual(len(rows), 3)
        self.assertGreater(rows[-1]["delta_kcal_mol"], 1)
        sdf = result.files["conformers.sdf"].text.encode()
        mols = list(Chem.ForwardSDMolSupplier(io.BytesIO(sdf), removeHs=False))
        self.assertEqual(len(mols), len(rows))
        self.assertEqual(rows[0]["delta_kcal_mol"], 0)
        from rdkit.Chem import rdMolTransforms

        for m, c in zip(mols, data["aspirin_contacts"], strict=True):
            self.assertAlmostEqual(
                rdMolTransforms.GetBondLength(m.GetConformer(), 20, 2),
                c["ester_carbonyl"]["h_o_angstrom"],
                delta=0.0003,
            )
            self.assertAlmostEqual(
                rdMolTransforms.GetAngleDeg(m.GetConformer(), 12, 20, 3),
                c["ester_aryloxy"]["o_h_o_deg"],
                delta=0.03,
            )
        for mol, row in zip(mols, rows):
            self.assertEqual(mol.GetNumAtoms(), 21)
            self.assertAlmostEqual(
                float(mol.GetProp("MMFF94s_kcal_mol")), row["energy_kcal_mol"]
            )
        energies = [r["energy_kcal_mol"] for r in rows]
        self.assertEqual(sorted(energies), energies)
        self.assertIn("\n0 1\n", result.files["candidate.gjf"].text)
        self.assertTrue(result.files["candidate.gjf"].text.endswith("\n\n"))
        damaged = result.model_dump()
        damaged["files"]["summary.json"]["text"] += "!"
        with self.assertRaises(ValueError):
            Result.model_validate(damaged)

    def test_unsupported(self):
        for text in ("阿司匹林水溶液自由能", "帮我算乙醇和正丁烷", "aspirin docking"):
            with self.assertRaises(ValueError):
                plan(text)
        for smiles in ("[Na+]", "C[NH3+]", "[CH2]C", "C(F)(Cl)Br", "QQ"):
            self.assertEqual(screen(Job(smiles=smiles)).error, "invalid_molecule")
        for params in (
            {"samples": 129},
            {"samples": True},
            {"shell": "whoami"},
            {"smiles": "CO\n"},
        ):
            with self.assertRaises(ValueError):
                Job.model_validate({"smiles": "CC", **params})
