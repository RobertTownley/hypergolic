import json
from typing import Any


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        return json.dumps(value, separators=(",", ":"), default=str)
    return value.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n")


def tsv(payload: dict[str, Any], vertical: bool = False) -> str:
    if "rowcount" in payload:
        return f"rowcount: {payload['rowcount']}"
    cols, rows = payload["columns"], payload["rows"]
    if vertical and len(rows) == 1:
        return "\n".join(f"{c}\t{_cell(rows[0][c])}" for c in cols)
    lines = ["\t".join(cols)]
    lines += ["\t".join(_cell(row[c]) for c in cols) for row in rows]
    total = payload.get("total")
    if not rows:
        lines.append("(0 rows)")
    elif total is not None and total > len(rows):
        lines.append(f"({len(rows)} of {total} rows; raise --limit)")
    elif "capped" in payload:
        lines.append(f"(first {payload['capped']} rows; add a limit or aggregate)")
    if note := payload.get("note"):
        lines.append(f"({note})")
    return "\n".join(lines)
