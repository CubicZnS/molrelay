"""Run only the bundled MolRelay modules in Python isolated mode."""

import sys
from pathlib import Path

if __name__ == "__main__":
    resources = Path(__file__).resolve().parent
    sys.path.insert(0, str(resources))
    from molrelay.operator_ui import main

    main(resources)
