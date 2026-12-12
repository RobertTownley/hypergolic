from __future__ import annotations


class Flag:
    __slots__ = ("long", "shorts")

    def __init__(self, *names: str) -> None:
        longs = [n for n in names if n.startswith("--")]
        shorts = tuple(n for n in names if not n.startswith("--"))
        malformed = [n for n in shorts if len(n) != 2 or n[0] != "-" or not n[1].isalpha()]
        if not names or len(longs) > 1 or malformed:
            raise ValueError(
                f"Flag{names!r}: give at most one `--long` name and any number of `-x` aliases"
            )
        self.long: str | None = longs[0] if longs else None
        self.shorts: tuple[str, ...] = shorts

    def __repr__(self) -> str:
        names = ([self.long] if self.long else []) + list(self.shorts)
        return f"Flag({', '.join(repr(n) for n in names)})"


class Positional:
    __slots__ = ()

    def __repr__(self) -> str:
        return "Positional()"
