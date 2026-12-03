"""A deliberately small surface language; AST is used only as an expression parser."""

import ast
from dataclasses import dataclass
import re

from node import GraphSnapshot, Node
from .bridge import Bridge
from .graph import LanguageError

NAME = r"[A-Za-z_][A-Za-z_0-9]*"


@dataclass(frozen=True)
class Result:
    output: tuple[int, ...]
    variables: dict[str, int]
    graph: GraphSnapshot
    bridge_trace: tuple[str, ...]


class Program:
    def __init__(self) -> None:
        self.bridge = Bridge()
        self.names: dict[str, Node] = {}
        self.functions: dict[str, Node] = {}
        self.prints: list[Node] = []

    def expression(self, source: str, scope: dict[str, Node]) -> Node:
        try:
            tree = ast.parse(source, mode="eval")
        except SyntaxError as error:
            raise LanguageError(f"Invalid expression: {error.msg}") from error
        if sum(1 for _ in ast.walk(tree)) > 300:
            raise LanguageError("Expression limit exceeded (300 syntax nodes)")

        def lower(term: ast.AST) -> Node:
            if isinstance(term, ast.Constant) and type(term.value) is int:
                return self.bridge.literal(term.value)
            if isinstance(term, ast.Name):
                if term.id not in scope:
                    raise LanguageError(f"Unknown value {term.id}")
                return scope[term.id]
            if isinstance(term, ast.UnaryOp) and isinstance(term.op, ast.USub):
                return self.bridge.operation("-", self.bridge.literal(0), lower(term.operand))
            if isinstance(term, ast.BinOp):
                operations = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.FloorDiv: "//"}
                operator = operations.get(type(term.op))
                if operator is not None:
                    return self.bridge.operation(operator, lower(term.left), lower(term.right))
            if isinstance(term, ast.Call) and isinstance(term.func, ast.Name) and not term.keywords:
                if term.func.id not in self.functions:
                    raise LanguageError(f"Unknown function {term.func.id}")
                return self.bridge.application(self.functions[term.func.id],
                                               tuple(lower(arg) for arg in term.args))
            raise LanguageError(f"Unsupported expression syntax {type(term).__name__}")

        return lower(tree.body)

    def fresh(self, name: str) -> None:
        if name in self.names or name in self.functions:
            raise LanguageError(f"Duplicate declaration {name}")

    def statement(self, line: str) -> None:
        if match := re.fullmatch(rf"type\s+({NAME})", line):
            self.bridge.types.declare(match[1])
        elif match := re.fullmatch(rf"let\s+({NAME})\s*=\s*(.+)", line):
            self.fresh(match[1])
            self.names[match[1]] = self.expression(match[2], self.names)
        elif match := re.fullmatch(rf"fn\s+({NAME})\((.*?)\)\s*->\s*({NAME})\s*=\s*(.+)", line):
            self.fresh(match[1])
            self.bridge.types.require_type(match[3])
            scope = dict(self.names)
            parameters = []
            seen = set()
            for item in match[2].split(",") if match[2].strip() else []:
                parameter = re.fullmatch(rf"\s*({NAME})\s*:\s*({NAME})\s*", item)
                if parameter is None:
                    raise LanguageError("Parameters must use name:Type syntax")
                name, type_name = parameter.groups()
                if name in seen:
                    raise LanguageError(f"Duplicate parameter {name}")
                seen.add(name)
                node = self.bridge.parameter(name, type_name)
                scope[name] = node
                parameters.append(node)
            body = self.expression(match[4], scope)
            self.functions[match[1]] = self.bridge.define(tuple(parameters), body, match[3])
        elif line.startswith("print "):
            self.prints.append(self.expression(line[6:], self.names))
        else:
            raise LanguageError("Expected type, let, fn, or print declaration")


def run(source: str) -> Result:
    if not isinstance(source, str) or len(source) > 32000:
        raise LanguageError("Source must be text of at most 32000 characters")
    program = Program()
    for number, line in enumerate(source.splitlines(), 1):
        line = line.partition("#")[0].strip()
        if not line:
            continue
        try:
            program.statement(line.removesuffix(";").strip())
        except (LanguageError, RecursionError) as error:
            raise LanguageError(f"Line {number}: {error}") from error
    variables = {name: program.bridge.evaluate(node) for name, node in program.names.items()}
    output = tuple(program.bridge.evaluate(node) for node in program.prints)
    return Result(output, variables, program.bridge.store.snapshot(), tuple(program.bridge.trace))
