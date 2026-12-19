# Durable decisions

- The priority is a reliable Windows pull worker for computational chemistry. Literature collection is out of scope.
- No general-purpose remote control. Use fixed calculation contracts. Avoid GUI automation and do not assume Gaussian 16W behaves like Gaussian on Unix.
- Keep code and examples in iCloud. Use local storage for SQLite, scratch and the outbox. Clone separately on each executing host.
- A lost heartbeat is insufficient evidence that a calculation stopped. Never automatically duplicate such a job.
- MMFF screening cannot establish a global free-energy minimum. Require real-machine validation before enabling unattended Gaussian.
