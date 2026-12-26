"""Self-authored graph fixtures and synthetic logs, no remote execution."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rdkit import Chem
from rdkit.Chem import rdDistGeom
from test_quantum import FIXTURE

from molrelay.contracts import Submission
from molrelay.deck import ELEMENTS, TASKS, Quantum, deck
from molrelay.drawing import LIMIT, drawing, output_issues, to_job
from molrelay.glog import analyze, mode_count
from molrelay.local import local_queue
from molrelay.operator_ui import Draft, download, handle, preview, record_preview, submit
from molrelay.planner import PlanError
from molrelay.quantum import assess, claim_job, deliver
from molrelay.templates import catalog, preflight

EXAMPLES = Path("examples/chemdraw")
CASES = {
    "ethanol": "CCO",
    "lactic-S": "C[C@H](O)C(=O)O",
    "lactic-R": "C[C@@H](O)C(=O)O",
    "butene-E": "C/C=C/C",
    "butene-Z": "C/C=C\\C",
    "acetate": "CC(=O)[O-]",
}


class DrawingTests(unittest.TestCase):
    def test_matrix(self):
        for name, smiles in CASES.items():
            m = Chem.MolFromSmiles(smiles)
            for kind, text in [
                ("smiles", smiles),
                ("mol", Chem.MolToMolBlock(m)),
                ("mol", Chem.MolToV3KMolBlock(m)),
                ("cdxml", (EXAMPLES / (name + ".cdxml")).read_text()),
            ]:
                with self.subTest(name=name, kind=kind):
                    d = drawing(kind, text)
                    self.assertEqual(d["smiles"], smiles)
                    self.assertEqual(d["charge"], Chem.GetFormalCharge(m))
                    self.assertEqual(d["fragments"], 1)
                    self.assertEqual(d["seed"], 1729)
                    job = to_job(d, {"charge": d["charge"]})
                    self.assertEqual(len(job.atoms), Chem.AddHs(m).GetNumAtoms())
                    self.assertEqual(
                        [a["id"] for a in d["atoms"]], list(range(1, len(job.atoms) + 1))
                    )
                    for a in d["atoms"][m.GetNumAtoms() :]:
                        self.assertEqual(a["element"], "H")
                        self.assertTrue(a["parent"])
                        self.assertIsNone(a["source"])
                    self.assertEqual(output_issues(d, job.atoms), [])
                    if name.startswith("lactic"):
                        self.assertEqual(d["atoms"][1]["stereo"], name[-1])
                        self.assertTrue(
                            output_issues(d, [(e, -x, y, z) for e, x, y, z in job.atoms])
                        )
                    if name.startswith("butene"):
                        self.assertEqual(d["bonds"][1]["stereo"], name[-1])

    def test_preserve_source_atom_and_3d(self):
        for name in ("lactic-S", "lactic-R"):
            d = drawing("mol", (EXAMPLES / (name + ".mol")).read_text())
            self.assertEqual(d["atoms"][1]["map"], 20)
            self.assertEqual(d["atoms"][1]["source"], 2)
        mol = Chem.AddHs(Chem.MolFromSmiles("CCO"))
        rdDistGeom.EmbedMolecule(mol, randomSeed=47)
        text = Chem.MolToMolBlock(mol)
        d = drawing("mol", text, True)
        self.assertEqual(d["origin"], "MOL 3D")
        self.assertIsNone(d["seed"])
        self.assertEqual(
            d["atoms"][0]["xyz"], [round(v, 4) for v in mol.GetConformer().GetAtomPosition(0)]
        )
        self.assertNotEqual(d["conformer"], drawing("mol", text)["conformer"])
        mol.GetConformer().SetAtomPosition(0, (10.0, 10.0, 10.0))
        with self.assertRaises(PlanError):
            drawing("mol", Chem.MolToMolBlock(mol), True)

    def test_selection_and_chemical_identity(self):
        text = (EXAMPLES / "lactic-S.mol").read_text()
        draft = Draft(mode="mol", text=text, selection=[2, 3])
        reply = preview(draft, Path("unused"))
        self.assertEqual(reply["structure"]["selection"], [2, 3])
        self.assertNotIn("selection", reply["submission"])
        for invalid in ([2, 2], [0], [1, 5], [500]):
            with self.assertRaises(PlanError):
                preview(Draft(mode="mol", text=text, selection=invalid), Path("unused"))

    def test_rejections(self):
        good = (EXAMPLES / "lactic-S.mol").read_text()
        for bad in [
            "",
            good + good,
            good + "$$$$\n",
            good + "x",
            good[:-10],
            "a" * (LIMIT + 1),
            good.replace("M  END", "A    1\nMe\nM  END"),
            good.replace("  2  1  1  6", "  2  1  8  0"),
        ]:
            with self.assertRaises(PlanError):
                drawing("mol", bad)
        with self.assertRaises(PlanError):
            drawing("mol", good, True)
        for smiles in [
            "CC(O)C(=O)O",
            "CC=CC",
            "C.C",
            "CC(=O)[O-].[Na+]",
            "[13CH4]",
            "*C",
            "[CH3]",
            "[CH3:1][OH:1]",
            "C" * 101,
        ]:
            with self.subTest(smiles=smiles), self.assertRaises(PlanError):
                drawing("smiles", smiles)
        for options in [
            {"charge": 1},
            {"multiplicity": 3},
            {"task": "ts"},
            {"task": "irc-reverse"},
        ]:
            with self.assertRaises(PlanError):
                to_job(drawing("mol", good), options)

    def test_cdxml_limits(self):
        text = (EXAMPLES / "ethanol.cdxml").read_text().split("\n", 1)[1]
        dt = '<!DOCTYPE CDXML SYSTEM "https://static.chemistry.revvitycloud.com/cdxml/CDXML.dtd" >'
        self.assertEqual(drawing("cdxml", dt + text)["smiles"], "CCO")
        for bad in [
            '<!DOCTYPE CDXML [<!ENTITY ent SYSTEM "file:///invalid">]>' + text,
            text.replace("<n ", '<n EnhancedStereoType="And" ', 1),
            text.replace("<n ", '<n NodeType="Nickname" ', 1),
            text.replace("</page>", "<arrow/></page>"),
            text.replace("</page>", "<fragment/></page>"),
            text.replace('Order="1"', 'Order="any"'),
            text.replace('id="2"', 'id="1"'),
            text.replace("<n ", '<n Isotope="13" ', 1),
            text.replace("</page>", "<group/></page>"),
        ]:
            with self.assertRaises(PlanError):
                drawing("cdxml", bad)

    def test_cdxml_bond_annotation_matches_layout(self):
        for expected, conflicting in (("E", "Z"), ("Z", "E")):
            text = (EXAMPLES / f"butene-{expected}.cdxml").read_text()
            for annotation in (expected, conflicting, "N", "U", "unknown"):
                tagged = text.replace('Order="2"', f'Order="2" BS="{annotation}"')
                with self.subTest(expected=expected, annotation=annotation):
                    if annotation == expected:
                        self.assertEqual(
                            drawing("cdxml", tagged)["bonds"][1]["stereo"], expected
                        )
                    else:
                        with self.assertRaises(PlanError):
                            drawing("cdxml", tagged)

    def test_legacy_panel_paths(self):
        for mode, text in (
            ("text", "计算水"),
            ("cas", "64-17-5"),
            ("smiles", "CCO"),
            ("xyz", "3\nwater\nO 0 0 0\nH 0 0 1\nH 0 1 0"),
        ):
            result = preview(Draft(mode=mode, text=text), Path("unused"))
            self.assertIn("Opt Freq", result["deck"])


def water(task="optfreq", **kwargs):
    return Quantum(
        version="gaussian-v1",
        task=task,
        atoms=[("O", 0.0, 0.0, 0.0), ("H", 0.0, 0.0, 1.0), ("H", 0.0, 1.0, 0.0)],
        **kwargs,
    )


def fitted_fixture(q):
    """Synthetic logs must print as many occupied orbitals as this molecule has."""
    if q.multiplicity != 1:
        return FIXTURE
    electrons = sum(ELEMENTS.index(a[0]) for a in q.atoms) - q.charge
    occupied = " ".join(["-0.5"] * (electrons // 2))
    return FIXTURE.replace(
        " Alpha  occ. eigenvalues -- -20.5 -1.5 -1.1 -0.8 -0.5\n",
        f" Alpha  occ. eigenvalues -- {occupied}\n",
    )


def synthetic(q):
    title = deck(q).splitlines()[5]
    header = f" #p B3LYP/6-31G(d) {TASKS[q.task]} Int=UltraFine\n {title}\n"
    fixture = fitted_fixture(q)
    opt = fixture.split(" Frequencies")[0] + " Normal termination of Gaussian 16\n"
    freq = fixture.replace(" Optimization completed.\n", "")
    sp = opt.replace(" Optimization completed.\n", "")
    if q.task in ("opt", "freq", "sp"):
        return header + {"opt": opt, "freq": freq, "sp": sp}[q.task]
    linked = (
        header + opt + f" #P Geom=AllCheck SCRF=Check RB3LYP/6-31G(d) Freq\n {title}\n" + freq
    )
    if q.final_basis:
        linked += (
            f" #p B3LYP/{q.final_basis} SP Geom=AllCheck Guess=Read Int=UltraFine\n {title}\n"
            + sp.replace("-7.6D+01", "-77.0")
        )
    return linked


class TemplateTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(os.environ, {"MOLRELAY_SETTINGS_DIR": str(self.root / "settings")})
        )

    def test_catalog_and_preflight(self):
        self.assertEqual({r["id"] for r in catalog()["templates"]}, set(TASKS))
        for task in TASKS:
            q = water(task, final_basis="Def2TZVP" if task == "refine" else None)
            self.assertEqual(preflight(q, "xyz")["engine"], q.version)
            self.assertEqual(preflight(q, "xyz")["id"], task)
            with self.assertRaises(ValueError):
                Quantum.model_validate({**q.model_dump(), "cores": 17})
        with self.assertRaises(PlanError):
            preflight(Quantum(version="gaussian-v1", task="sp", atoms=[("Fe", 0, 0, 0)]), "xyz")
        with self.assertRaises(ValueError):
            water("refine", final_basis="6-31G(d)")
        with self.assertRaises(ValueError):
            water("td", multiplicity=3)
        self.assertEqual(mode_count([[8, 0, 0, 0], [6, 0, 0, 1], [8, 0, 0, 2]]), 4)

    def test_qualification_is_bound_to_exact_input(self):
        original = json.loads(Path("examples/quantum/water.json").read_text())
        for task in ("sp", "opt", "freq", "optfreq", "refine"):
            q = Quantum.model_validate(
                {
                    **original,
                    "task": task,
                    "final_basis": "Def2TZVP" if task == "refine" else None,
                }
            )
            self.assertIn("实机核对通过", preflight(q, "xyz")["level"])
            self.assertEqual(
                preflight(q.model_copy(update={"solvent": "Water"}), "xyz")["level"], "可预览"
            )

    def test_five_recipes_and_wrong_log(self):
        for task in ("opt", "sp", "freq", "optfreq", "refine"):
            q = water(task, final_basis="Def2TZVP" if task == "refine" else None)
            log = synthetic(q)
            with self.subTest(task=task):
                result = assess(q, log)
                self.assertEqual(result["status"], "normal", result["issues"])
                self.assertEqual(assess(q, log.replace("B3LYP", "HF"))["status"], "review")
                self.assertEqual(
                    assess(q, log.replace("MolRelay-", "other-"))["status"], "review"
                )
                self.assertEqual(assess(q, log.rstrip()[:-16])["status"], "incomplete")
                self.assertEqual(
                    assess(
                        q,
                        log.replace(
                            "Normal termination of Gaussian 16",
                            "Error termination via Lnk1e",
                            1,
                        ),
                    )["status"],
                    "error",
                )
                if task == "refine":
                    self.assertNotIn("gibbs_hartree", result["sections"][-1])
                    self.assertEqual(result["sections"][-2]["gibbs_hartree"], -75.9)
                    self.assertEqual(result["sections"][-1]["scf_hartree"], [-77.0])
                    self.assertIsNone(result["sections"][-1]["imaginary_modes"])

    def test_cross_link_mismatch(self):
        q = water()
        log = synthetic(q)
        for a, b in [
            ("1000", "-1000"),
            ("1000", "0.02"),
            ("1000", ""),
            ("RB3LYP/", "RHF/"),
            ("Optimization completed.", ""),
            ("Charge = 0", "Charge = 1"),
            ("298.15", "300.0"),
            ("Zero-point correction", "missing"),
            ("IR Inten", "missing"),
            ("1 8 0", "1 7 0"),
            ("1 0 0 0 1", "1 0 0 0 2"),
            ("SCRF=Check", "SCRF=(SMD,Solvent=Water)"),
        ]:
            with self.subTest(field=a):
                self.assertEqual(assess(q, log.replace(a, b, 1))["status"], "review")
        f = self.root / "synthetic.log"
        f.write_text(log)
        result = analyze(f, self.root / "review", request=q, worker_status="error")
        self.assertEqual(result["status"], "error")

    def test_sp_geometry_preserves_handedness_without_receipt(self):
        q = to_job(drawing("smiles", CASES["lactic-S"]), {"task": "sp"})
        original = " 1 8 0 0 0 0\n 2 1 0 0 0 1\n 3 1 0 0 1 0"
        for sign, status in ((1, "normal"), (-1, "review")):
            rows = [
                f" {i} {ELEMENTS.index(e)} 0 {3 - y:.6f} {4 + sign * x:.6f} {5 + z:.6f}"
                for i, (e, x, y, z) in enumerate(q.atoms, 1)
            ]
            result = assess(q, synthetic(q).replace(original, "\n".join(rows)))
            self.assertEqual(result["status"], status, result["issues"])

    def test_receipt_immutable_and_local(self):
        op, node = self.enterContext(local_queue(self.root / "temp.sqlite"))
        r = handle(
            {
                "action": "preview",
                "draft": {"mode": "xyz", "text": "3\nwater\nO 0 0 0\nH 0 0 1\nH 0 1 0"},
            },
            self.root,
        )
        body = Submission.model_validate_json(r["submission"])
        self.assertEqual(op.request("/jobs"), [])
        receipts = self.root / "receipts"
        receipt = json.loads(r["receipt"])
        record_preview(body, receipt, receipts)
        record_preview(body, receipt, receipts)
        with self.assertRaises(PlanError):
            record_preview(body, {**receipt, "deck_sha256": "wrong"}, receipts)
        submit(op, body)
        folder = self.root / "worker"
        claim_job(node, folder, "m2-test")
        (folder / "run/job.log").write_text(synthetic(body.job))
        deliver(node, folder)
        attempt = json.loads((folder / "assignment.json").read_text())["attempt"]
        response = download(op, body.id, self.root, receipts, attempt)
        self.assertEqual(response["review"]["status"], "normal")
        self.assertEqual(len(response["review"]["sections"]), 2)
        dest = Path(response["saved"])
        self.assertEqual(json.loads((dest / "preview.json").read_text()), receipt)
        manifest = json.loads((dest / "provenance.json").read_text())
        self.assertEqual(manifest["attempt"], attempt)
        self.assertEqual(manifest["preview_sha256"], receipt["deck_sha256"])
        self.assertEqual(manifest["deck_sha256"], receipt["deck_sha256"])
        other = Path(download(op, body.id, self.root)["saved"])
        copied = json.loads((other / "provenance.json").read_text())
        self.assertEqual(copied["deck_sha256"], manifest["deck_sha256"])
        self.assertIsNone(copied["preview_sha256"])
