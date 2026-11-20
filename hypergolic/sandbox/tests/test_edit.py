"""`edit` must never write a file on a hunk it is unsure about: a zero or
ambiguous match is a hard failure that leaves the file untouched."""


import pytest

from hypergolic.sandbox.edit import EditError, apply_hunks, parse_hunks


def hunk(old: str, new: str) -> str:
    return f"<<<<\n{old}\n====\n{new}\n>>>>\n"


def test_parse_many_hunks_keeps_text_verbatim():
    text = hunk("  a\n\tb", "") + hunk("x", "'q' \"r\" $z \\n")
    assert parse_hunks(text) == [("  a\n\tb", ""), ("x", "'q' \"r\" $z \\n")]


@pytest.mark.parametrize(
    "text, frag",
    [
        ("<<<<\na\n>>>>\n", ">>>> before ===="),
        ("<<<<\n====\nb\n>>>>\n", "empty find text"),
        ("<<<<\na\n====\nb\n", "unterminated"),
        ("stray\n<<<<\na\n====\nb\n>>>>\n", "outside a hunk"),
        ("<<<<\na\n<<<<\n", "inside an open hunk"),
        ("====\n", "outside a hunk"),
        ("", "no hunks"),
    ],
)
def test_parse_rejects_malformed_input(text, frag):
    with pytest.raises(EditError, match=frag):
        parse_hunks(text)


def test_apply_in_order_and_delete():
    out = apply_hunks("a\nb\nc\n", [("b\n", ""), ("a\nc", "a\nC")])
    assert out == "a\nC\n"


def test_apply_refuses_zero_or_ambiguous_matches():
    with pytest.raises(EditError, match="hunk 1: no match"):
        apply_hunks("a\n", [("z", "y")])
    with pytest.raises(EditError, match="hunk 2: 2 matches"):
        apply_hunks("a\nb\nb\n", [("a", "A"), ("b", "B")])
    assert apply_hunks("a\nb\nb\n", [("b", "B")], all_=True) == "a\nB\nB\n"


def test_no_match_diagnostic_points_at_the_divergent_line():
    with pytest.raises(EditError) as exc:
        apply_hunks("one\ntwo\nthree\n", [("one\ntwo\nfour", "")])
    assert "lines 1-2 match the first 2 of 3" in str(exc.value)
    assert "'three'" in str(exc.value) and "'four'" in str(exc.value)
    with pytest.raises(EditError, match="different whitespace at line 2"):
        apply_hunks("one\ntwo \nthree\n", [("two\nthree", "")])
