import asyncio
from typing import Any
from unittest.mock import MagicMock

import pytest

from hypergolic.telemetry import exec_metrics
from hypergolic.telemetry.exec_metrics import (
    ExecMeter,
    _container_cpu,
    evict_container_ids,
    program_of,
)


@pytest.mark.parametrize(("command", "expected"), [
    ("git status", "git"),
    ("cd /app && uv run pytest -x hypergolic", "pytest"),
    ("FOO=1 timeout 30 /usr/bin/python -c 'x'", "python"),
    ("cd /app; npx vitest run", "vitest"),
    ("cd /app", "other"),
    ("echo 'unterminated", "echo"),
    ("set -e\ngit fetch origin", "git"),
    ("cd /tmp; export TOKEN=x; uv run /shared/main.py ui shot /", "main.py"),
    ("set -euo pipefail", "other"),
])
def test_program_of(command: str, expected: str) -> None:
    assert program_of(command) == expected


@pytest.mark.asyncio
async def test_fast_exec_meter_skips_docker_stats(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(exec_metrics, "_cpu_reads_enabled", True)
    monkeypatch.setattr(exec_metrics, "_BASELINE_DELAY_S", 0.5)
    labeled = MagicMock()
    stats = MagicMock()
    monkeypatch.setattr(exec_metrics.docker_api, "labeled_containers", labeled)
    monkeypatch.setattr(exec_metrics.docker_api, "container_stats", stats)

    meter = ExecMeter(MagicMock(), "proj", "dev", "rg foo")
    await meter.finish()
    await asyncio.sleep(0)

    labeled.assert_not_called()
    stats.assert_not_called()


def test_container_cpu_caches_id_and_recovers_on_stale_container(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(exec_metrics, "_CONTAINER_IDS", {})
    ids = [[{"Id": "cid-1"}], [{"Id": "cid-2"}]]
    labeled = MagicMock(side_effect=lambda *_a: ids.pop(0))
    calls = 0

    def fake_stats(cid: str) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        if cid == "cid-1" and calls > 2:
            raise RuntimeError("no such container")
        return {"cpu_stats": {"cpu_usage": {"total_usage": 2_000_000_000}}}

    monkeypatch.setattr(exec_metrics.docker_api, "labeled_containers", labeled)
    monkeypatch.setattr(exec_metrics.docker_api, "container_stats", fake_stats)

    assert _container_cpu("proj", "dev") == 2.0
    assert _container_cpu("proj", "dev") == 2.0
    assert labeled.call_count == 1
    assert _container_cpu("proj", "dev") == 2.0
    assert labeled.call_count == 2


def test_evict_container_ids_removes_only_matching_project(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache = {("p1", "dev"): "c1", ("p1", "db"): "c2", ("p2", "dev"): "c3"}
    monkeypatch.setattr(exec_metrics, "_CONTAINER_IDS", cache)
    evict_container_ids("p1")
    assert cache == {("p2", "dev"): "c3"}
