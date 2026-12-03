"""Independent X judgment scheduling and explicit fact access, not Nod dispatch."""

from dataclasses import dataclass, fields, is_dataclass
import inspect
from collections.abc import Mapping

from .semantic_model import Model, SCHEMAS
from .x_syntax import XError
from .composition import COMPOSITION
from .frozen_graph import FrozenGraph, freeze


@dataclass(frozen=True)
class Context:
    scope: str
    bindings: tuple[tuple[str, str, str, object], ...] = ()
    result: object = ""
    receiver: object = None
    constructor: str = ""
    initialized: tuple[str, ...] = ()
    static: tuple[tuple[str, object], ...] = ()

    def enter(self, scope: str):
        return Context(scope, self.bindings, self.result, self.receiver, self.constructor, self.initialized, self.static)

    def bind(self, name: str, node: str, kind: str, type_name: object):
        return Context(self.scope, (*self.bindings, (name, node, kind, type_name)), self.result,
                       self.receiver, self.constructor, self.initialized, self.static)

    def assume(self, node, value):
        return Context(self.scope, self.bindings, self.result, self.receiver, self.constructor,
                       self.initialized, (*self.static, (node, value)))


@dataclass(frozen=True)
class Rule:
    name: str
    layer: str
    meaning: str
    primitive: str
    function: object
    supported: bool = True


RULES: dict[str, Rule] = {}


def rule(names, layer, meaning, primitive="None; composes the listed X judgments.", *, supported=True):
    def register(function):
        for name in names.split():
            if name in RULES:
                raise RuntimeError(f"Duplicate X rule {name}")
            RULES[name] = Rule(name, layer, meaning, primitive, function, supported)
        return function
    return register


