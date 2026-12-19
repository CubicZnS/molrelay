# MolRelay technical spec

Python 3.12–3.14, FastAPI with Uvicorn bound to IPv4 loopback, strict Pydantic JSON contracts, SQLite on the controller, stdlib HTTP client, RDKit on workers. Single-node CLI first. Optional private HTTPS via Tailscale Serve. Separate operator and worker credentials supplied interactively. No credentials in files, jobs or URLs.

## Boundaries

- molrelay/contracts.py defines allowed requests and results. The local planner uses a finite grammar. Unknown intent fails closed.
- molrelay/controller.py persists jobs and serializes writes with BEGIN IMMEDIATE. Operator submits, lists, inspects, cancels and downloads. Worker claims, sends heartbeats and finishes a specific attempt.
- molrelay/worker.py runs one job at a time in an isolated child process. It writes a local journal and a durable outbox before HTTP delivery. A disconnected worker retains ownership. The operator sees a stale heartbeat and can fence a lost attempt by cancelling it. No automatic reassignment.
- molrelay/chemistry.py produces a bounded set of text artifacts. SHA-256 covers each UTF-8 artifact. Fixed filenames prevent remote path injection. Gaussian testing is local and opt-in.
- molrelay/__main__.py exposes plan, submit, status, fetch, cancel, serve, worker and demo. JSON goes to stdout for automation. No GUI or shell execution API.

## Verification & operations

Use unittest, Ruff, mypy and an end-to-end temporary controller with live HTTP. Windows starts in the logged-in user's session. Run the controller from a local checkout on the mini. A single private queue avoids a broker and shared-filesystem locks. Inline text is for small jobs only. Transfer of large checkpoint files requires a separate, resumable transport later.
