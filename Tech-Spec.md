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

## HTTP contract

All routes require a role-specific bearer value. Only a trusted HTTPS proxy may expose the loopback port outside the machine. The server accepts POST requests with explicit Content-Length up to 2,000,000 bytes. Result text is capped at 800,000 characters per file. Files are verified against transmitted digests and the summary must reference the queued job. Workers remain trusted scientific principals. A malicious authorized worker could fabricate data and recompute digests.

| Role | Method and path | Behavior |
| --- | --- | --- |
| Operator | POST /jobs | Idempotent Submission with a 32-hex ID and versioned Job. Conflicting reuse returns 409. |
| Operator | GET /jobs, /nodes | Up to 50 recent records or workers. Times are Unix seconds. |
| Operator | GET /jobs/{id}, /jobs/{id}/result | Job state and verified Result respectively. |
| Operator | POST /jobs/{id}/cancel | Fence queued or running work. |
| Worker | POST /claim | Claim with worker name and attempt ID. Repeat to recover a lost assignment. |
| Worker | POST /jobs/{id}/heartbeat | Return current state, refresh the timestamp for running jobs. |
| Worker | POST /jobs/{id}/finish | Accept a matching Delivery or replay the response for an identical completed delivery. |

Queued → running → succeeded or failed. Queued and running may become cancelled. Stale is a derived flag. Launch timeout is 300 seconds for RDKit. Child processes are isolated for reliability, not sandboxed for hostile workloads. Use individual trusted accounts on owned machines. The transport authenticates by role, not by unique device.

The local stdio MCP adapter invokes an ephemeral queue and writes a new output directory per request. Its tool schema contains no endpoint, shell, executable, file path, Gaussian keywords or credential fields. A host model may see the structure and the summary. Remote work remains a CLI operation.
