"""Description storage only: no typing, arithmetic, or application rules."""

from dataclasses import dataclass
import json

from node import Graph, GraphSnapshot, Node


class LanguageError(ValueError):
    pass


@dataclass(frozen=True)
class Description:
    system: str
    kind: str
    arguments: tuple[Node, ...]
    text: str


class Store:
    def __init__(self) -> None:
        self.graph = Graph()
        self.descriptions: dict[Node, Description] = {}

    def add(self, system: str, kind: str, arguments: tuple[Node, ...] = (),
            text: str = "") -> Node:
        if any(node not in self.descriptions for node in arguments):
            raise LanguageError("A description can reference only earlier nodes in this store")
        if len(self.descriptions) >= 10000:
            raise LanguageError("Description limit exceeded (10000 nodes)")
        targets = tuple(dict.fromkeys(arguments)) or (self.graph.root,)
        slots = [targets.index(node) for node in arguments]
        payload = json.dumps({"system": system, "kind": kind, "text": text,
                              "argumentSlots": slots}).encode()
        node = self.graph.create_node(output_count=len(targets), value=payload)
        for slot, target in enumerate(targets):
            self.graph.edit_link(node, slot, target)
        self.descriptions[node] = Description(system, kind, arguments, text)
        return node

    def snapshot(self) -> GraphSnapshot:
        return self.graph.commit()
