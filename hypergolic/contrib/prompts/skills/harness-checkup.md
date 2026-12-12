Verify a project's harness works, and diagnose it when it doesn't. Docker runs on the host, not in containers, so inspect through host-side tools.

## Probe ladder
Escalate only as far as the question requires.
1. **Static** (free): config on disk — git root, prompt paths, sandbox model, egress policy, mounts
2. **Smoke** (seconds, Docker, no LLM): `run_readiness_probes` execs real commands in the project sandbox — container reachability, /app rw, git, detected test runners installed, egress matching policy — and emits a scorecard with a concrete fix per failure
3. **Full simulation** (minutes, LLM dollars): conduct a simulated session in the project (`activate_skill evaluation`) to see how an agent *behaves* at a gap. It spawns real sessions, so get user consent first

`validate_harness` owns structural config issues (duplicate ids, missing files, type errors).

## Diagnosing a sandbox that hangs or misbehaves
A `ProjectSandbox` compiles to `~/.hypergolic_internals/sandboxes/<config-id>.compose.yaml`, with a per-session resolved copy (dynamic ports injected) beside it.
- Compose project name: `hg` + sandbox id + first 12 chars of session id, lowercased.
- Lifecycle is lazy: first exec runs `up -d`; a failed `up` auto-tears-down partial state.
- DB truth is the `sandboxes` table (`history`): `status`, `compose_project`, `config_path`, `port_map`.

Work down the rungs and stop at the first broken one:
1. **Daemon**: `docker info`
2. **Compose view**: `docker compose -p <proj> -f <resolved-config> ps -a`. Exited → `docker logs <name>`. Stuck `Created`/unhealthy → healthcheck or `depends_on` gate
3. **Config**: read the resolved compose file. Wrong image, bad healthcheck, and missing env show up before any container starts. Cross-check the `ProjectSandbox`
4. **Image**: pull failures surface in `up` stderr. For slow builds, `docker buildx history ls` / `logs <id>` show per-step timings
5. **Exec basics**: `docker exec <name> sh -c 'true'`, then `ls /app`. Empty /app means workspace env unset or wrong workspace path
6. **Egress**: squid answers 403 for non-allowlisted domains (policy, not breakage). For allowlisted failures, check `docker logs <proj>-hypergolic-egress-1`. Allowlisting is domain-level; only proxy-honoring clients work
7. **Ports**: dynamic per session. Truth is `port_map` in the DB or `docker compose -p <proj> port <svc> <port>`

Then name the root cause and its layer (daemon / compose config / ProjectSandbox / image / egress), fix it in the harness (`activate_skill harness-sandbox`), and re-run `run_readiness_probes`.
