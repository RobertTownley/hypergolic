"""Tests for the evaluate tool."""


from hypergolic.contrib.tools.evaluate import build_evaluate_tool


def test_empty_role_list_returns_none():
    assert build_evaluate_tool([]) is None
