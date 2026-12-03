"""Invocation-local Req extraction of Nod's existing semantics, without global patches."""

from dataclasses import dataclass
from functools import wraps
import inspect

from node import Node
from nod.language import LanguageError, MAX_NODES
from nod.runtime import Declaration, Module, World
from nod.type_terms import DataType, Static

from .x_language import Unit, decode as decode_grammar, fail
from .semantic_backend import decode

NAMES = {
    "run": "Req_CheckProgram", "check": "Req_CheckModules",
    "check_call": "Req_Apply", "expression": "Req_Expression",
    "fits": "Req_TypeCompatible", "same_type": "Req_SameType",
    "type_of": "Req_TypeFormation", "check_function": "Req_Function",
    "resolve_class": "Req_Class", "statement": "Req_Statement",
    "resolve_signature": "Req_FunctionSignature", "resolve_contract": "Req_FunctionContract",
    "normalize_type": "Req_NormalizeType", "normalize_static": "Req_NormalizeStatic",
    "elaborate_type": "Req_ElaborateType",
}
RUNTIME = {"evaluate", "execute", "execute_block", "invoke", "assign", "tick"}


def rule_name(method: str) -> str:
    return NAMES.get(method, "Req_" + "".join(part.capitalize() for part in method.split("_")))


def layer(method: str) -> str:
    if method in RUNTIME or method.startswith("runtime_"):
        return "Runtime (separate from static checking)"
    if method in ("run", "check", "initialize_definitions", "order_initializers"):
        return "Program and package contracts"
    if any(word in method for word in ("proof", "proposition", "generator", "constructor")):
        return "Evidence, dependent construction and ownership"
    if any(word in method for word in ("function", "signature", "contract", "call")):
        return "Functions and application"
    if any(word in method for word in ("type", "static", "universe", "semantic")):
        return "Type formation, compatibility and computation"
    return "Scope, structure and shared operations"


def methods():
    return {name: function for name, function in vars(World).items()
            if inspect.isfunction(function) and not name.startswith("__")
            and name not in ("add_source",)}


def catalog() -> list[dict[str, object]]:
    entries = []
    for name, function in methods().items():
        source, line = inspect.getsourcelines(function)
        entries.append({
            "name": rule_name(name), "method": name, "layer": layer(name),
            "file": "nod/runtime.py", "line": line, "source": "".join(source),
            "signature": str(inspect.signature(function)), "physicalLines": len(source),
            "large": len(source) > 35,
            "extraction": "Existing Nod implementation; the body below is invoked, not a narrated substitute.",
            "boundary": "Nested World-method calls are recorded. Local branches and external helper functions remain inside this implementation.",
        })
    return entries


@dataclass
class Trace:
    limit: int = 5000
    focus: str | None = None

    def __post_init__(self):
        self.events = []
        self.stack = []
        self.source_map = {}
        self.omitted = 0
        self.filtered = 0
        self.phase = "setup / reporting"

    def summary(self, value):
        if isinstance(value, Node):
            return f"node#{value.number}"
        if isinstance(value, (DataType, Static)):
            return str(value)[:350]
        if isinstance(value, Declaration):
            return f"{type(value).__name__} {value.module.package}.{value.name}"
        if isinstance(value, Module):
            return f"package {value.package}"
        if isinstance(value, dict):
            return {"keys": [str(key)[:70] for key in list(value)[:8]], "count": len(value)}
        if isinstance(value, (list, tuple, set)):
            return [self.summary(item) for item in list(value)[:5]] + (
                [f"... {len(value)} items total"] if len(value) > 5 else [])
        if value is None or type(value) in (bool, int, float):
            return value
        if isinstance(value, str):
            return value[:350]
        return type(value).__name__

    def invoke(self, method, function, world, args, kwargs):
        node = next((arg for arg in args if isinstance(arg, Node)), None)
        if node is None:
            node = next((arg.node for arg in args if isinstance(arg, Declaration)), None)
        origin = self.source_map.get(node.number) if node else None
        related = []
        module = next((arg for arg in args if isinstance(arg, Module)), None)
        if node is not None and module is not None and method == "expression":
            wrappers, base = module.program.expression_layers(node)
            related = [item.number for item in (*wrappers, base) if item is not node]
        subjects = [item["symbol"] for number in related if (item := self.source_map.get(number))]
        if origin:
            subjects.append(origin["symbol"])
        if self.focus and not self.stack and self.focus not in subjects:
            self.filtered += 1
            return function(world, *args, **kwargs)
        if len(self.events) >= self.limit:
            self.omitted += 1
            if self.stack:
                self.stack[-1]["omittedDescendantCalls"] += 1
            return function(world, *args, **kwargs)
        parent = self.stack[-1] if self.stack else None
        event = {"id": len(self.events), "rule": rule_name(method), "method": method,
                 "worldNode": node.number if node else None, "phase": self.phase,
                 "relatedWorldNodes": related,
                 "inputs": self.summary(args), "status": "running", "children": [],
                 "parent": parent["id"] if parent else None, "omittedDescendantCalls": 0}
        self.events.append(event)
        if parent:
            parent["children"].append(event["id"])
        self.stack.append(event)
        try:
            result = function(world, *args, **kwargs)
        except LanguageError as error:
            event.update(status="raised", error=error.as_dict())
            raise
        except Exception as error:
            event.update(status="raised", error={"stage": "control-or-internal", "message": type(error).__name__})
            raise
        else:
            event.update(status="returned", result=self.summary(result))
            return result
        finally:
            self.stack.pop()

    def export(self):
        for event in self.events:
            origin = self.source_map.get(event["worldNode"])
            event["origin"] = origin
            event["relatedOrigins"] = [self.source_map[number] for number in event["relatedWorldNodes"]
                                       if number in self.source_map]
        return self.events


