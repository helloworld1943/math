"""Evaluate one fixed realization without mutating its description graph."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Mapping

from node import Node

from . import integers
from .language import BridgesError, Program


class Status(str, Enum):
    SATISFIED = "Satisfied"
    VIOLATED = "Violated"
    UNRESOLVED = "Unresolved"
    INVALID_INPUT = "InvalidInput"


@dataclass(frozen=True)
class RequirementResult:
    node: Node
    name: str
    context: str
    status: Status
    arguments: tuple[int | str | None, ...]
    missing: tuple[str, ...] = ()
    error: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "node": self.node.number, "requirement": self.name,
            "context": self.context or "<root>", "status": self.status.value,
            "arguments": list(self.arguments), "missing": list(self.missing),
            "error": self.error,
        }


@dataclass(frozen=True)
class Evaluation:
    context: str
    values: Mapping[str, int | None]
    missing: Mapping[str, tuple[str, ...]]
    errors: Mapping[str, str]
    requirements: tuple[RequirementResult, ...]

    @property
    def status(self) -> Status:
        statuses = {result.status for result in self.requirements}
        if self.errors or Status.INVALID_INPUT in statuses:
            return Status.INVALID_INPUT
        if Status.VIOLATED in statuses:
            return Status.VIOLATED
        if self.missing or Status.UNRESOLVED in statuses:
            return Status.UNRESOLVED
        return Status.SATISFIED

    def as_dict(self) -> dict[str, object]:
        return {
            "context": self.context or "<root>", "status": self.status.value,
            "values": dict(self.values), "missing": dict(self.missing),
            "errors": dict(self.errors),
            "requirements": [result.as_dict() for result in self.requirements],
        }


@dataclass(frozen=True)
class _Value:
    number: int | None = None
    missing: frozenset[str] = frozenset()
    error: str | None = None

    def resolved(self) -> int:
        if self.number is None or self.missing or self.error is not None:
            raise RuntimeError("An unresolved value reached checked integer evaluation")
        return self.number


def evaluate(program: Program, bindings: Mapping[str, object] | None = None, *, context: str = "") -> Evaluation:
    if not isinstance(context, str) or context not in program.contexts:
        raise BridgesError("input", f"Unknown context {context!r}")
    if bindings is None:
        bindings = {}
    if not isinstance(bindings, Mapping):
        raise BridgesError("input", "Bindings must be a name-to-value mapping")
    supplied = dict(bindings)

    def visible(owner: str) -> bool:
        return not owner or context == owner or context.startswith(owner + ".")

    for name in supplied:
        if not isinstance(name, str) or name not in program.symbols:
            raise BridgesError("input", f"Unknown binding {name!r}")
        info = program.descriptions[program.symbols[name]]
        if not visible(info.context):
            raise BridgesError("input", f"Binding '{name}' is outside the selected context")
        if info.kind != "Input":
            raise BridgesError("input", f"'{name}' is computed; only declared input nodes accept bindings")

    computed: dict[Node, _Value] = {}
    results: list[RequirementResult] = []
    for node in program.graph.node_order:
        info = program.descriptions[node]
        if not visible(info.context):
            continue
        text = node.value.decode("ascii") if node.value is not None else ""
        try:
            if info.kind == "Input":
                if text not in supplied:
                    computed[node] = _Value(missing=frozenset((text,)))
                else:
                    try:
                        computed[node] = _Value(number=integers.integer(supplied[text]))
                    except integers.IntegerInputError as error:
                        computed[node] = _Value(error=str(error))
            elif info.kind == "Integer":
                computed[node] = _Value(number=integers.integer(int(text)))
            elif info.kind in ("Operation", "Binding"):
                arguments = [computed[arg] for arg in info.arguments]
                error = next((arg.error for arg in arguments if arg.error is not None), None)
                missing = frozenset().union(*(arg.missing for arg in arguments))
                if error is not None or missing:
                    computed[node] = _Value(missing=missing, error=error)
                elif info.kind == "Binding":
                    computed[node] = arguments[0]
                else:
                    try:
                        computed[node] = _Value(number=integers.compute(text, tuple(arg.resolved() for arg in arguments)))
                    except integers.IntegerInputError as error:
                        computed[node] = _Value(error=str(error))
            elif info.kind == "Requirement":
                if text == "Req_IsParam":
                    subject = info.arguments[0]
                    results.append(RequirementResult(
                        node, text, info.context, Status.SATISFIED,
                        (subject.value.decode("ascii"), info.context or "<root>"),
                    ))
                    continue
                arguments = [computed[arg] for arg in info.arguments]
                missing = tuple(sorted(set().union(*(arg.missing for arg in arguments))))
                error = next((arg.error for arg in arguments if arg.error is not None), None)
                status = Status.INVALID_INPUT if error is not None else Status.UNRESOLVED if missing else None
                values = tuple(arg.number for arg in arguments)
                if status is None:
                    try:
                        status = Status.SATISFIED if integers.check(
                            text, tuple(arg.resolved() for arg in arguments),
                        ) else Status.VIOLATED
                    except integers.IntegerInputError as failure:
                        error, status = str(failure), Status.INVALID_INPUT
                results.append(RequirementResult(node, text, info.context, status, values, missing, error))
        except integers.IntegerLimitError as error:
            raise BridgesError("limit", str(error), info.line, info.column) from error

    values: dict[str, int | None] = {}
    missing: dict[str, tuple[str, ...]] = {}
    errors: dict[str, str] = {}
    for name, node in program.symbols.items():
        if node not in computed:
            continue
        result = computed[node]
        values[name] = result.number
        if result.missing:
            missing[name] = tuple(sorted(result.missing))
        if result.error is not None:
            errors[name] = result.error
    return Evaluation(context, MappingProxyType(values), MappingProxyType(missing),
                      MappingProxyType(errors), tuple(results))