class Checker:
    @property
    def m(self):
        return self._m

    @m.setter
    def m(self, model):
        if isinstance(getattr(self, "_m", None), FrozenGraph) and model is not self._m:
            raise ValueError("The frozen program graph cannot be replaced during evaluation")
        self._m = model

    def __init__(self, model: Model):
        self.m = model
        self.events = []
        self.stack = []
        self.cache = {}
        self.globals: dict[tuple[str, str], str] = {}
        self.functions: dict[tuple[str, str], str] = {}
        self.packages: dict[str, list[str]] = {}
        self.package_order = []
        self.reachable = set()
        self.ref_targets = {}
        self.call_targets = {}
        self.initialization_order = []
        self.types = {}
        self.signatures = {}
        self.aliases = {}
        self.type_targets = {}
        self.class_fields = {}
        self.class_aliases = {}
        self.function_owners = {}
        self.method_index = {}
        self.constructor_index = {}
        self.accesses = {}
        self.record_classes = {}
        self.operation_types = {}
        self.annotation_types = {}
        self.assignment_types = {}
        self.case_layouts = {}
        self.parameter_names = {}
        self.inferred_types = {}
        self.required_index = {}
        self.definition_levels = {}
        self.formal_reports = {}
        self.contracts = {}
        self.signature_contexts = {}
        self.function_types = {}
        self.value_calls = {}
        self.type_expressions = {}
        self.constructor_semantics = {}
        self.proof_audits = set()
        self.value_references = {}
        self.class_levels = {}
        self.proof_expressions = set()

    def require(self, name, *args):
        structural = {"Req_CheckProgram", "Req_GraphWellFormed", "Req_RecordShape", "Req_CompositionTemplate",
                      "Req_CompositionConstraint", "Req_CompositionTopology", "Req_CompositionSupport",
                      "Req_CompositionOwnership",
                      *COMPOSITION.groups}
        if name not in structural and not isinstance(self.m, FrozenGraph):
            if self.m.structure_validated:
                self.m = freeze(self.m)
            else:
                self.require("Req_GraphWellFormed", self.m.goal)
        key = (name, args)
        parent = self.stack[-1] if self.stack else None
        if key in self.cache:
            event = self.cache[key]
            if event["status"] == "checking":
                raise XError(f"Cyclic judgment {name}", stage="semantic")
            if parent:
                parent["children"].append(event["id"])
            if event["status"] == "raised":
                error = event["error"]
                raise XError(error["message"], error["line"], error["stage"])
            return event["_value"]
        if len(self.events) >= 20000 or len(self.stack) >= 140:
            raise XError("Checking limit exceeded (20000 judgments / 140 levels)", stage="limit")
        symbol = args[0] if args and isinstance(args[0], str) and args[0] in self.m.definitions else None
        row = self.m.definitions[symbol] if symbol else None
        if name in ("Req_RecordShape", "Req_CompositionTemplate", "Req_CompositionSupport"):
            row = self.m.records[args[0]]
            symbol = row.arguments[0].name
        elif name == "Req_CompositionConstraint":
            symbol = args[1]
            row = self.m.definitions[symbol]
        elif name in COMPOSITION.groups:
            row = self.m.properties[symbol, name][0]
        event = {"id": len(self.events), "rule": name, "method": name,
                 "inputs": summary(args), "status": "checking",
                 "phase": "independent X checking" if isinstance(self.m, FrozenGraph) else "grammar/build",
                 "children": [], "parent": parent["id"] if parent else None, "omittedDescendantCalls": 0,
                 "origin": {"symbol": symbol, "record": row.id, "line": row.line, "lineKind": "Language X"} if row else None,
                 "relatedOrigins": []}
        self.cache[key] = event
        self.events.append(event)
        if parent:
            parent["children"].append(event["id"])
        self.stack.append(event)
        try:
            value = RULES[name].function(self, *args)
        except XError as error:
            event.update(status="raised", error=error.as_dict())
            raise
        else:
            event.update(status="returned", result=summary(value), _value=value)
            return value
        finally:
            self.stack.pop()

    def ensure(self, condition, message, *, stage="semantic"):
        if not condition:
            line = self.stack[-1]["origin"]["line"] if self.stack and self.stack[-1]["origin"] else 1
            raise XError(message, line, stage)

    def unsupported(self, message):
        self.ensure(False, message, stage="unsupported")

    def args(self, node):
        return self.m.definitions[node].arguments[1:]

    def one(self, node, name, required=False):
        rows = self.m.properties.get((node, name), ())
        self.ensure(not required or bool(rows), f"Missing {name} for {node}")
        return rows[0].arguments[1:] if rows else None

    def has(self, node, name):
        return self.one(node, name) is not None

    def ordered(self, node, name="Req_Item"):
        rows = self.m.ordered_records.get((node, name), ())
        return tuple(row.arguments[2].name for row in rows)

    def owner(self, node):
        return self.m.owners[node]

    def package(self, node):
        while True:
            if self.m.role(node) == "package":
                return self.args(node)[0]
            if node not in self.m.owners:
                return None
            node = self.m.owners[node]

    def name(self, node):
        if node in self.parameter_names:
            return self.parameter_names[node]
        field = self.one(node, "Req_Name")
        return field[0] if field else node

    def imports(self, package):
        return {row.arguments[1] for fragment in self.packages[package]
                for row in self.m.properties.get((fragment, "Req_Import"), ())}

    def resolve(self, spelling, context, *, types=False):
        return self.require("Req_Resolve", spelling, context, types)


def summary(value):
    if isinstance(value, Context):
        return {"scope": value.scope, "result": summary(value.result), "bindingCount": len(value.bindings),
                "receiver": summary(value.receiver), "constructor": value.constructor,
                "initializedFields": summary(value.initialized),
                "staticAssumptions": summary(value.static[-6:]),
                "innermostBindings": summary(value.bindings[-6:])}
    if is_dataclass(value):
        return {field.name: summary(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, tuple):
        return [summary(item) for item in value]
    if isinstance(value, Mapping):
        return {str(key): summary(item) for key, item in value.items()}
    return value


def catalog():
    entries = []
    for spec in RULES.values():
        source, line = inspect.getsourcelines(spec.function)
        entries.append({
            "name": spec.name, "method": spec.name, "layer": spec.layer, "meaning": spec.meaning,
            "primitive": spec.primitive, "supported": spec.supported,
            "writtenInX": spec.name in SCHEMAS, "file": "bridges_layers/x_rules.py",
            "line": line, "source": "".join(source), "physicalLines": len(source),
            "signature": str(inspect.signature(spec.function)), "large": len(source) > 35,
            "boundary": "Actual independent X rule. No Nod checker, backend compiler or parser is called.",
            "composition": COMPOSITION.excerpt(spec.name),
        })
        entries[-1]["file"] = "bridges_layers/" + inspect.getsourcefile(spec.function).rsplit("/", 1)[-1]
    return entries
