`/app` is bind-mounted from this session's workspace on the host, a per-session clone that's removed at teardown, not the user's checkout. A file under /app is already on the host, and `host_cmd` runs there by default
`host_cmd` runs unsandboxed on the host, in the workspace unless `--cwd DIR`, and the user approves each call. Timeout defaults to 60s; raise it with `--timeout SECONDS`
One argument is a shell line run verbatim on the host (pipes and `&&` run there); several are an exact argv
The approval card shows the command and `--cwd`, never file contents. Before running a script you wrote, show it to the user
Paths: `/app/x` in the sandbox is `x` in `host_cmd`. Other sandbox paths (`/tmp`, `/tools`) don't exist on the host; copy into /app first
Move a file to a lasting host location: write it under /app, then `host_cmd cp x ~/dest/x`
Run a script on the host: write it under /app, show it, then `host_cmd bash x.sh`
When the sandbox can't do a task (host apps, the keychain, unrestricted network), use the host; otherwise stay in the sandbox
Combine related steps into one call (`a && b`); each call costs the user an approval
Don't overwrite host files outside the workspace unless the user asked
On denial, read the reason and change approach; don't resend the same command
