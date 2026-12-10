"""Compile annotated Rel meanings directly to the shared Nod semantic kernel.

No Nod source emitter or parser participates in this execution boundary.
Internal descriptions adapt the shared kernel's input ABI, not the user graph.
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from node import Node
from nod.language import Composer, Description, LanguageError, Program
from nod.runtime import World
from nod import standard

from .reductions import BINARY, UNARY, Meaning, term
from .semantic_graph import RelGraph, parse_rel, signatures
from .codec import Reader


LIBRARY = Path(__file__).with_name("lib")


def signature_digest() -> str:
    definitions = [(name, signature.roles, signature.payload) for name, signature in sorted(signatures().items())]
    return hashlib.sha256(json.dumps(definitions, ensure_ascii=True).encode()).hexdigest()


class KernelBuilder:
    def __init__(self) -> None:
        self.composer = Composer()

    def node(self, kind: str, *children: Node) -> Node:
        return self.composer.compose(kind, tuple(children))

    def atom(self, kind: str, value: str) -> Node:
        node = self.composer.graph.create_node(value=value.encode("utf-8"))
        self.composer.graph.edit_link(node, 0, self.composer.graph.root)
        # These are semantic symbol/literal leaves, not tokenizer occurrences.
        self.composer.descriptions[node] = Description(kind, (), (), 1, 1)
        return node

    def name(self, value: str) -> Node:
        return self.node("name", self.atom("Symbol", value))

    def path(self, value: str) -> Node:
        return self.node("path", *(self.name(part) for part in value.split(".")))

    def expression(self, value: Meaning, *, result: bool = False) -> Node:
        kind = value.kind
        e = lambda role: self.expression(value.need(role))
        if kind in {"name", "reference"}:
            return self.node("named_type" if result else "variable", self.path(value.value))
        if kind == "family_reference":
            return self.node("family_reference", *(self.name(part) for part in value.value.split(".") if part))
        if kind in {"integer", "float", "bool", "string"}:
            text = json.dumps(value.value, ensure_ascii=True) if kind == "string" else value.value
            return self.node({"float": "decimal", "bool": "boolean"}.get(kind, kind), self.atom("Literal", text))
        if kind == "nil":
            return self.node("nil_literal", self.atom("Literal", "nil"))
        if kind == "sort":
            return self.node("sort_type" if result else "sort", self.atom("Level", value.value))
        if kind == "view":
            semantic = self.expression(value.need("semantic"), result=result)
            if "type_only" in value.flags:
                return self.node("erased_type", semantic)
            return self.node("layout_type", self.expression(value.need("layout"), result=result), semantic)
        if kind == "annotation":
            return self.node("annotation", e("value"), e("view"))
        if kind in {"arrow", "dependent_arrow"}:
            if kind == "dependent_arrow":
                parameter = value.need("binder")
                domain = self.node("annotation", self.node("variable", self.path(parameter.value)),
                                   self.expression(parameter.need("type")))
            else:
                domain = e("domain")
            return self.node("arrow_type", domain, self.atom("Operator", "->"), e("codomain"))
        if kind in BINARY.values():
            operator = next(symbol for symbol, meaning in BINARY.items() if meaning == kind)
            return self.node("binary", e("left"), self.atom("Operator", operator), e("right"))
        if kind in UNARY.values():
            operator = next(symbol for symbol, meaning in UNARY.items() if meaning == kind)
            return self.node("unary", self.atom("Operator", operator), e("operand"))
        if kind == "member":
            return self.node("member", e("receiver"), self.name(value.value))
        if kind == "call":
            return self.node("call", e("callee"), self.node(
                "arguments", *(self.expression(member) for member in value.need("arguments").members)))
        if kind == "record":
            return self.node("class_literal", e("type"), self.node("initializers", *(
                self.node("initializer", self.name(member.value), self.expression(member.need("value")))
                for member in value.need("initializers").members)))
        raise LanguageError("kernel", f"Unsupported semantic expression {kind}")

    def binding(self, value: Meaning) -> Node:
        kind = "declaration" if value.kind == "variable" else value.kind
        children = [self.expression(value.need("type"))]
        if value.value:
            children.append(self.name(value.value))
        if value.role("initializer"):
            children.append(self.expression(value.need("initializer")))
        if value.kind == "field" and "public" in value.flags:
            kind = "public_field"
        result = self.node(kind, *children)
        if "const" in value.flags:
            result = self.node({"field": "const_field", "parameter": "const_parameter",
                                "variable": "const_declaration"}[value.kind], result)
            if value.kind == "field" and "public" in value.flags:
                result = self.node("public_const_field", result)
        return result

    def declaration(self, value: Meaning, *, in_class: bool = False) -> Node:
        kind = value.kind
        e = lambda role: self.expression(value.need(role))
        if kind in {"field", "parameter", "variable"}:
            return self.binding(value)
        if kind == "alias":
            return self.node("public_type_alias" if in_class and "public" in value.flags else "type_alias",
                             self.name(value.value), e("definition"))
        if kind == "define":
            return self.node("define_decl", self.name(value.value), e("sort"))
        if kind in {"class", "abstract", "family", "owned_family", "family_case", "metadata", "payload"}:
            children = [] if kind in {"metadata", "payload"} else [self.name(value.value)]
            sort = value.role("sort")
            if kind == "family":
                if sort is None or sort.kind != "reference":
                    raise LanguageError("kernel", "A named family needs its Type/Prop sort")
                children.append(self.name(sort.value))
            elif sort is not None:
                children.append(self.node("class_sort_level", self.atom("Level", sort.value)) if sort.kind == "sort"
                                else self.node("class_sort_name", self.path(sort.value)))
            children.extend(self.declaration(member, in_class=True) for member in value.members)
            result = self.node({
                "class": "class_decl", "abstract": "abstract_class", "family": "named_family",
                "owned_family": "family_class", "family_case": "named_family_case",
                "metadata": "family_class_context", "payload": "family_instance_context",
            }[kind], *children)
            if kind == "family_case" and "public" in value.flags:
                result = self.node("public_named_family_case", result)
            return result
        if kind in {"function", "constructor", "contract", "required", "formation", "introduction", "case_function"}:
            body = self.block(value.need("body")) if value.role("body") else None
            if kind == "contract":
                if body is None:
                    raise LanguageError("kernel", "A contract implementation needs a body")
                result = self.node("contract_function", e("contract"), self.path(value.value), body)
            else:
                parameters = self.node("parameters", *(self.binding(member) for member in value.need("parameters").members))
                selector = self.path(value.value) if kind in {"function", "constructor"} else self.name(value.value)
                children = [selector, parameters]
                if value.role("returns"):
                    children.append(self.expression(value.need("returns"), result=True))
                if body is not None:
                    children.append(body)
                result = self.node({
                    "function": "procedure" if "procedure" in value.flags else "function",
                    "constructor": "constructor",
                    "required": "required_procedure" if "procedure" in value.flags else "required_method",
                    "formation": "family_formation", "introduction": "family_introduction",
                    "case_function": "named_family_function",
                }[kind], *children)
            if "static" in value.flags:
                result = self.node("static_function", result)
            if kind in {"formation", "introduction", "case_function"} and "public" in value.flags:
                result = self.node("public_family_function", result)
            if kind == "required" and "public" in value.flags:
                result = self.node("public_required_method", result)
            return result
        return self.statement(value)

    def block(self, value: Meaning) -> Node:
        return self.node("block", *(self.node("statement", self.declaration(member)) for member in value.members))

    def statement(self, value: Meaning) -> Node:
        kind = value.kind
        e = lambda role: self.expression(value.need(role))
        if kind == "assign":
            return self.node("assignment", e("target"), e("value"))
        if kind in {"print", "return", "require", "evaluate", "check"}:
            return self.node({"print": "print_stmt", "return": "return_stmt", "require": "require_stmt",
                              "evaluate": "expression_statement", "check": "check_command"}[kind], e("value"))
        if kind == "if":
            children = [e("condition"), self.block(value.need("then"))]
            if value.role("else"):
                children.append(self.block(value.need("else")))
            return self.node("if_stmt", *children)
        if kind == "while":
            return self.node("while_stmt", e("condition"), self.block(value.need("body")))
        if kind == "match":
            cases = []
            for member in value.members:
                layout = member.need("layout")
                if layout.kind != "reference":
                    raise LanguageError("kernel", "A match case requires a named layout")
                cases.append(self.node("case_clause", self.path(layout.value), self.name(member.value),
                                       self.block(member.need("body"))))
            return self.node("match_stmt", e("subject"), *cases)
        raise LanguageError("kernel", f"Unsupported semantic statement {kind}")

    def program(self, packages: tuple[Meaning, ...]) -> Program:
        from nod.family import expand_package
        blocks = []
        for package in packages:
            members = []
            for member in package.members:
                if member.kind == "import":
                    members.append(self.node("import_decl", self.path(member.value)))
                    continue
                result = self.declaration(member)
                if "public" in member.flags:
                    result = self.node("public_item", result)
                members.append(self.node("item", result))
            children = expand_package(self.composer, (self.path(package.value), *members))
            blocks.append(self.node("package_block", *children))
        root = self.node("Program", self.node("start", *blocks), self.node("TokenSequence"))
        return Program(self.composer.graph.commit(), root, self.composer.descriptions, ())


def project_units(project: Meaning) -> dict[str, tuple[Meaning, ...]]:
    if any(member.kind == "main" for member in project.members):
        if len(project.members) != 1:
            raise LanguageError("rel", "An ordered main program cannot mix with other root declarations")
        project = term("project", members=project.members[0].members)
    if any(member.kind == "unit" for member in project.members):
        if not all(member.kind == "unit" for member in project.members):
            raise LanguageError("rel", "Source units cannot mix with implicit-main declarations")
        units = {}
        for unit in project.members:
            if unit.value in units or any(member.kind != "package" for member in unit.members):
                raise LanguageError("rel", "Source units need unique filenames and package members")
            units[unit.value] = unit.members
        if "main.nod" not in units:
            raise LanguageError("rel", "A project needs main.nod")
        return units
    if any(member.kind == "package" for member in project.members):
        if not all(member.kind == "package" for member in project.members):
            raise LanguageError("rel", "Explicit and implicit package scopes cannot mix")
        return {"main.nod": project.members}
    return {"main.nod": (term("package", "main", members=project.members),)}


def programs_from_graph(graph: RelGraph) -> dict[str, Program]:
    project = Reader(graph).root()
    return {filename: KernelBuilder().program(packages) for filename, packages in project_units(project).items()}


def standard_program(package: str) -> Program | None:
    if package not in standard.SOURCES:
        return None
    filename = package.replace(".", "_") + ".rel"
    path = LIBRARY / filename
    if not path.is_file():
        raise LanguageError("kernel", "Compiled standard Rel library is missing; run python -m AI.nod_lan.kernel --build-stdlib")
    text = path.read_text()
    source = standard.source(package)
    digest = hashlib.sha256(source.encode()).hexdigest() if source is not None else ""
    header = "// source-sha256:" + digest + "\n// rel-signatures-sha256:" + signature_digest() + "\n"
    if not text.startswith(header):
        raise LanguageError("kernel", f"Compiled standard Rel module {package} is stale; rebuild it")
    return compiled_standard_program(package, text)


@lru_cache(maxsize=2)
def compiled_standard_program(package: str, text: str) -> Program:
    graph = parse_rel(text)
    graph.snapshot()
    units = project_units(Reader(graph).root())
    packages = units["main.nod"]
    if len(packages) != 1 or packages[0].value != package:
        raise LanguageError("kernel", f"Standard Rel must declare exact package {package}")
    graph.decorate()
    return KernelBuilder().program(packages)


def execute_rel(text: str, *, check_only: bool = False) -> dict[str, object]:
    try:
        return _execute_rel(text, check_only=check_only)
    except RecursionError as error:
        raise LanguageError("limit", "Rel execution descriptions are too deeply nested") from error


def _execute_rel(text: str, *, check_only: bool = False) -> dict[str, object]:
    graph = parse_rel(text)
    stats = graph.snapshot()
    diagram = graph.diagram()
    programs = programs_from_graph(graph)
    graph.decorate()
    world = World.from_programs(programs, standard_provider=standard_program)
    entry = programs["main.nod"]
    result = world.run(check_only=check_only or any(
        entry.description(item).kind == "check_command" for item in entry.items()
    ))
    return {
        **{key: result[key] for key in (
            "output", "variables", "objects", "variableViews", "semanticTypes", "classes", "functions",
            "initializationOrder", "executionOrder", "theory",
        ) if key in result},
        "execution": result.get("execution", "Direct Rel execution through shared Nod semantic kernel"),
        "engine": "Shared Nod semantic kernel; no Nod source generation or parsing",
        "inputGraph": stats,
        "diagram": diagram,
    }


def build_stdlib() -> None:
    from .converter import to_rel
    LIBRARY.mkdir(exist_ok=True)
    for package in standard.SOURCES:
        source = standard.source(package)
        if source is None:
            raise LanguageError("kernel", f"Missing standard source {package}")
        digest = hashlib.sha256(source.encode()).hexdigest()
        path = LIBRARY / (package.replace(".", "_") + ".rel")
        path.write_text("// source-sha256:" + digest + "\n// rel-signatures-sha256:" + signature_digest() + "\n" + to_rel(source))
        print(f"Compiled {package} -> {path.name}")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-stdlib", action="store_true", required=True)
    parser.parse_args()
    build_stdlib()
