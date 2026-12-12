from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from types import UnionType
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel

from hypergolic.commands.parsers import ParseFn, UsageError, validate
from hypergolic.harness.primitives.flags import Flag, Positional

_NUMBER = re.compile(r"^-\d")

Kind = Literal["switch", "value", "multi"]


class GrammarError(Exception):
    pass


@dataclass(frozen=True)
class Option:
    key: str
    long: str
    shorts: tuple[str, ...]
    kind: Kind
    required: bool

    @property
    def spellings(self) -> tuple[str, ...]:
        return (self.long, *self.shorts)


@dataclass(frozen=True)
class Argument:
    key: str
    variadic: bool
    required: bool


@dataclass(frozen=True)
class Grammar:
    options: tuple[Option, ...]
    arguments: tuple[Argument, ...]

    def by_spelling(self) -> dict[str, Option]:
        return {s: o for o in self.options for s in o.spellings}


def _bare(annotation: Any) -> Any:
    if get_origin(annotation) in (Union, UnionType):
        members = [a for a in get_args(annotation) if a is not type(None)]
        if len(members) == 1:
            return members[0]
    return annotation


def _is_list(annotation: Any) -> bool:
    return get_origin(_bare(annotation)) in (list, tuple, set, frozenset)


def grammar(model: type[BaseModel]) -> Grammar:
    options: list[Option] = []
    arguments: list[Argument] = []
    for name, info in model.model_fields.items():
        key = info.alias or name
        flag = next((m for m in info.metadata if isinstance(m, Flag)), None)
        if any(isinstance(m, Positional) for m in info.metadata):
            if flag is not None:
                raise GrammarError(f"{model.__name__}.{name} cannot be both Positional and Flag")
            arguments.append(Argument(key, _is_list(info.annotation), info.is_required()))
            continue
        kind: Kind = (
            "switch" if _bare(info.annotation) is bool
            else "multi" if _is_list(info.annotation)
            else "value"
        )
        long = flag.long if flag and flag.long else "--" + name.replace("_", "-")
        options.append(Option(key, long, flag.shorts if flag else (), kind, info.is_required()))
    _check(model, options, arguments)
    return Grammar(tuple(options), tuple(arguments))


def _check(model: type[BaseModel], options: list[Option], arguments: list[Argument]) -> None:
    spellings = [s for o in options for s in o.spellings]
    clashes = {s for s in spellings if spellings.count(s) > 1} | (set(spellings) & {"--help", "-h"})
    if clashes:
        raise GrammarError(f"{model.__name__} reuses or reserves flag names: {sorted(clashes)}")
    if any(a.variadic for a in arguments[:-1]):
        raise GrammarError(f"{model.__name__}: only the last Positional may be a list")
    seen_optional = False
    for argument in arguments:
        if argument.required and seen_optional:
            raise GrammarError(f"{model.__name__}: required Positional '{argument.key}' follows an optional one")
        seen_optional = seen_optional or not argument.required


def _unknown(token: str, table: dict[str, Option]) -> UsageError:
    close = difflib.get_close_matches(token, list(table), n=1)
    hint = f"; did you mean `{close[0]}`?" if close else ""
    return UsageError(f"unknown flag `{token}`{hint}")


def _resolve(token: str, table: dict[str, Option]) -> tuple[Option, str | None, bool]:
    if token.startswith("--"):
        name, eq, inline = token.partition("=")
        option = table.get(name)
        negated = False
        if option is None and name.startswith("--no-"):
            option = table.get("--" + name[5:])
            if option is None or option.kind != "switch":
                raise _unknown(name, table)
            negated = True
        if option is None:
            raise _unknown(name, table)
        if eq and (option.kind == "switch"):
            raise UsageError(f"`{name}` is a switch and takes no value")
        return option, inline if eq else None, negated
    option = table.get(token)
    if option is not None:
        return option, None, False
    joined = table.get(token[:2])
    if joined is not None:
        if joined.kind == "switch":
            raise UsageError(f"pass `{token[:2]}` on its own; short flags don't combine")
        raise UsageError(f"put a space after `{token[:2]}`: `{token[:2]} {token[2:].lstrip('=')}`")
    raise _unknown(token, table)


def _is_flag(token: str, table: dict[str, Option]) -> bool:
    if token == "--":
        return True
    name = token.partition("=")[0] if token.startswith("--") else token
    if name in table or token[:2] in table:
        return True
    return name.startswith("--no-") and "--" + name[5:] in table


def flag_parser(model: type[BaseModel] | None) -> ParseFn:
    assert model is not None, "flag_parser requires an input schema"
    spec = grammar(model)
    table = spec.by_spelling()

    def parse(args: list[str]) -> BaseModel | None:
        payload: dict[str, Any] = {}
        words: list[str] = []
        i = 0
        while i < len(args):
            token = args[i]
            i += 1
            if token == "--":
                words.extend(args[i:])
                break
            if not token.startswith("-") or token == "-" or _NUMBER.match(token):
                words.append(token)
                continue
            option, value, negated = _resolve(token, table)
            if option.kind == "switch":
                if option.key in payload:
                    raise UsageError(f"`{option.long}` given more than once")
                payload[option.key] = not negated
                continue
            if value is None:
                if i >= len(args) or _is_flag(args[i], table):
                    raise UsageError(f"`{token}` needs a value")
                value = args[i]
                i += 1
            if option.kind == "multi":
                payload.setdefault(option.key, []).append(value)
            elif option.key in payload:
                raise UsageError(f"`{option.long}` given more than once")
            else:
                payload[option.key] = value
        for argument in spec.arguments:
            if argument.variadic and words:
                payload[argument.key], words = words, []
            elif words and not argument.variadic:
                payload[argument.key] = words.pop(0)
            elif argument.required:
                raise UsageError(f"missing <{argument.key}>")
        if words:
            raise UsageError(f"unexpected extra arguments {words!r}")
        missing = [o.long for o in spec.options if o.required and o.key not in payload]
        if missing:
            raise UsageError(f"missing {', '.join(f'`{m}`' for m in missing)}")
        return validate(model, payload)

    return parse


def flag_usage(command: str, model: type[BaseModel] | None) -> str:
    if model is None:
        return command
    spec = grammar(model)
    parts = [command]
    for argument in spec.arguments:
        word = f"<{argument.key}>" + ("..." if argument.variadic else "")
        parts.append(word if argument.required else f"[{word}]")
    for option in spec.options:
        names = "|".join(option.spellings)
        text = names if option.kind == "switch" else f"{names} {option.key.upper()}"
        if option.kind == "multi":
            text = f"[{text}]..."
        elif not option.required:
            text = f"[{text}]"
        parts.append(text)
    return " ".join(parts)
