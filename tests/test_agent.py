import sys
import tempfile
import unittest
from pathlib import Path

from mcp import Client, StdioServerParameters


class AgentTest(unittest.IsolatedAsyncioTestCase):
    async def test_stdio(self):
        with tempfile.TemporaryDirectory() as root:
            params = StdioServerParameters(
                command=sys.executable, args=["-m", "molrelay.agent", "--root", root]
            )
            async with Client(params) as client:
                tools = await client.list_tools()
                self.assertEqual(
                    {t.name for t in tools.tools}, {"plan_conformers", "screen_conformers"}
                )
                plan = await client.call_tool("plan_conformers", {"request": "乙醇的最佳构象"})
                self.assertFalse(plan.is_error)
                result = await client.call_tool(
                    "screen_conformers", {"smiles": "CCO", "samples": 4}
                )
                self.assertFalse(result.is_error)
                self.assertIn("C2H6O", str(result.content))
                self.assertEqual(len(list(Path(root).glob("*/report.md"))), 1)
                bad = await client.call_tool(
                    "screen_conformers", {"smiles": "CCO", "samples": 999}
                )
                self.assertTrue(bad.is_error)
                self.assertEqual(len(list(Path(root).glob("*/report.md"))), 1)
