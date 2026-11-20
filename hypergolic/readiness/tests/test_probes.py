

from hypergolic.readiness.probes import (
    ProbeResult,
    render_scorecard,
)


def test_render_scorecard_lists_fixes():
    results = [
        ProbeResult("a", "static", True, "fine"),
        ProbeResult("b", "smoke", False, "broken", fix="do X"),
        ProbeResult("c", "smoke", None, "skipped"),
    ]
    card = render_scorecard(results)
    assert "[PASS] a" in card and "[FAIL] b" in card and "[SKIP] c" in card
    assert "fix: do X" in card
    assert "1 failing" in card
