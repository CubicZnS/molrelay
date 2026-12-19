"""Synthetic unit fixtures only. Real third-party sample is documented separately."""

import tempfile
import unittest
from pathlib import Path

from molrelay.gaussian import inspect_log, prepare, qualify

LOG = """ #p B3LYP/6-31G(d) Opt Freq
 MolRelay H2O qualification
 Charge = 0 Multiplicity = 1
 Stoichiometry H2O
 Optimization completed.
 Normal termination of Gaussian 16
 SCF Done:  E(RB3LYP) = -7.63D+01  A.U.
 Frequencies -- 1600.1 3700.2 3800.3
 Sum of electronic and thermal Free Energies= -76.25
 Normal termination of Gaussian 16
"""


class WaterProbe(unittest.TestCase):
    def test_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "probe"
            prepare(folder)
            self.assertTrue((folder / "water.gjf").read_bytes().endswith(b"\n\n"))
            with self.assertRaises(FileExistsError):
                prepare(folder)
            (folder / "water.log").write_bytes(LOG.encode())
            with self.assertRaises(ValueError):
                qualify(folder)
            (folder / "water.chk").write_bytes(b"synthetic")
            self.assertEqual(qualify(folder)["scf_hartree"], -76.3)

    def test_reject(self):
        for bad in [
            LOG + " Error termination",
            LOG + " Link1 in progress",
            LOG.replace("1600.1", "-100"),
            LOG.replace("H2O", "CO2"),
            LOG.replace("1600.1", "NaN"),
            LOG.replace("3800.3", ""),
            LOG.replace("Optimization completed.", ""),
            LOG.replace("Charge = 0", "Charge = 1"),
        ]:
            with self.assertRaises(ValueError):
                inspect_log(bad)
