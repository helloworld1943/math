"""Compose a small constraint language directly into the shared Node graph."""

from __future__ import annotations

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from node import Graph, GraphSnapshot, Node

from . import integers


MAX_SOURCE = 32_000
MAX_TOKENS = 5000
MAX_NODES = 10_000
MAX_DEPTH = 64


class BridgesError(ValueError):
    def __init__(self, stage: str, message: str, line: int = 1, column: int = 1) -> None:
        self.stage, self.message = stage, message
        self.line, self.column = line, column
        super().__init__(f"{stage} at {line}:{column}: {message}")


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    line: int
    column: int


@dataclass(frozen=True)
class Description:
    kind: str
    context: str
    arguments: tuple[Node, ...]
    argument_slots: tuple[int, ...]
    line: int
    column: int


@dataclass(frozen=True)
class Program:
    graph: GraphSnapshot
    final: Node
    descriptions: Mapping[Node, Description]
    symbols: Mapping[str, Node]
    contexts: Mapping[str, Node]
    requirements: tuple[Node, ...]

    def expression(self, name: str) -> str:
        if name not in self.symbols:
            raise BridgesError("input", f"Unknown element '{name}'")
        descriptions: dict[Node, str] = {}
        for node in self.graph.node_order:
            if node is self.graph.root:
                continue
            info = self.descriptions[node]
            text = node.value.decode("ascii") if node.value is not None else ""
            if info.kind in ("Input", "Integer"):
                descriptions[node] = text
            elif info.kind == "Operation":
                values = [descriptions[arg] for arg in info.arguments]
                descriptions[node] = (
                    f"({'-' if text == 'negate' else '+'}{values[0]})"
                    if len(values) == 1 else f"({values[0]} {text} {values[1]})"
                )
            elif info.kind == "Binding":
                descriptions[node] = text
        target = self.symbols[name]
        info = self.descriptions[target]
        return descriptions[info.arguments[0]] if info.kind == "Binding" else descriptions[target]

    def export_graph(self) -> dict[str, object]:
        return {
            "final": self.final.number,
            "symbols": {name: node.number for name, node in self.symbols.items()},
            "contexts": {name or "<root>": node.number for name, node in self.contexts.items()},
            "nodes": [
                {
                    "id": node.number, "position": position, "kind": info.kind,
                    "context": info.context or "<root>",
                    "text": node.value.decode("ascii") if node.value is not None else None,
                    "value": list(node.value) if node.value is not None else None,
                    "arguments": [arg.number for arg in info.arguments],
                    "argumentSlots": list(info.argument_slots),
                    "outputs": [self.graph.get_output(node, slot).number
                                for slot in range(self.graph.get_output_count(node))],
                    "line": info.line, "column": info.column,
                }
                for position, node in enumerate(self.graph.node_order)
                for info in (self.descriptions[node],)
            ],
        }


_TOKEN = re.compile(
    r"(?P<space>\s+)|(?P<comment>//[^\n]*)|(?P<number>[0-9]+)"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)"
    r"|(?P<punct>[{}();,=+*/-])"
)


def tokenize(source: str) -> tuple[Token, ...]:
    if not isinstance(source, str):
        raise BridgesError("input", "Source must be text")
    if len(source) > MAX_SOURCE:
        raise BridgesError("limit", f"Source exceeds {MAX_SOURCE} characters")
    result: list[Token] = []
    offset, line, column = 0, 1, 1
    while offset < len(source):
        match = _TOKEN.match(source, offset)
        if match is None:
            raise BridgesError("tokenizer", f"Unexpected character {source[offset]!r}", line, column)
        text, kind = match.group(), match.lastgroup
        if kind is None:
            raise RuntimeError("Tokenizer matched without a token category")
        if kind not in ("space", "comment"):
            if len(result) >= MAX_TOKENS:
                raise BridgesError("limit", f"Source exceeds {MAX_TOKENS} tokens", line, column)
            if kind == "number" and len(text) > 1024:
                raise BridgesError("limit", "Integer literal exceeds 1024 digits", line, column)
            result.append(Token(kind, text, line, column))
        lines = text.count("\n")
        column = len(text.rsplit("\n", 1)[-1]) + 1 if lines else column + len(text)
        line += lines
        offset = match.end()
    result.append(Token("end", "", line, column))
    return tuple(result)


