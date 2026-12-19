"""Local stdio tools. No remote endpoints, arbitrary paths or executable arguments."""

import argparse
import json
import threading
from pathlib import Path
from typing import Annotated

from mcp.server import MCPServer
from pydantic import Field

from .client import export
from .contracts import Job, plan
from .local import calculate


def build_server(root: Path) -> MCPServer:
    mcp = MCPServer(
        "MolRelay",
        log_level="ERROR",
        instructions="Local MMFF94s screening only. Report assumptions and energy units. Never call the selected structures global or free energy minima.",
    )
    busy = threading.Lock()

    @mcp.tool()
    def plan_conformers(request: Annotated[str, Field(min_length=1, max_length=100)]) -> dict:
        """Resolve a supported aspirin, ethanol, butane or caffeine request. No calculation."""
        return plan(request).model_dump()

    @mcp.tool()
    def screen_conformers(
        smiles: Annotated[str, Field(min_length=1, max_length=180)],
        samples: Annotated[int, Field(ge=1, le=128)] = 64,
    ) -> dict:
        """Run a local ETKDGv3/MMFF94s screen for one neutral molecule with explicit stereo. Writes a new result directory. No DFT, docking, solvent or free energies."""
        job = Job(smiles=smiles, samples=samples)
        if not busy.acquire(blocking=False):
            return {"error": "busy"}
        try:
            job_id, result = calculate(job)
            if result.error:
                return {"error": result.error}
            export(result, root / job_id)
            return {
                "job_id": job_id,
                "summary": json.loads(result.files["summary.json"].text),
                "report": result.files["report.md"].text,
                "files": list(result.files),
            }
        finally:
            busy.release()

    return mcp


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("results") / "agent")
    build_server(parser.parse_args().root).run(transport="stdio")
