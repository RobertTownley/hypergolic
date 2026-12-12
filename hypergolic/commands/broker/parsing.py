from pydantic import BaseModel

from hypergolic.commands.argv import parser_for
from hypergolic.commands.parsers import UsageError
from hypergolic.harness.primitives.tool import Tool

_STDIN_HINT = (
    "`@-` expects the value on stdin — send it as a quoted heredoc:\n"
    "  cmd --flag @- <<'EOF'\n  any text, no escaping needed\n  EOF"
)


def fill_stdin(argv: list[str], stdin: str | None) -> list[str]:
    """Argv with `@-` tokens (bare or `--flag=@-`) replaced by the stdin text.

    Resolved before parse so policies, the approval card's parsed arguments,
    and handlers all see the real value; the raw invocation line keeps the
    marker, matching what was typed.
    """
    if not any(a == "@-" or a.endswith("=@-") for a in argv):
        return argv
    if not stdin:
        raise UsageError(_STDIN_HINT)
    value = stdin.rstrip("\n")
    return [
        value if a == "@-" else a[:-2] + value if a.endswith("=@-") else a
        for a in argv
    ]


def parse_argv(command: Tool, argv: list[str]) -> BaseModel | None:
    if command.input_schema is None:
        return None
    parse = command.parse
    if parse is None:

        parse = parser_for(command.argv, command.input_schema)
    parsed = parse(argv)
    if parsed is None:
        # A parser that yields nothing for a command that requires input would
        # otherwise reach the policy and the handler as `None`, producing an
        # approval card with no arguments and then an AttributeError.
        raise UsageError(f"could not read those arguments ({argv!r}).")
    return parsed

