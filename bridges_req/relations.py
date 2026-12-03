"""A flat, round-trippable description language backed by actual Node graphs."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from node import Graph, Node

from .language import BridgesError


@dataclass(frozen=True)
class Schema:
    arguments: tuple[str, ...]
    meaning: str
    implies: tuple[str, ...] = ()


SCHEMAS = {
    "Req_Entry": Schema(("node",), "Select the sole entry package."),
    "Req_Name": Schema(("node", "text"), "Give a declaration its lexical binding name."),
    "Req_DeclarationFile": Schema(("node", "text"), "Record optional declaration provenance; not semantic input."),
    "Req_Protected": Schema(("node",), "Mark an adapter-expanded protected standard package."),
    "Req_TopLevel": Schema(("node", "index", "node"), "Order declarations and executable items within a package."),
    "Req_Block": Schema(("node",), "Declare an ordered lexical statement block, including empty bodies."),
    "Req_MemberOrder": Schema(("node", "index", "node"), "Order all class members, including storage-free aliases."),
    "Req_FunctionName": Schema(("node", "text"), "Name a function selector; empty names denote unnamed constructors."),
    "Req_PackageFragment": Schema(("node", "index", "text"), "Declare an ordered package block from the entry, additional or standard compilation unit."),
    "Req_Builtin": Schema(("node", "text", "text"), "Name a language primitive or universe."),
    "Req_Package": Schema(("node", "text"), "Declare a package and its context.", ("IsContext(package)",)),
    "Req_Import": Schema(("node", "node"), "Import an exact package into a package context."),
    "Req_IsClass": Schema(("node", "node"), "Declare a class with its sort or evidence target.", ("IsType(class)", "IsContext(class)")),
    "Req_Abstract": Schema(("node",), "Mark a class as an abstract method contract."),
    "Req_InContext": Schema(("node", "node"), "Declare an element in its owning lexical context."),
    "Req_Public": Schema(("node",), "Export this declaration; omission means private."),
    "Req_ClassField": Schema(("node", "node", "index"), "Declare an ordered stored field.", ("IsField(field)",)),
    "Req_Const": Schema(("node",), "Require an initialized binding or field to remain fixed."),
    "Req_HasType": Schema(("node", "node"), "Require the first element to have the specified type/view."),
    "Req_TypeAlias": Schema(("node", "node"), "Define a transparent, storage-free type alias.", ("IsTypeAlias(alias)",)),
    "Req_FunctionType": Schema(("node", "node", "node"), "Compose a function type from domain and codomain.", ("IsType(result)",)),
    "Req_DependentFunctionType": Schema(("node", "node", "node", "node"), "Compose a function type with a named domain binder and dependent codomain.", ("IsType(result)", "HasType(binder,domain)",)),
    "Req_LayoutType": Schema(("node", "node", "node"), "Compose a known layout and semantic type into a view.", ("IsType(result)",)),
    "Req_TypeOnly": Schema(("node", "node"), "Compose a type-only view with layout knowledge erased.", ("IsType(result)",)),
    "Req_Define": Schema(("node", "node"), "Introduce a fresh semantic type at the declared universe.", ("IsType(result)",)),
    "Req_Constructor": Schema(("node", "node"), "Declare a constructor owned by a class.", ("IsFunction(constructor)", "IsContext(constructor)")),
    "Req_Method": Schema(("node", "node"), "Declare an instance method owned by a class.", ("IsFunction(method)", "IsContext(method)")),
    "Req_StaticFunction": Schema(("node", "node"), "Declare a static function owned by a class.", ("IsFunction(function)", "IsContext(function)")),
    "Req_RequiredMethod": Schema(("node", "node"), "Declare a required abstract instance method.", ("IsFunction(method)", "IsContext(method)")),
    "Req_Parameter": Schema(("node", "node", "index", "node"), "Declare an ordered function input with a checked explicit type.", ("IsParameter(parameter,context)", "HasType(parameter,type)")),
    "Req_Receiver": Schema(("node", "node", "node"), "Bind this to the constructor or method's class layout."),
    "Req_ContractParameter": Schema(("node", "node", "index"), "Bind an input from the corresponding named binder of the implemented contract."),
    "Req_ExternalReference": Schema(("node", "node", "text"), "Resolve a reference through explicit exact package definitions and imports; no implicit library execution."),
    "Req_SchemaParameter": Schema(("node", "node", "index", "node"), "Derive a constructor input type from the referenced schema field or alias.", ("IsParameter(parameter,context)",)),
    "Req_Result": Schema(("node", "node"), "Declare the result view of an ordinary function or constructor."),
    "Req_NoResult": Schema(("node",), "Declare a procedure without a result value."),
    "Req_Implements": Schema(("node", "node"), "Implement the whole named function-type contract; its binders supply the inputs."),
    "Req_Body": Schema(("node", "node"), "Associate an implementation with an ordered body."),
    "Req_Statement": Schema(("node", "index", "node"), "Place a statement in a block at an explicit position."),
    "Req_Literal": Schema(("node", "text", "text"), "Describe a literal and its exact source spelling."),
    "Req_Operation": Schema(("node", "text", "nodes"), "Compose an operation from its ordered operands."),
    "Req_Apply": Schema(("node", "node", "nodes"), "Describe a call and its ordered arguments."),
    "Req_Member": Schema(("node", "node", "text"), "Describe a field, alias, or member path; it does not grant access."),
    "Req_Initialize": Schema(("node", "node"), "Supply an initializer expression for a binding."),
    "Req_Assign": Schema(("node", "node", "node"), "Describe an assignment statement, target, and expression."),
    "Req_Return": Schema(("node", "node"), "Describe the returned expression."),
    "Req_Print": Schema(("node", "node"), "Describe output without executing it."),
    "Req_Require": Schema(("node", "node"), "Describe a runtime Boolean requirement, not proof evidence."),
    "Req_Check": Schema(("node", "node"), "Describe a formal check request."),
    "Req_Evaluate": Schema(("node", "node"), "Describe an expression statement."),
    "Req_Annotation": Schema(("node", "node", "node"), "Describe an expression with an explicit type annotation."),
    "Req_If": Schema(("node", "node", "node", "nodes"), "Describe a conditional, then body, and optional else body."),
    "Req_While": Schema(("node", "node", "node"), "Describe a loop condition and body."),
    "Req_ClassValue": Schema(("node", "node"), "Describe a field literal with a declared class layout."),
    "Req_InitializerField": Schema(("node", "index", "text", "node"), "Supply one ordered field initializer."),
    "Req_Match": Schema(("node", "node", "nodes"), "Describe case analysis on a data value."),
    "Req_Case": Schema(("node", "node", "node", "node"), "Describe a layout case, refined binding, and body."),
}


def _arguments(text: str) -> list[str]:
    tokens = []
    remaining = text.strip()
    while remaining:
        match = re.match(r'"(?:[^"\\]|\\.)*"|[A-Za-z_][A-Za-z0-9_.]*|[0-9]+', remaining)
        if match is None:
            raise BridgesError("relations", "Invalid relation arguments")
        tokens.append(match[0])
        remaining = remaining[match.end():].lstrip()
        if remaining:
            if not remaining.startswith(",") or not remaining[1:].strip():
                raise BridgesError("relations", "Arguments must be separated by commas")
            remaining = remaining[1:].lstrip()
    return tokens


class RelationGraph:
    """Names are symbols; requirement records are later nodes depending on them."""

    def __init__(self) -> None:
        self.graph = Graph()
        self.names: dict[str, Node] = {}
        self.rows: list[dict[str, object]] = []
        self.metadata: dict[Node, dict[str, object]] = {
            self.graph.root: {"kind": "Root", "label": "root", "arguments": [], "argumentSlots": [], "source": None},
        }
        self._facts: set[tuple[object, ...]] = set()

    def symbol(self, name: str, source: dict[str, object] | None = None) -> str:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", name):
            raise BridgesError("relations", f"Invalid node name '{name}'")
        if name in self.names:
            return name
        node = self.graph.create_node(value=name.encode("utf-8"))
        self.graph.edit_link(node, 0, self.graph.root)
        self.names[name] = node
        self.metadata[node] = {"kind": "Symbol", "label": name, "arguments": [], "argumentSlots": [], "source": source}
        self.rows.append({"text": f"node {name};", "node": node.number, "source": source})
        return name

    def require(self, name: str, *arguments: str | int, source: dict[str, object] | None = None) -> None:
        schema = SCHEMAS.get(name)
        if schema is None:
            raise BridgesError("relations", f"Unknown requirement '{name}'")
        variadic = schema.arguments[-1:] == ("nodes",)
        minimum = len(schema.arguments) - int(variadic)
        if len(arguments) < minimum or not variadic and len(arguments) != minimum:
            raise BridgesError("relations", f"Incorrect argument count for {name}")
        references, rendered = [], []
        for index, value in enumerate(arguments):
            role = schema.arguments[min(index, len(schema.arguments) - 1)]
            if role in ("node", "nodes"):
                if not isinstance(value, str) or value not in self.names:
                    raise BridgesError("relations", f"Undeclared node {value!r} in {name}")
                references.append(self.names[value])
                rendered.append(value)
            elif role == "index":
                if type(value) is not int or value < 0:
                    raise BridgesError("relations", f"{name} requires a nonnegative position")
                rendered.append(str(value))
            else:
                if not isinstance(value, str):
                    raise BridgesError("relations", f"{name} requires a quoted text argument")
                rendered.append(json.dumps(value, ensure_ascii=True))
        key = (name, *arguments)
        if key in self._facts:
            return
        self._facts.add(key)
        targets = tuple(dict.fromkeys((self.graph.root, *references)))
        node = self.graph.create_node(len(targets), value=name.encode("ascii"))
        for slot, target in enumerate(targets):
            self.graph.edit_link(node, slot, target)
        self.metadata[node] = {
            "kind": "Requirement", "label": name, "predicate": name,
            "arguments": list(arguments), "argumentNodes": [ref.number for ref in references],
            "argumentSlots": [targets.index(ref) for ref in references], "source": source,
        }
        self.rows.append({"text": f"{name}({', '.join(rendered)});", "node": node.number, "source": source})

    def export(self) -> dict[str, object]:
        targets = tuple(self.names.values()) + tuple(
            node for node, metadata in self.metadata.items() if metadata["kind"] == "Requirement"
        )
        final = self.graph.create_node(1 + len(targets), value=b"Description")
        for slot, target in enumerate((self.graph.root, *targets)):
            self.graph.edit_link(final, slot, target)
        self.metadata[final] = {
            "kind": "Description", "label": "complete description",
            "arguments": [], "argumentSlots": [], "source": None,
        }
        snapshot = self.graph.commit()
        return {
            "text": "\n".join(row["text"] for row in self.rows) + "\n",
            "rows": [dict(row, line=index + 1) for index, row in enumerate(self.rows)],
            "graph": {
                "final": final.number,
                "nodes": [
                    {**self.metadata[node], "id": node.number, "position": position,
                     "text": node.value.decode("utf-8") if node.value is not None else None,
                     "value": list(node.value) if node.value is not None else None,
                     "outputs": [snapshot.get_output(node, slot).number
                                 for slot in range(snapshot.get_output_count(node))]}
                    for position, node in enumerate(snapshot.node_order)
                ],
            },
            "schemas": {
                name: {"arguments": list(schema.arguments), "meaning": schema.meaning, "implies": list(schema.implies)}
                for name, schema in SCHEMAS.items() if any(key[0] == name for key in self._facts)
            },
        }


def parse_relations(text: str) -> dict[str, object]:
    """Read the generated flat syntax; does not execute or discharge requirements."""
    graph = RelationGraph()
    for line, raw in enumerate(text.splitlines(), 1):
        source = raw.strip()
        if not source or source.startswith("//"):
            continue
        declaration = re.fullmatch(r"node ([A-Za-z_][A-Za-z0-9_.]*);", source)
        if declaration:
            name = declaration[1]
            if name in graph.names:
                raise BridgesError("relations", f"Duplicate node '{name}'", line)
            graph.symbol(name)
            continue
        requirement = re.fullmatch(r"(Req_[A-Za-z_]+)\((.*)\);", source)
        if requirement is None or requirement[1] not in SCHEMAS:
            raise BridgesError("relations", "Expected a node or a known Req_ relation", line)
        schema = SCHEMAS[requirement[1]]
        arguments = []
        for index, token in enumerate(_arguments(requirement[2])):
            role = schema.arguments[min(index, len(schema.arguments) - 1)]
            if role == "text":
                try:
                    arguments.append(json.loads(token))
                except json.JSONDecodeError as error:
                    raise BridgesError("relations", "Text arguments must be JSON strings", line) from error
            elif role == "index":
                if not token.isascii() or not token.isdecimal():
                    raise BridgesError("relations", "Positions must be nonnegative integers", line)
                arguments.append(int(token))
            else:
                arguments.append(token)
        graph.require(requirement[1], *arguments)
    return graph.export()
