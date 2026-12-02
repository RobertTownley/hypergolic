from datetime import UTC, datetime

from hypergolic.mcptools.sessions import clear_enabled_servers
from hypergolic.sessions import session_rows


def set_concluded_at(session_id: str) -> datetime:
    concluded_at = datetime.now(UTC)
    session_rows.update(session_id, concluded_at=concluded_at)
    clear_enabled_servers(session_id)
    return concluded_at
