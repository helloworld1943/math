"""Binding and application of opaque terms; no number or type knowledge."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

from bridges.graph import LanguageError, Store
from node import Node

Value = TypeVar("Value")


@dataclass(frozen=True)
class Definition:
    node: Node
    parameters: tuple[Node, ...]
    body: Node


class Functions:
    def __init__(self, store: Store) -> None:
        self.store = store
        self.definitions: dict[Node, Definition] = {}

    def parameter(self, name: str) -> Node:
        return self.store.add("function", "parameter", text=name)

    def define(self, parameters: tuple[Node, ...], body: Node) -> Node:
        if len(set(parameters)) != len(parameters):
            raise LanguageError("Duplicate function parameter nodes")
        if any(self.store.descriptions.get(node) is None
               or self.store.descriptions[node].system != "function"
               or self.store.descriptions[node].kind != "parameter" for node in parameters):
            raise LanguageError("Function inputs must be parameter nodes")
        node = self.store.add("function", "definition", (*parameters, body))
        self.definitions[node] = Definition(node, parameters, body)
        return node

    def definition(self, node: Node) -> Definition:
        if node not in self.definitions:
            raise LanguageError("Unknown function")
        return self.definitions[node]

    def application(self, function: Node, arguments: tuple[Node, ...]) -> Node:
        if len(arguments) != len(self.definition(function).parameters):
            raise LanguageError("Function argument count mismatch")
        return self.store.add("function", "application", (function, *arguments))

    def apply(self, function: Node, arguments: tuple[Value, ...],
              evaluate_body: Callable[[Node, dict[Node, Value]], Value]) -> Value:
        definition = self.definition(function)
        if len(arguments) != len(definition.parameters):
            raise LanguageError("Function argument count mismatch")
        return evaluate_body(definition.body, dict(zip(definition.parameters, arguments)))
