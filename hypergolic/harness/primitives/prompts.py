from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Self

from pydantic import BaseModel, PrivateAttr, model_validator


def validate_prompt_exclusivity(self: Any) -> Any:
    set_count = sum(1 for x in [self.prompt, self.prompt_path, self.prompt_fn] if x is not None)
    if set_count > 1:
        raise ValueError("Specify at most one of 'prompt', 'prompt_path', or 'prompt_fn'")
    return self


@dataclass(frozen=True)
class PromptLayer:
    text: str | None = None
    path: str | None = None

    def read(self) -> str:
        if self.text is not None:
            return self.text
        assert self.path is not None
        file = Path(self.path).expanduser()
        if not file.exists():
            raise FileNotFoundError(f"Prompt file not found: {self.path}")
        return file.read_text()

    def expanded(self) -> PromptLayer:
        if self.path is None:
            return self
        return PromptLayer(path=str(Path(self.path).expanduser()))

    @classmethod
    def one_of(cls, path: str | Path | None, prompt: str | None) -> PromptLayer:
        if (path is None) == (prompt is None):
            raise ValueError("Specify exactly one of 'path' or 'prompt'")
        if prompt is not None:
            return cls(text=prompt)
        assert path is not None
        return cls(path=str(Path(path).expanduser()))


class PromptMixin(BaseModel):
    prompt_path: str | None = None
    prompt: str | None = None
    prompt_fn: Callable[..., str] | None = None
    _prepended_prompts: list[PromptLayer] = PrivateAttr(default_factory=list)
    _appended_prompts: list[PromptLayer] = PrivateAttr(default_factory=list)

    _validate_prompt = model_validator(mode="after")(validate_prompt_exclusivity)

    def model_copy(
        self,
        *,
        update: Mapping[str, Any] | None = None,
        deep: bool = False,
    ) -> Self:
        copied = super().model_copy(update=update, deep=deep)
        copied._prepended_prompts = list(self._prepended_prompts)
        copied._appended_prompts = list(self._appended_prompts)
        return copied

    def set_prompt(
        self,
        *,
        path: str | Path | None = None,
        prompt: str | None = None,
        prompt_fn: Callable[..., str] | None = None,
        clear_layers: bool = False,
    ) -> Self:
        if sum(x is not None for x in (path, prompt, prompt_fn)) > 1:
            raise ValueError("Specify at most one of 'path', 'prompt', or 'prompt_fn'")
        self.prompt_path = str(Path(path).expanduser()) if path is not None else None
        self.prompt = prompt
        self.prompt_fn = prompt_fn
        if clear_layers:
            self.clear_prompt_layers()
        return self

    def append_prompt(
        self,
        path: str | Path | None = None,
        prompt: str | None = None,
    ) -> Self:
        self._appended_prompts.append(PromptLayer.one_of(path, prompt))
        return self

    def prepend_prompt(
        self,
        path: str | Path | None = None,
        prompt: str | None = None,
    ) -> Self:
        self._prepended_prompts.append(PromptLayer.one_of(path, prompt))
        return self

    def clear_prompt_layers(self) -> Self:
        self._prepended_prompts.clear()
        self._appended_prompts.clear()
        return self

    def has_prompt_layers(self) -> bool:
        return bool(self._prepended_prompts or self._appended_prompts)

    def prompt_layer_paths(self) -> list[str]:
        paths: list[str] = [p.path for p in self._prepended_prompts if p.path is not None]
        if self.prompt_path is not None:
            paths.append(self.prompt_path)
        paths.extend(p.path for p in self._appended_prompts if p.path is not None)
        return paths

    def expand_prompt_paths(self) -> None:
        if self.prompt_path is not None:
            self.prompt_path = str(Path(self.prompt_path).expanduser())
        self._prepended_prompts = [p.expanded() for p in self._prepended_prompts]
        self._appended_prompts = [p.expanded() for p in self._appended_prompts]
