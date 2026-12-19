# Durable decisions

- The priority is a reliable Windows pull worker for computational chemistry. Literature collection is out of scope.
- No general-purpose remote control. Use fixed calculation contracts. Avoid GUI automation and do not assume Gaussian 16W behaves like Gaussian on Unix.
- Keep code and examples in iCloud. Use local storage for SQLite, scratch and the outbox. Clone separately on each executing host.
- A lost heartbeat is insufficient evidence that a calculation stopped. Never automatically duplicate such a job.
- MMFF screening cannot establish a global free-energy minimum. Require real-machine validation before enabling unattended Gaussian.
- Preserve heteroatom H positions in clustering. Heavy-atom-only RMSD collapsed distinct carboxylic OH orientations in the aspirin example.
- The tested Windows RDKit wheel supplied invalid type stubs. Scope the mypy skip to RDKit and keep native Windows real-chemistry tests.
- A Gaussian opt/freq output may contain intermediate normal termination markers. Validate the final step separately.
- Local MCP tools use an ephemeral controller. They do not inherit operator or remote worker credentials.

- The primary goal is Gaussian quantum chemistry. Keep MMFF outside quantum jobs. A SMILES draft uses geometry embedding only.
- SCF, IR and charges can have different layer semantics for ONIOM. Require manual review. Fragment-only population blocks must not replace whole-system charges.
- Transport success and scientific status are separate. Keep the 16W launch behind operator action until physical qualification.
