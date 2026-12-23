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
- The deployed win01 uses a Windows v0.3 Gaussian worker with per-attempt progress files. The Mac mini queue and this checkout use v0.2. Do not assume the local worker matches win01. The MacBook panel uses authenticated SSH for read-only monitoring and matches the controller assignment to Windows process evidence. A running queue entry alone only confirms ownership.
- Panel 1.1 uses the existing private HTTPS API for submission and retrieval. Review a locally generated Gaussian deck before authorizing its exact submission. Keep the per-action Operator passphrase outside WebKit. The finite Chinese grammar and offline chemicals index require no model API. CAS identifies a substance, not a unique 3D geometry or electronic state.
- Panel 1.2 keeps structure-v1 and template-v1 local and pins the submitted gaussian-v1 deck. Source and conformer receipts live on the authorizing Mac. Never allow plain image/CDX fallback, enhanced stereo groups or silent fragment selection. ChemDraw 23.1.1 Copy As SMILES worked for the S-lactic example. Ordinary Copy did not provide accepted text.
- The M2 isolated three-host run used the 2895243 mini and 68271e1 Windows checkout. Only five exact water inputs have independent 16W A.03 comparisons. The older refine reference differs beyond tolerance. Preserve separate low-level thermochemistry and final SP. See docs/M2-Validation.md.
