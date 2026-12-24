import subprocess
import sys
import unittest


class TestCLI(unittest.TestCase):
    def test_version(self):
        output = subprocess.check_output([sys.executable, "-m", "molrelay", "--version"])
        self.assertEqual(output.strip(), b"0.4.0")
