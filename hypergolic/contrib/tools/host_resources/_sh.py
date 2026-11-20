"""Async host subprocess helper for the host_resources tools (never blocks the server loop)."""
import asyncio


async def sh(*args: str, timeout: float = 20) -> str:
    try:
        proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
    except OSError as e:
        return f"(error: {args[0]}: {e})"
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        return f"(error: {args[0]} timed out after {timeout}s)"
    if proc.returncode:
        return f"(error: {' '.join(args)} exit {proc.returncode}: {err.decode(errors='replace').strip()[:300]})"
    return out.decode(errors="replace")


def mib(kib: int | float) -> str:
    return f"{kib / 1024:,.0f}MiB"