class _Parser:
    def __init__(self, source: str) -> None:
        self.tokens = tokenize(source)
        self.index = 0
        self.graph = Graph()
        self.context = ""
        self.depth = 0
        self.descriptions: dict[Node, Description] = {
            self.graph.root: Description("Root", "", (), (), 1, 1),
        }
        self.symbols: dict[str, Node] = {}
        self.contexts: dict[str, Node] = {}
        self.requirements: list[Node] = []
        self.contexts[""] = self.compose("Context", (), self.tokens[0], b"<root>")

    @property
    def token(self) -> Token:
        return self.tokens[self.index]

    def error(self, stage: str, message: str, token: Token | None = None) -> BridgesError:
        location = token or self.token
        return BridgesError(stage, message, location.line, location.column)

    def take(self, text: str | None = None) -> Token:
        token = self.token
        if text is not None and token.text != text:
            raise self.error("syntax", f"Expected '{text}', got {token.text or 'end of source'!r}")
        if token.kind == "end":
            raise self.error("syntax", "Unexpected end of source")
        self.index += 1
        return token

    def name(self, *, simple: bool = False) -> Token:
        token = self.token
        if token.kind != "name":
            raise self.error("syntax", "Expected a name")
        if simple and ("." in token.text or token.text in ("node", "ctx") or token.text.startswith("Req_")):
            raise self.error("binding", "Declarations require a simple, non-reserved name")
        return self.take()

    def qualify(self, name: str) -> str:
        return f"{self.context}.{name}" if self.context else name

    def compose(self, kind: str, args: tuple[Node, ...], token: Token, value: bytes | None = None) -> Node:
        if len(self.descriptions) >= MAX_NODES:
            raise self.error("limit", f"Graph exceeds {MAX_NODES} nodes", token)
        context = self.contexts.get(self.context)
        targets = tuple(dict.fromkeys((self.graph.root, *((context,) if context is not None else ()), *args)))
        node = self.graph.create_node(len(targets), value=value)
        for slot, target in enumerate(targets):
            self.graph.edit_link(node, slot, target)
        self.descriptions[node] = Description(
            kind, self.context, args, tuple(targets.index(arg) for arg in args),
            token.line, token.column,
        )
        return node

    def lookup(self, name: Token, *, context: bool = False) -> Node:
        table = self.contexts if context else self.symbols
        scope = self.context
        while True:
            candidate = f"{scope}.{name.text}" if scope else name.text
            if candidate in table:
                owner = candidate.rpartition(".")[0]
                if context or owner == "" or self.context == owner or self.context.startswith(owner + "."):
                    return table[candidate]
            if not scope:
                break
            scope = scope.rpartition(".")[0]
        raise self.error("binding", f"Unknown or out-of-scope {'context' if context else 'element'} '{name.text}'", name)

    def declare(self, name: Token, value: Node) -> None:
        full = self.qualify(name.text)
        if full in self.symbols or full in self.contexts:
            raise self.error("binding", f"'{full}' is already declared; expression definitions are not assignments", name)
        self.symbols[full] = value

    def statements(self, closing: bool = False) -> tuple[Node, ...]:
        result = []
        while self.token.kind != "end" and self.token.text != "}":
            if self.token.text == "ctx":
                start = self.take()
                name = self.name(simple=True)
                full = self.qualify(name.text)
                if full in self.contexts or full in self.symbols:
                    raise self.error("binding", f"'{full}' is already declared", name)
                self.take("{")
                if len(full.split(".")) > MAX_DEPTH:
                    raise self.error("limit", "Context nesting is too deep", start)
                header = self.compose("Context", (), start, full.encode("ascii"))
                self.contexts[full] = header
                saved, self.context = self.context, full
                body = self.statements(closing=True)
                self.take("}")
                block = self.compose("ContextBody", (header, *body), start)
                self.context = saved
                result.append(block)
            elif self.token.text.startswith("Req_"):
                result.append(self.requirement())
            else:
                input_node = self.token.text == "node"
                start = self.take("node") if input_node else self.token
                name = self.name(simple=True)
                if input_node:
                    value = self.compose("Input", (), start, self.qualify(name.text).encode("ascii"))
                else:
                    self.take("=")
                    expression = self.expression()
                    value = self.compose("Binding", (expression,), start, self.qualify(name.text).encode("ascii"))
                self.declare(name, value)
                self.take(";")
                result.append(value)
        if closing and self.token.kind == "end":
            raise self.error("syntax", "Expected '}' before end of source")
        return tuple(result)

    def requirement(self) -> Node:
        name = self.name()
        if name.text not in integers.ARITIES and name.text != "Req_IsParam":
            raise self.error("schema", f"Unknown requirement '{name.text}'", name)
        self.take("(")
        args = []
        if self.token.text != ")":
            args.append(self.expression())
            while self.token.text == ",":
                self.take(",")
                args.append(self.lookup(self.name(), context=True) if name.text == "Req_IsParam" else self.expression())
        self.take(")")
        expected = 2 if name.text == "Req_IsParam" else integers.ARITIES[name.text]
        if len(args) != expected:
            raise self.error("schema", f"{name.text} requires {expected} arguments", name)
        if name.text == "Req_IsParam":
            if self.descriptions[args[0]].kind != "Input":
                raise self.error("schema", "Req_IsParam requires a declared input node, not a computed expression", name)
            if args[1] is not self.contexts[self.context]:
                raise self.error("schema", "Req_IsParam must refer to the current context", name)
        node = self.compose("Requirement", tuple(args), name, name.text.encode("ascii"))
        self.requirements.append(node)
        self.take(";")
        return node

    def expression(self, minimum: int = 0) -> Node:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise self.error("limit", "Expression nesting is too deep")
        try:
            start = self.token
            if start.text in ("+", "-"):
                self.take()
                arg = self.expression(30)
                left = self.compose("Operation", (arg,), start, b"negate" if start.text == "-" else b"positive")
            elif start.text == "(":
                self.take()
                left = self.expression()
                self.take(")")
            elif start.kind == "number":
                self.take()
                left = self.compose("Integer", (), start, start.text.encode("ascii"))
            elif start.kind == "name":
                left = self.lookup(self.take())
            else:
                raise self.error("syntax", "Expected an integer, an earlier element, or a parenthesized expression")
            precedence = {"+": 10, "-": 10, "*": 20, "/": 20}
            while self.token.text in precedence and precedence[self.token.text] >= minimum:
                operator = self.take()
                right = self.expression(precedence[operator.text] + 1)
                left = self.compose("Operation", (left, right), operator, operator.text.encode("ascii"))
            return left
        finally:
            self.depth -= 1

    def run(self) -> Program:
        body = self.statements()
        if self.token.kind != "end":
            raise self.error("syntax", "Unexpected '}'")
        final = self.compose("ContextBody", (self.contexts[""], *body), self.token)
        return Program(
            self.graph.commit(), final, MappingProxyType(dict(self.descriptions)),
            MappingProxyType(dict(self.symbols)), MappingProxyType(dict(self.contexts)),
            tuple(self.requirements),
        )


def parse(source: str) -> Program:
    return _Parser(source).run()
