"""Generic requirement scheduling, dependency recording and memoized judgments."""

from collections.abc import Callable
from dataclasses import dataclass, field
import inspect

from node import Node
from .model import LanguageError, Program


class Rejected(Exception):
    """A checked obligation failed, or could not conclude because a premise failed."""


@dataclass(frozen=True)
class Rule:
    name: str
    layer: str
    meaning: str
    inputs: str
    assumptions: str
    conclusion: str
    primitive: str
    implementation: Callable


RULES: dict[str, Rule] = {}


def rule(name: str, layer: str, meaning: str, inputs: str, assumptions: str,
         conclusion: str, primitive: str):
    def register(function: Callable) -> Callable:
        if name in RULES:
            raise RuntimeError(f"Duplicate rule {name}")
        RULES[name] = Rule(name, layer, meaning, inputs, assumptions,
                           conclusion, primitive, function)
        return function
    return register


@dataclass
class Obligation:
    id: int
    rule: str
    arguments: tuple
    status: str = "checking"
    result: object = None
    message: str = ""
    premises: list[int] = field(default_factory=list)


class Checker:
    def __init__(self, program: Program) -> None:
        self.program = program
        self.obligations: list[Obligation] = []
        self.cache: dict[tuple, Obligation] = {}
        self.stack: list[Obligation] = []
        self.roots: list[dict[str, object]] = []

    def require(self, name: str, *arguments):
        key = (name, arguments)
        parent = self.stack[-1] if self.stack else None
        obligation = self.cache.get(key)
        if obligation is None:
            if len(self.obligations) >= 10000 or len(self.stack) >= 160:
                raise LanguageError("Checking limit exceeded (10000 obligations / 160 levels)")
            obligation = Obligation(len(self.obligations), name, arguments)
            self.cache[key] = obligation
            self.obligations.append(obligation)
            if parent is not None:
                parent.premises.append(obligation.id)
            self.stack.append(obligation)
            try:
                obligation.result = RULES[name].implementation(self, *arguments)
                obligation.status = "satisfied"
                obligation.message = "Established from the listed premises." if obligation.premises else "Primitive check passed."
            except Rejected as error:
                obligation.status = "blocked" if any(
                    self.obligations[index].status != "satisfied" for index in obligation.premises
                ) else "violated"
                obligation.message = str(error)
            finally:
                self.stack.pop()
        elif parent is not None:
            parent.premises.append(obligation.id)
        if obligation.status != "satisfied":
            raise Rejected(f"Premise #{obligation.id} ({name}) did not succeed; inspect that judgment.")
        return obligation.result

    @staticmethod
    def ensure(condition: bool, message: str) -> None:
        if not condition:
            raise Rejected(message)

    def check(self) -> bool:
        for label, name, arguments in self.program.roots:
            try:
                self.require(name, *arguments)
            except Rejected:
                pass  # The failed judgment and dependency path are retained, not treated as success.
            self.roots.append({"label": label, "id": self.cache[(name, arguments)].id})
        return all(self.obligations[root["id"]].status == "satisfied" for root in self.roots)

    def describe(self, value):
        if isinstance(value, Node):
            return self.program.label(value)
        if isinstance(value, tuple):
            return [self.describe(item) for item in value]
        return value

    def report(self) -> list[dict[str, object]]:
        return [{"id": item.id, "rule": item.rule, "arguments": self.describe(item.arguments),
                 "status": item.status, "result": self.describe(item.result),
                 "message": item.message, "premises": item.premises}
                for item in self.obligations]


def catalog() -> list[dict[str, object]]:
    entries = []
    for item in RULES.values():
        source, line = inspect.getsourcelines(item.implementation)
        entries.append({
            "name": item.name, "layer": item.layer, "meaning": item.meaning,
            "inputs": item.inputs, "assumptions": item.assumptions,
            "conclusion": item.conclusion, "primitive": item.primitive,
            "source": "".join(source), "file": "bridges_layers/rules.py", "line": line,
        })
    return entries
