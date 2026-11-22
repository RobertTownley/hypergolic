"""Succinct, lossless-on-failure shaping for common shell outputs."""

from __future__ import annotations

import re
from collections import Counter

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_GIT_HINT = re.compile(r'^\s*\(use "git .+\)\s*$')
_DIFF_HEADER = re.compile(r"^diff --git a/(.+?) b/(.+)$")
_LOCKFILES = frozenset(
    {"uv.lock", "pnpm-lock.yaml", "package-lock.json", "yarn.lock", "Cargo.lock", "poetry.lock"}
)
_LOCKFILE_MIN_LINES = 20

_PYTEST_START = re.compile(r"^=+ test session starts =+$")
_PYTEST_META = re.compile(
    r"^(?:platform .+ -- Python |cachedir:|rootdir:|configfile:|plugins:|"
    r"collecting \.\.\.|collected \d+ items|created: \d+/\d+ workers|\d+ workers \[\d+ items\])"
)
_PYTEST_SUMMARY = re.compile(r"^=+ .*\bpassed\b.* in [\d.]+s.* =+$")
_PYTEST_BAD = re.compile(r"\b(?:failed|errors?)\b|^=+ (?:FAILURES|ERRORS) =+")
_PYTEST_DOTS = re.compile(r"^[.s]+(?:\s+\[\s*\d+%\])?$")

_VITEST_PASS_SUMMARY = re.compile(r"^\s*Test Files\s+\d+ passed\b")
_VITEST_FAIL = re.compile(r"^\s*FAIL\s|\bfailed\b")
_VITEST_NOISE = re.compile(r"^\s*(?:RUN\s+v\d|\u2713\s+\S+)")

_WARNING = re.compile(r"(?:^warning:|^WARN\s|\b\w*Warning:)")


def _collapse_lockfile_diffs(lines: list[str]) -> list[str]:
    out: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        m = _DIFF_HEADER.match(lines[i])
        if not m or m[2].rsplit("/", 1)[-1] not in _LOCKFILES:
            out.append(lines[i])
            i += 1
            continue
        j = i + 1
        while j < n and not _DIFF_HEADER.match(lines[j]):
            j += 1
        body = lines[i + 1 : j]
        if len(body) <= _LOCKFILE_MIN_LINES:
            out.extend(lines[i:j])
        else:
            added = sum(1 for ln in body if ln.startswith("+") and not ln.startswith("+++"))
            removed = sum(1 for ln in body if ln.startswith("-") and not ln.startswith("---"))
            out.append(f"[{m[2]}: +{added} -{removed} lines omitted]")
        i = j
    return out


def _trim_pytest(lines: list[str]) -> list[str]:
    if not any(_PYTEST_START.match(ln) for ln in lines):
        return lines
    passed_cleanly = any(_PYTEST_SUMMARY.match(ln) for ln in lines) and not any(
        _PYTEST_BAD.search(ln) for ln in lines
    )
    out: list[str] = []
    for ln in lines:
        if _PYTEST_META.match(ln):
            continue
        if passed_cleanly and (
            _PYTEST_START.match(ln) or _PYTEST_DOTS.match(ln.strip()) or not ln.strip()
        ):
            continue
        out.append(ln)
    return out


def _trim_vitest(lines: list[str]) -> list[str]:
    if not any(_VITEST_PASS_SUMMARY.match(ln) for ln in lines):
        return lines
    if any(_VITEST_FAIL.search(ln) for ln in lines):
        return lines
    return [ln for ln in lines if not _VITEST_NOISE.match(ln)]


def _dedupe_warnings(lines: list[str]) -> list[str]:
    counts = Counter(ln for ln in lines if _WARNING.search(ln))
    dupes = {ln for ln, c in counts.items() if c >= 3}
    if not dupes:
        return lines
    seen: set[str] = set()
    out: list[str] = []
    for ln in lines:
        if ln in dupes:
            if ln in seen:
                continue
            seen.add(ln)
            out.append(f"[x{counts[ln]}] {ln}")
        else:
            out.append(ln)
    return out


def shape_shell_text(text: str) -> str:
    cleaned = _ANSI.sub("", text)
    lines = [ln for ln in cleaned.split("\n") if not _GIT_HINT.match(ln)]
    lines = _dedupe_warnings(_trim_vitest(_trim_pytest(_collapse_lockfile_diffs(lines))))
    shaped = "\n".join(lines)
    return text if shaped == text else shaped
