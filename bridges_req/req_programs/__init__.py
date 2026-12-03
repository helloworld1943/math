"""Inspectable rule registry. Grouped programs share an explicitly reported file."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Rule:
    name: str
    module: str
    concepts: tuple[str, ...]
    depends_on: tuple[str, ...]
    services: tuple[str, ...]
    validate: Callable | None = None
    infer: Callable | None = None
    evaluate: Callable | None = None
    type_value: Callable | None = None
    execute: Callable | None = None
    supported: bool = True


REGISTRY: dict[str, Rule] = {}


def register(names, *, concepts=(), depends_on=(), services=(), supported=True):
    def decorate(cls):
        for name in names.split():
            if name in REGISTRY:
                raise RuntimeError(f"Duplicate rule program {name}")
            REGISTRY[name] = Rule(
                name, cls.__module__, tuple(concepts), tuple(depends_on), tuple(services),
                *(getattr(cls, hook, None) for hook in
                  ("validate", "infer", "evaluate", "type_value", "execute")),
                supported,
            )
        return cls
    return decorate


def load():
    from . import graph, values, types, bindings, functions, records, statements, unsupported
