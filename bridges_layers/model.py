"""Source descriptions and syntax lowering; no typing or evaluation."""

import ast
from dataclasses import dataclass
import json
import re

from node import Graph, Node

NAME = r"[A-Za-z_][A-Za-z_0-9]*"


class LanguageError(ValueError):
    pass


@dataclass(frozen=True)
class Description:
    kind: str
    arguments: tuple[Node, ...]
    text: str
    line: int


@dataclass(frozen=True)
class Function:
    name: str
    parameters: tuple[Node, ...]
    result: str
    body: Node


class Program:
    def __init__(self) -> None:
        self.graph = Graph()
        self.descriptions: dict[Node, Description] = {}
        self.types = {"Int", "Bool"}
        self.functions: dict[Node, Function] = {}
        self.annotations: dict[Node, str] = {}
        self.names: dict[str, Node] = {}
        self.bindings: list[tuple[str, Node]] = []
        self.prints: list[Node] = []
        self.roots: list[tuple[str, str, tuple]] = []
        self.line = 0

    def add(self, kind: str, arguments: tuple[Node, ...] = (), text: str = "") -> Node:
        if len(self.descriptions) >= 6000:
            raise LanguageError("Description limit exceeded (6000 nodes)")
        targets = tuple(dict.fromkeys(arguments)) or (self.graph.root,)
        payload = json.dumps({"kind": kind, "text": text,
                              "argumentSlots": [targets.index(arg) for arg in arguments]}).encode()
        node = self.graph.create_node(output_count=len(targets), value=payload)
        for slot, target in enumerate(targets):
            self.graph.edit_link(node, slot, target)
        self.descriptions[node] = Description(kind, arguments, text, self.line)
        return node

    def label(self, node: Node) -> str:
        item = self.descriptions[node]
        return f"n{node.number} {item.text or item.kind} (line {item.line})"

    def expression(self, source: str, scope: dict[str, Node]) -> Node:
        try:
            tree = ast.parse(source, mode="eval")
        except SyntaxError as error:
            raise LanguageError(f"Invalid expression: {error.msg}") from error
        if sum(1 for _ in ast.walk(tree)) > 250:
            raise LanguageError("Expression limit exceeded (250 syntax nodes)")

        def lower(term: ast.AST) -> Node:
            if isinstance(term, ast.Constant):
                if type(term.value) is bool:
                    return self.add("bool", text=str(term.value).lower())
                if type(term.value) is int:
                    if term.value.bit_length() > 4096:
                        raise LanguageError("Integer limit exceeded (4096 bits)")
                    return self.add("int", text=str(term.value))
            if isinstance(term, ast.Name):
                return scope[term.id] if term.id in scope else self.add("unknown", text=term.id)
            if isinstance(term, ast.UnaryOp) and isinstance(term.op, ast.USub):
                return self.add("operation", (self.add("int", text="0"), lower(term.operand)), "-")
            if isinstance(term, ast.BinOp):
                operators = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.FloorDiv: "//"}
                operator = operators.get(type(term.op))
                if operator is not None:
                    return self.add("operation", (lower(term.left), lower(term.right)), operator)
            if isinstance(term, ast.Call) and isinstance(term.func, ast.Name) and not term.keywords:
                target = lower(term.func)
                return self.add("call", (target, *(lower(arg) for arg in term.args)), term.func.id)
            raise LanguageError(f"Unsupported expression syntax: {type(term).__name__}")

        return lower(tree.body)

    def fresh(self, name: str) -> None:
        if name in self.names or name in self.types or name in ("True", "False"):
            raise LanguageError(f"Duplicate or reserved declaration {name}")

    def statement(self, text: str) -> None:
        if match := re.fullmatch(rf"type\s+({NAME})", text):
            self.fresh(match[1])
            self.types.add(match[1])
            self.add("type", text=match[1])
        elif match := re.fullmatch(rf"fn\s+({NAME})\((.*?)\)\s*->\s*({NAME})\s*=\s*(.+)", text):
            name, arguments, result, body_text = match.groups()
            self.fresh(name)
            parameters, seen, scope = [], set(), dict(self.names)
            for item in arguments.split(",") if arguments.strip() else []:
                parameter = re.fullmatch(rf"\s*({NAME})\s*:\s*({NAME})\s*", item)
                if parameter is None:
                    raise LanguageError("Parameters must use name:Type syntax")
                spelling, kind = parameter.groups()
                if spelling in seen or spelling in ("True", "False"):
                    raise LanguageError(f"Duplicate or reserved parameter {spelling}")
                seen.add(spelling)
                node = self.add("parameter", text=spelling)
                # The annotation is a description, not an already-checked typing fact.
                self.annotations[node] = kind
                scope[spelling] = node
                parameters.append(node)
            body = self.expression(body_text, scope)
            node = self.add("function", (*parameters, body), name)
            self.functions[node] = Function(name, tuple(parameters), result, body)
            self.names[name] = node
            self.roots.append((f"Function {name}", "Req_FunctionValid", (node,)))
        elif match := re.fullmatch(rf"let\s+({NAME})(?:\s*:\s*({NAME}))?\s*=\s*(.+)", text):
            name, annotation, expression = match.groups()
            self.fresh(name)
            node = self.expression(expression, self.names)
            self.names[name] = node
            self.bindings.append((name, node))
            self.roots.append((f"Binding {name}", "Req_ExpressionFits" if annotation else "Req_TypeOf",
                               (node, annotation) if annotation else (node,)))
        elif text.startswith("print "):
            node = self.expression(text[6:], self.names)
            self.prints.append(node)
            self.roots.append((f"Print at line {self.line}", "Req_TypeOf", (node,)))
        else:
            raise LanguageError("Expected type, fn, let, or print")

    @classmethod
    def parse(cls, source: str) -> "Program":
        if not isinstance(source, str) or len(source) > 32000:
            raise LanguageError("Source must be text of at most 32000 characters")
        program = cls()
        for number, line in enumerate(source.splitlines(), 1):
            program.line = number
            line = line.partition("#")[0].strip().removesuffix(";").strip()
            if not line:
                continue
            try:
                program.statement(line)
            except (LanguageError, RecursionError) as error:
                raise LanguageError(f"Line {number}: {error}") from error
        program.graph.commit()
        return program
