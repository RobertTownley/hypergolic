from typing import Annotated

import pytest
from pydantic import BaseModel, create_model

from hypergolic.commands.flag_parser import (
    GrammarError,
    flag_parser,
    flag_usage,
    grammar,
)
from hypergolic.commands.parsers import UsageError
from hypergolic.harness.primitives.flags import Flag, Positional


class PrView(BaseModel):
    number: Annotated[int, Positional()]
    repo: Annotated[str | None, Flag("-R")] = None
    json_fields: Annotated[str | None, Flag("--json")] = None
    comments: bool = False
    label: list[str] = []


class Search(BaseModel):
    query: Annotated[list[str], Positional()]
    limit: int = 30


_parse_pr = flag_parser(PrView)
_parse_search = flag_parser(Search)


def parse(argv: list[str]) -> PrView:
    got = _parse_pr(argv)
    assert isinstance(got, PrView)
    return got


def search(argv: list[str]) -> Search:
    got = _parse_search(argv)
    assert isinstance(got, Search)
    return got


def test_positionals_flags_and_aliases_land_on_fields():
    got = parse(["123", "-R", "o/r", "--json", "title,body", "--comments"])
    assert got == PrView(number=123, repo="o/r", json_fields="title,body", comments=True)


def test_long_flags_take_inline_values():
    assert parse(["1", "--repo=o/r"]).repo == "o/r"


def test_switches_negate_with_no_prefix():
    assert parse(["1", "--no-comments"]).comments is False


def test_list_flags_accumulate_when_repeated():
    assert parse(["1", "--label", "a", "--label", "b"]).label == ["a", "b"]


def test_double_dash_ends_flags():
    got = search(["--", "--weird", "-x"])
    assert got.query == ["--weird", "-x"]


def test_variadic_positional_takes_every_bare_word():
    assert search(["a", "b", "--limit", "5"]) == Search(query=["a", "b"], limit=5)


def test_a_required_variadic_positional_reports_itself_missing():
    with pytest.raises(UsageError, match="missing <query>"):
        search(["--limit", "5"])


def test_negative_numbers_are_values_not_flags():
    class Offset(BaseModel):
        by: Annotated[int, Positional()]

    got = flag_parser(Offset)(["-3"])
    assert isinstance(got, Offset)
    assert got.by == -3


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["1", "-Ro/r"], "put a space after `-R`"),
        (["1", "-R=o/r"], "put a space after `-R`"),
        (["1", "--rep", "o/r"], "did you mean `--repo`"),
        (["1", "-X", "POST"], "unknown flag `-X`"),
        (["1", "--comments=yes"], "is a switch"),
        (["1", "--repo"], "needs a value"),
        (["1", "--repo", "--json", "x"], "needs a value"),
        (["1", "--repo", "--json=x"], "needs a value"),
        (["1", "--repo", "--no-comments"], "needs a value"),
        (["1", "--repo", "-Rx"], "needs a value"),
        (["1", "--repo", "a", "--repo", "b"], "more than once"),
        (["1", "2"], "unexpected extra arguments"),
        ([], "missing <number>"),
        (["abc"], "invalid arguments"),
    ],
)
def test_anything_outside_the_grammar_is_a_usage_error(argv, message):
    with pytest.raises(UsageError, match=message):
        parse(argv)


def test_usage_line_reflects_the_grammar():
    assert flag_usage("gh pr view", PrView) == (
        "gh pr view <number> [--repo|-R REPO] [--json JSON_FIELDS] [--comments] [--label LABEL]..."
    )


@pytest.mark.parametrize(
    "fields",
    [
        {"a": (Annotated[str, Positional(), Flag("-a")], ...)},
        {"a": (Annotated[str, Flag("-x")], ...), "b": (Annotated[str, Flag("-x")], ...)},
        {"a": (Annotated[str, Flag("-h")], ...)},
        {"a": (Annotated[list[str], Positional()], ...), "b": (Annotated[str, Positional()], ...)},
        {"a": (Annotated[str | None, Positional()], None), "b": (Annotated[str, Positional()], ...)},
    ],
)
def test_ambiguous_schemas_are_rejected(fields):
    with pytest.raises(GrammarError):
        grammar(create_model("Bad", **fields))


@pytest.mark.parametrize("names", [(), ("--a", "--b"), ("-ab",), ("R",)])
def test_malformed_flag_names_are_rejected(names):
    with pytest.raises(ValueError):
        Flag(*names)
