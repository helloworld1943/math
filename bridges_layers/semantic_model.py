"""Semantic Language X vocabulary and graph validation; no parser-reduction nodes."""

import json
import re

from node import Graph
from .x_syntax import Record, Ref, fail, scan


from .composition import COMPOSITION

SCHEMAS = COMPOSITION.schemas


def identifier(text: str, *, path: bool = False) -> str:
    pattern = r"[A-Za-z_][A-Za-z_0-9]*(?:\.[A-Za-z_][A-Za-z_0-9]*)*" if path else r"[A-Za-z_][A-Za-z_0-9]*"
    if not re.fullmatch(pattern, text):
        raise fail(f"Invalid semantic {'path' if path else 'name'} {text!r}")
    return text


class Model:
    def __init__(self, text: str, *, graph_checks: bool = True):
        declared, self.records = scan(text)
        self.definitions: dict[str, Record] = {}
        self.properties: dict[tuple[str, str], list[Record]] = {}
        self.owners: dict[str, str] = {}
        self.by_subject: dict[str, list[Record]] = {}
        self.consumed: set[int] = set()
        self.structure_validated = False
        self.structure_report = {}
        self.ordered_records = {}
        for row in self.records:
            validate_record(row)
            spec = SCHEMAS[row.name]
            subject = row.arguments[0].name
            self.by_subject.setdefault(subject, []).append(row)
            if spec.role:
                if subject in self.definitions:
                    raise fail(f"Conflicting classifications of {subject}", row.line)
                self.definitions[subject] = row
            elif row.name == "Req_InContext":
                owner, child = (arg.name for arg in row.arguments)
                if child in self.owners:
                    raise fail(f"Repeated lexical ownership of {child}", row.line)
                self.owners[child] = owner
            else:
                key = (subject, row.name)
                if key in self.properties and not spec.repeat:
                    raise fail(f"Repeated {row.name} for {subject}", row.line)
                self.properties.setdefault(key, []).append(row)
        if set(self.definitions) != declared:
            raise fail("Every node needs exactly one semantic classification or expression definition")
        goals = [row for row in self.records if row.name == "Req_CheckProgram"]
        if len(goals) != 1:
            raise fail("Exactly one Req_CheckProgram(program) is required")
        self.goal = goals[0].arguments[0].name
        if graph_checks:
            COMPOSITION.validate_graph(self)
        graph = Graph()
        self.nodes = {}
        for symbol in self.definitions:
            node = graph.create_node(value=json.dumps({"symbol": symbol}).encode())
            graph.edit_link(node, 0, graph.root)
            self.nodes[symbol] = node
        self.fact_nodes = {}
        for row in self.records:
            references = [self.nodes[arg.name] for arg in row.arguments if isinstance(arg, Ref)]
            targets = tuple(dict.fromkeys(references))
            payload = {"predicate": row.name, "arguments": [
                {"slot": targets.index(self.nodes[arg.name])} if isinstance(arg, Ref) else {"value": arg}
                for arg in row.arguments
            ]}
            node = graph.create_node(len(targets), value=json.dumps(payload).encode())
            for slot, target in enumerate(targets):
                graph.edit_link(node, slot, target)
            self.fact_nodes[row.id] = node
        self.snapshot = graph.commit()

    def role(self, symbol: str) -> str:
        return SCHEMAS[self.definitions[symbol].name].role

    def definition(self, symbol: str) -> Record:
        row = self.definitions[symbol]
        self.consumed.add(row.id)
        return row

    def all(self, symbol: str, name: str) -> list[Record]:
        rows = self.properties.get((symbol, name), [])
        self.consumed.update(row.id for row in rows)
        return rows

    def one(self, symbol: str, name: str, required: bool = False):
        rows = self.all(symbol, name)
        if required and not rows:
            raise fail(f"Missing {name} for {symbol}")
        return rows[0].arguments[1:] if rows else None

    def ordered(self, symbol: str, name: str) -> list[Record]:
        rows = sorted(self.all(symbol, name), key=lambda row: row.arguments[1])
        if [row.arguments[1] for row in rows] != list(range(len(rows))):
            raise fail(f"{name} positions must be unique and contiguous from zero")
        return rows

    def owner(self, symbol: str, expected: str) -> None:
        if self.owners.get(symbol) != expected:
            raise fail(f"{symbol} must explicitly belong to scope {expected}")
        self.consumed.update(row.id for row in self.records
                             if row.name == "Req_InContext" and row.arguments[1].name == symbol)


def validate_record(row: Record) -> None:
    """A record's schema is not a claim that its semantic obligations passed."""
    spec = SCHEMAS.get(row.name)
    if spec is None:
        raise fail(f"Unknown semantic requirement {row.name}; grammar/token records are not Language X", row.line)
    if len(row.arguments) < len(spec.arguments) or (not spec.rest and len(row.arguments) != len(spec.arguments)):
        raise fail(f"Wrong arity for {row.name}", row.line)
    kinds = spec.arguments + spec.rest * (len(row.arguments) - len(spec.arguments))
    for kind, value in zip(kinds, row.arguments):
        if not (isinstance(value, Ref) if kind == "n" else isinstance(value, str)
                if kind == "s" else type(value) is int and value >= 0):
            raise fail(f"Invalid argument kind in {row.name}", row.line)