class LanguageXWorld(World):
    def __init__(self, units: list[Unit], trace: Trace):
        self.x_units, self.req_trace, self.x_loaded = units, trace, False
        super().__init__(units[0].program, {})

    def add_source(self, program, filename, *, trusted=False):
        if self.x_loaded:
            raise fail("Implicit source loading is forbidden; all units must be in Language X")
        self.x_loaded = True
        self.composer.max_nodes = MAX_NODES * (sum(unit.role == "user" for unit in self.x_units) + 1)
        entry = None
        for unit in self.x_units:
            before = len(self.composer.graph.node_order)
            module = super().add_source(unit.program, unit.name, trusted=unit.role.startswith("library:"))
            copied = self.composer.graph.node_order[before:]
            originals = unit.program.graph.node_order[1:]
            if len(copied) != len(originals):
                raise RuntimeError("Nod source-copy mapping changed; extraction needs updating")
            for original, target in zip(originals, copied):
                self.req_trace.source_map[target.number] = {
                    "symbol": unit.symbols[original], "record": unit.rows[original], "file": unit.name,
                    "line": unit.relation_info.get(unit.rows[original], {}).get(
                        "line", unit.program.description(original).line),
                    "lineKind": "Language X" if unit.relation_info else "original source",
                }
            if unit.name == "main.nod":
                entry = module
        # World's normal standard-provider path must not silently add an unseen source.
        for module in self.modules.values():
            for imported in module.imports:
                if imported not in self.modules:
                    raise fail(f"Missing explicit compilation unit for import {imported}")
        return entry


def traced(method, function):
    @wraps(function)
    def invoke(self, *args, **kwargs):
        previous = self.req_trace.phase
        if method == "check":
            self.req_trace.phase = "static checking"
        elif method in RUNTIME and previous not in ("static checking", "static computation"):
            self.req_trace.phase = "runtime"
        try:
            return self.req_trace.invoke(method, function, self, args, kwargs)
        finally:
            self.req_trace.phase = previous
    return invoke


for _method, _function in methods().items():
    setattr(LanguageXWorld, _method, traced(_method, _function))


def check(text: str, *, check_only: bool = True, focus: str | None = None) -> dict[str, object]:
    return _check(text, check_only=check_only, focus=focus, decoder=decode)


def check_grammar(text: str, *, check_only: bool = True, focus: str | None = None) -> dict[str, object]:
    """Preserved debug format, never the default semantic Language X input."""
    return _check(text, check_only=check_only, focus=focus, decoder=decode_grammar)


def _check(text: str, *, check_only: bool, focus: str | None, decoder) -> dict[str, object]:
    if type(check_only) is not bool:
        raise fail("check_only must be Boolean")
    units, records, goal = decoder(text)
    if focus is not None and (not isinstance(focus, str)
                              or not any(focus in unit.symbols.values() for unit in units)):
        raise fail("The selected trace subject is not a described node")
    trace = Trace(focus=focus)
    try:
        world = LanguageXWorld(units, trace)
        result = world.run(check_only=check_only)
    except LanguageError as error:
        accepted, result, failure = False, {}, error.as_dict()
    else:
        accepted, failure = True, None
    events = trace.export()
    relation_info = units[0].relation_info
    if failure and relation_info:
        located = next((event for event in reversed(events) if event.get("origin")
                        and (event["status"] == "raised" or event["method"] == "fail")), None)
        if located:
            failure = {**failure, "semanticNode": located["origin"]["symbol"],
                       "xLine": located["origin"]["line"]}
    return {
        "accepted": accepted, "checkOnly": check_only, "error": failure,
        "staticAccepted": any(event["method"] == "check" and event["status"] == "returned"
                              for event in events) if focus is None else None,
        "events": events, "roots": [event["id"] for event in events if event["parent"] is None],
        "omittedCalls": trace.omitted, "traceComplete": not trace.omitted,
        "focus": focus, "filteredCalls": trace.filtered,
        "summary": {key: result[key] for key in
                    ("output", "variables", "objects", "steps", "functions", "classes", "proofReports",
                     "generatedPropositions", "initializationOrder", "variableViews", "execution")
                    if key in result},
        "records": [
            {"id": row.id, "predicate": row.name, "line": row.line,
             "subject": row.arguments[0].name if row.arguments and hasattr(row.arguments[0], "name") else None,
             **relation_info.get(row.id, {})}
            for row in records
        ],
        "goal": goal, "structuralValidation": "Semantic graph schemas, ownership and backend lowering checked"
        if decoder is decode else "Preserved grammar-level debug format",
        "semantics": "Reused Nod semantics through invocation-local Req dispatch; not an independent checker",
        "decompositionComplete": False,
    }
