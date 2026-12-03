"""Mechanical graph, frame and dispatch services; language rules live in req_programs.

No Nod parser, AST, source text, or runtime is imported by the execution path.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Any

from .language import BridgesError
from .req_programs import REGISTRY


class ExecutionError(BridgesError):
    def as_dict(self):
        return {"stage": self.stage, "message": self.message, "line": self.line, "column": self.column}


@dataclass(frozen=True)
class Type:
    name: str
    arguments: tuple[Type, ...] = ()

    def __str__(self):
        if self.name == "Function":
            return "(" + " -> ".join(map(str, self.arguments)) + ")"
        if self.name == "Sort":
            return f"Sort({self.arguments[0].name})"
        return self.name


INT, BOOL, FLOAT, STRING = (Type(name) for name in ("Int", "Bool", "Float", "String"))
VOID, NIL = Type("Void"), Type("nil")
SORT1 = Type("Sort", (Type("1"),))


@dataclass(frozen=True)
class Fact:
    predicate: str
    args: tuple[Any, ...]
    line: int


@dataclass
class Cell:
    value: Any
    initialized: bool = True


@dataclass(eq=False)
class Object:
    layout: str
    fields: dict[str, Any] = field(default_factory=dict)
    nil: bool = False


@dataclass(frozen=True)
class CallableValue:
    function: str
    receiver: Object | None = None
    copy: bool = False


class Frame:
    def __init__(self, parent=None):
        self.parent = parent
        self.cells: dict[str, Cell] = {}

    def cell(self, name):
        if name in self.cells:
            return self.cells[name]
        if self.parent is not None:
            return self.parent.cell(name)
        raise ExecutionError("runtime", f"Uninitialized binding {name}")


class Returned(Exception):
    def __init__(self, value):
        self.value = value


class Database:
    def __init__(self, parsed):
        self.symbols = {node["label"] for node in parsed["graph"]["nodes"] if node["kind"] == "Symbol"}
        self.facts: list[Fact] = []
        self.by_predicate: dict[str, list[Fact]] = {}
        self.by_subject: dict[str, list[Fact]] = {}
        for row in parsed["rows"]:
            # Rows point to canonical graph nodes, not source-language identities.
            if row["text"].startswith("node "):
                continue
            if not hasattr(self, "_nodes"):
                self._nodes = {node["id"]: node for node in parsed["graph"]["nodes"]}
            node = self._nodes[row["node"]]
            fact = Fact(node["predicate"], tuple(node["arguments"]), row["line"])
            self.facts.append(fact)
            self.by_predicate.setdefault(fact.predicate, []).append(fact)
            if fact.args:
                self.by_subject.setdefault(fact.args[0], []).append(fact)

    def all(self, predicate, subject=None):
        facts = self.by_predicate.get(predicate, ())
        return [fact for fact in facts if subject is None or fact.args[0] == subject]

    def one(self, predicate, subject, required=False):
        facts = self.all(predicate, subject)
        if len(facts) > 1:
            raise ExecutionError("validation", f"Inconsistent multiple {predicate} facts for {subject}", facts[1].line)
        if required and not facts:
            raise ExecutionError("validation", f"Missing {predicate} for {subject}")
        return facts[0] if facts else None

    def has(self, predicate, subject):
        return bool(self.all(predicate, subject))

    def ordered(self, predicate, subject):
        position = 2 if predicate in ("Req_ClassField", "Req_Parameter", "Req_SchemaParameter", "Req_ContractParameter") else 1
        facts = sorted(self.all(predicate, subject), key=lambda fact: fact.args[position])
        if [fact.args[position] for fact in facts] != list(range(len(facts))):
            raise ExecutionError("validation", f"Noncontiguous or duplicate {predicate} positions for {subject}")
        return facts


class Engine:
    """Dispatch and state services, not an alternative language checker."""

    def __init__(self, parsed):
        self.db = Database(parsed)
        self.definitions: dict[str, Fact] = {}
        self.contexts: dict[str, str] = {}
        self.names: dict[str, str] = {}
        self.types: dict[str, Type] = {}
        self.type_values: dict[str, Type] = {}
        self.literal_expectations: dict[str, Type] = {}
        self.resolved: dict[str, str] = {}
        self.signatures: dict[str, Type] = {}
        self.fields: dict[str, list[str]] = {}
        self.functions: dict[str, Fact] = {}
        self.parameters: dict[str, list[str]] = {}
        self.initialization: list[str] = []
        self.global_variables: list[str] = []
        self.package_order: list[str] = []
        self.reachable: set[str] = set()
        self.globals = Frame()
        self.nil_objects: dict[str, Object] = {}
        self.output: list[str] = []
        self.steps = 0
        self.active: set[tuple[str, str]] = set()
        self.trace: list[dict[str, Any]] = []
        self.stats: dict[str, dict[str, int]] = {}
        self.current_function: str | None = None
        self.depth = 0

    def fail(self, fact, message, stage="semantic"):
        raise ExecutionError(stage, message, fact.line if fact else 1)

    def invoke(self, fact, hook, *args):
        rule = REGISTRY[fact.predicate]
        if not rule.supported:
            self.fail(fact, f"{fact.predicate} is not implemented by the independent engine", "unsupported")
        handler = getattr(rule, hook)
        if handler is None:
            self.fail(fact, f"{fact.predicate} cannot be used as {hook}", "validation")
        stats = self.stats.setdefault(fact.predicate, {"facts": 0, "validate": 0, "infer": 0, "evaluate": 0,
                                                     "type_value": 0, "execute": 0})
        stats[hook] += 1
        return handler(self, fact, *args)

    def definition(self, node):
        node = self.resolve(node)
        fact = self.definitions.get(node)
        if fact is None:
            raise ExecutionError("validation", f"No semantic definition or binding for {node}")
        return fact

    def resolve(self, node):
        return self.resolved.get(node, node)

    def infer(self, node):
        node = self.resolve(node)
        if node in self.types:
            return self.types[node]
        key = ("infer", node)
        if len(self.active) > 128:
            raise ExecutionError("limit", "Static dependency depth exceeds 128")
        if key in self.active:
            raise ExecutionError("semantic", f"Cyclic type dependency at {node}")
        self.active.add(key)
        try:
            kind = self.invoke(self.definition(node), "infer")
            self.types[node] = kind
            return kind
        finally:
            self.active.remove(key)

    def type_value(self, node):
        node = self.resolve(node)
        if node in self.type_values:
            return self.type_values[node]
        key = ("type_value", node)
        if len(self.active) > 128:
            raise ExecutionError("limit", "Static dependency depth exceeds 128")
        if key in self.active:
            raise ExecutionError("semantic", f"Cyclic type alias at {node}")
        self.active.add(key)
        try:
            kind = self.invoke(self.definition(node), "type_value")
            self.type_values[node] = kind
            return kind
        finally:
            self.active.remove(key)

    def evaluate(self, node, frame):
        self.tick()
        node = self.resolve(node)
        try:
            return frame.cell(node).value
        except ExecutionError:
            return self.invoke(self.definition(node), "evaluate", frame)

    def execute(self, node, frame):
        self.tick()
        return self.invoke(self.definition(node), "execute", frame)

    def tick(self):
        self.steps += 1
        if self.steps > 20000:
            raise ExecutionError("limit", "Execution exceeds 20000 steps")

    def package(self, node):
        node = self.resolve(node)
        seen = set()
        while not self.db.has("Req_Package", node):
            if node in seen or node not in self.contexts:
                return None
            seen.add(node)
            node = self.contexts[node]
        return node

    def package_name(self, package):
        if package is None:
            return None
        fact = self.db.one("Req_Package", package)
        return fact.args[1] if fact else None

    def access(self, target, site):
        from .req_programs.graph import check_access
        return check_access(self, target, site)

    def require_type(self, actual, expected, fact):
        if actual != expected:
            self.fail(fact, f"Expected {expected}, got {actual}")

    def run_block(self, block, frame):
        local = Frame(frame)
        for fact in self.db.ordered("Req_Statement", block):
            self.execute(fact.args[2], local)

    def check_block(self, block):
        from .req_programs.statements import check_block
        return check_block(self, block)

    def block_returns(self, block):
        from .req_programs.statements import block_returns
        return block_returns(self, block)

    def type_name(self, layout):
        package = self.package_name(self.package(layout))
        name = self.names.get(layout, layout)
        return name if package == "main" else f"{package}.{name}" if package else name

    def display(self, value, seen=None):
        if type(value) is bool:
            return "true" if value else "false"
        if value is None:
            return "void"
        if isinstance(value, Object):
            label = self.type_name(value.layout)
            if value.nil:
                return label + "(nil)"
            seen = set() if seen is None else seen
            if id(value) in seen:
                return label + "{...}"
            seen.add(id(value))
            fields = ", ".join(
                self.names[field] + ": " + (json.dumps(child, ensure_ascii=False) if isinstance(child, str)
                                           else self.display(child, seen))
                for field, child in value.fields.items()
            )
            seen.remove(id(value))
            return label + "{" + fields + "}"
        if isinstance(value, CallableValue):
            return "<function>"
        if isinstance(value, Type):
            return self.type_name(value.name) if value.name in self.fields else str(value)
        if type(value) is int and value.bit_length() > 12000:
            return f"<integer: {value.bit_length()} bits>"
        return str(value)

    def serialize(self):
        objects, identities = [], {}
        def encode(value):
            if isinstance(value, Object):
                if id(value) not in identities:
                    number = len(identities) + 1
                    identities[id(value)] = number
                    label = self.type_name(value.layout)
                    item = {"id": number, "type": label, "semanticType": label, "layout": label,
                            "constFields": sorted(self.names[field] for field in self.fields[value.layout]
                                                  if self.db.has("Req_Const", field)),
                            "prop": False, "nil": value.nil, "fields": {}}
                    objects.append(item)
                    item["fields"] = {self.names[field]: encode(child) for field, child in value.fields.items()}
                return {"object": identities[id(value)], "type": self.type_name(value.layout), "nil": value.nil}
            if isinstance(value, Type):
                return {"typeValue": self.type_name(value.name)}
            if isinstance(value, CallableValue):
                return {"function": self.db.one("Req_FunctionName", value.function, True).args[1]}
            if type(value) is int and abs(value) > 2**53 - 1:
                return self.display(value)
            return value
        variables = {}
        for name in self.global_variables:
            if name in self.globals.cells:
                package = self.package_name(self.package(name))
                label = self.names[name] if package == "main" else f"{package}.{self.names[name]}"
                variables[label] = encode(self.globals.cells[name].value)
        return variables, objects
