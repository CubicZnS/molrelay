import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from molrelay.winenv import discover, find_gaussian, gaussian_env, resources


class WinEnvTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.install = self.root / "G16W"
        self.install.mkdir()
        (self.install / "g16.exe").write_bytes(b"MZ")
        (self.install / "formchk.exe").write_bytes(b"MZ")
        (self.install / "cubegen.exe").write_bytes(b"MZ")
        (self.install / "release_a03.txt").write_text(
            "Gaussian 16 Revision A.03 Release Notes\n", encoding="latin1"
        )
        self.scratch = self.root / "scratch"
        self.scratch.mkdir()
        (self.install / "g16w.ini").write_text(
            "[File]\nBin_Path=G16W\nScratchDir_Path=" + str(self.scratch) + "\n",
            encoding="utf-8",
        )

    def test_find_explicit_and_candidate(self):
        with patch.dict(os.environ, {}, clear=False):
            for key in ("MOLRELAY_G16_EXE", "GAUSS_EXEDIR"):
                os.environ.pop(key, None)
            exe, source = find_gaussian(self.install / "g16.exe")
            self.assertEqual((exe, source), ((self.install / "g16.exe").resolve(), "explicit"))
            exe, source = find_gaussian(
                candidates=[self.root / "none" / "g16.exe", self.install / "g16.exe"]
            )
            self.assertEqual(exe, (self.install / "g16.exe").resolve())
            self.assertEqual(source, "candidate")
            self.assertEqual(find_gaussian(candidates=[self.root / "none"])[0], None)
        with self.assertRaises(ValueError):
            find_gaussian(self.install / "missing.exe")

    def test_environment_variable_sources(self):
        with patch.dict(os.environ, {"GAUSS_EXEDIR": str(self.install)}, clear=False):
            os.environ.pop("MOLRELAY_G16_EXE", None)
            self.assertEqual(find_gaussian()[1], "GAUSS_EXEDIR")
        with patch.dict(
            os.environ, {"MOLRELAY_G16_EXE": str(self.install / "g16.exe")}, clear=False
        ):
            self.assertEqual(find_gaussian()[1], "MOLRELAY_G16_EXE")
        with (
            patch.dict(
                os.environ, {"MOLRELAY_G16_EXE": str(self.install / "no.exe")}, clear=False
            ),
            self.assertRaises(ValueError),
        ):
            find_gaussian()

    def test_discover_reads_ini_and_release_notes(self):
        info = discover(self.install / "g16.exe")
        self.assertTrue(info["found"])
        self.assertEqual(info["version"], "Gaussian 16 Revision A.03")
        self.assertEqual(info["scratch"], str(self.scratch))
        self.assertEqual(info["formchk"], str((self.install / "formchk.exe").resolve()))
        self.assertEqual(info["warnings"], [])
        (self.install / "formchk.exe").unlink()
        self.scratch.rmdir()
        info = discover(self.install / "g16.exe")
        self.assertIsNone(info["formchk"])
        self.assertTrue(any("formchk" in w for w in info["warnings"]))
        self.assertTrue(any("Scratch" in w for w in info["warnings"]))

    def test_missing_install_is_reported(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MOLRELAY_G16_EXE", None)
            os.environ.pop("GAUSS_EXEDIR", None)
            info = discover(candidates=[self.root / "missing" / "g16.exe"])
        self.assertEqual(info["found"], False)
        self.assertIsNone(info["exe"])
        self.assertIsNone(info["source"])

    def test_gaussian_env_and_resources(self):
        env = gaussian_env(self.install / "g16.exe")
        self.assertEqual(env["GAUSS_EXEDIR"], str(self.install.resolve()))
        self.assertTrue(env["PATH"].startswith(str(self.install.resolve())))
        info = resources(self.root)
        self.assertGreaterEqual(info["logical_cpu"], 1)
        self.assertGreater(info["available_bytes"], 0)
        self.assertGreater(info["free_disk_bytes"], 0)


if __name__ == "__main__":
    unittest.main()
