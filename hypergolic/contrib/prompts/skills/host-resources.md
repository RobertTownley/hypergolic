# Host Resources

Diagnose load on a macOS host (fan, heat, slow machine) from Hypergolic sessions. All tools are read-only and run on the host without approval.

## Tools, in order
1. `host_processes` — load vs CPU count, memory free %, swap, CPU/RSS by group. Shows which layer is hot: `orbstack-vm` (containers), `hypergolic` (server), or other apps.
2. `host_docker` — when `orbstack-vm` is hot. Per-sandbox CPU/RAM, joined to session status and last-update age. `--containers` shows each container.
3. `hypergolic_server_process` — when `hypergolic` is hot. Server CPU/RSS/threads/children, loop stalls with culprits, and per-session message-repair counts in errors.log.

## Reading the numbers
- CPU % is per core: 100% is one full core, and the ceiling is `cpus x 100`.
- `docker stats` shows Linux-side use only. The macOS `orbstack-vm` process adds virtualization overhead, so it usually reads higher.
- OrbStack keeps freed RAM. VM RSS can stay high after sandboxes stop, until OrbStack restarts.
- A sandbox with status `idle` or `concluded`, or with no session row (orphan), uses resources for no work.
- Many stalls in the same culprit mean sync work on the event loop. Many repairs in one session mean its history is repaired on each load.

## Past time and causes
These tools show load now. For where time went (slow turns, tools, DB queries, past stalls, sandbox memory over time), use `traces` from the parent `harness-performance` skill.
