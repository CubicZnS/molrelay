# MolRelay · Product scope

One researcher wants to request a small-molecule calculation from a laptop, leave the workstation locked and retrieve auditable results later. A Mac mini holds the queue while a Windows workstation pulls work. The same pipeline must work on one Mac for development.

## Phase 1 — Prove the calculation path

- Accept a small set of unambiguous Chinese or English conformer requests and explicit SMILES. Show the interpreted job before submission.
- Run real RDKit ETKDGv3 and MMFF94s, export ranked SDF, a JSON record, a readable report and a Gaussian starting deck.
- Pass a fresh-install aspirin demo on macOS and Windows. Confirm convergence, units, identity, reproducibility parameters and structure readability.

## Phase 2 — Operate across machines

- Authenticated submission, status, cancellation and result retrieval. A single worker pulls each job, reports progress, persists results before delivery and retries transmission after outages.
- Test concurrent claims, controller restart, duplicate delivery, wrong roles, stale worker and corrupted artifacts. Then prove an actual laptop → mini → locked Windows → laptop run, including a network interruption.

## Phase 3 — Qualify Gaussian and agent tools

- Start with a fixed water Opt + Freq probe. Check termination, optimization, energy, three frequencies and local checkpoint. Test the installed Windows revision, lock screen and failure cases before enabling unattended Gaussian jobs.
- Compare multiple distinct aspirin candidates at the same electronic structure level. Review charge, multiplicity, environment, imaginary modes and thermal corrections before any thermodynamic ranking.
- Offer local screening tools early. Connect agent tools to remote execution only once physical acceptance passes. General natural language, arbitrary commands, commercial binaries, docking, public hosting, billing and multi-user access are outside the first release.

## Assumptions

Autonomous start, private repository, Python on all three computers, no paid APIs. Only the owner operates the clients. Research data stays on the selected machines. Code, plans and example outputs live together in iCloud. Active databases, virtual environments and scratch files stay on local disks.
