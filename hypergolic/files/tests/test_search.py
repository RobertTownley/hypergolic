"""Tests for hypergolic.files.search."""

from pathlib import Path


from hypergolic.files.search import (
    _parse_search_output,
)


# ── search_file_names ───────────────────────────────────────────────


# ── _parse_search_output ────────────────────────────────────────────


class TestParseSearchOutput:
    def test_parses_path_line_text_triples(self):
        stdout = "/repo/src/a.py:10:hello world\n/repo/src/b.py:20:foo bar\n"
        results = _parse_search_output(stdout, Path("/repo"), 50)
        assert len(results) == 2
        assert results[0].path == "src/a.py"
        assert results[0].line == 10
        assert results[0].text == "hello world"

    def test_keeps_path_when_not_relative_to_root(self):
        results = _parse_search_output("other/a.py:5:text\n", Path("/repo"), 50)
        assert results[0].path == "other/a.py"

    def test_skips_empty_lines_and_separators(self):
        results = _parse_search_output("\n--\n/repo/a.py:1:x\n", Path("/repo"), 50)
        assert len(results) == 1

    def test_skips_malformed_lines(self):
        results = _parse_search_output("just-a-path\n/repo/a.py:1:ok\n", Path("/repo"), 50)
        assert len(results) == 1

    def test_respects_max_results(self):
        stdout = "\n".join(f"/repo/f{i}.py:{i}:text" for i in range(100))
        assert len(_parse_search_output(stdout, Path("/repo"), 3)) == 3

    def test_skips_lines_with_non_integer_line_number(self):
        results = _parse_search_output("/repo/a.py:abc:text\n", Path("/repo"), 50)
        assert results == []

    def test_truncates_text_to_200_chars(self):
        stdout = f"/repo/a.py:1:{'x' * 300}\n"
        results = _parse_search_output(stdout, Path("/repo"), 50)
        assert results[0].text is not None
        assert len(results[0].text) == 200


# ── _search_contents_rg ────────────────────────────────────────────


# ── _search_contents_python ─────────────────────────────────────────


# ── search_file_contents (dispatch) ────────────────────────────────
