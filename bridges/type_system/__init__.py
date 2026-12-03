"""Nominal type formation and explicit typing facts; no computation rules."""

from bridges.graph import LanguageError, Store
from node import Node


class Types:
    def __init__(self, store: Store) -> None:
        self.store = store
        self.names: dict[str, Node] = {}
        self.facts: dict[Node, str] = {}

    def declare(self, name: str) -> Node:
        if not name.isidentifier() or name in self.names:
            raise LanguageError(f"Invalid or duplicate type name {name}")
        node = self.store.add("type", "nominal", text=name)
        self.names[name] = node
        return node

    def require_type(self, name: str) -> Node:
        if name not in self.names:
            raise LanguageError(f"Unknown type {name}")
        return self.names[name]

    def assert_type(self, term: Node, name: str) -> None:
        type_node = self.require_type(name)
        if term in self.facts:
            self.require(term, name)
            return
        self.store.add("type", "has-type", (term, type_node))
        self.facts[term] = name

    def require(self, term: Node, expected: str) -> None:
        self.require_type(expected)
        actual = self.facts.get(term)
        if actual != expected:
            raise LanguageError(f"Type mismatch: expected {expected}, got {actual or 'unclassified'}")
