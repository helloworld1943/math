"""Small reader/writer for generated u+ examples, not a grammar-rule execution engine."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import TypeAlias


@dataclass(frozen=True)
class Ordinary:
    name: str


@dataclass(frozen=True)
class Reference:
    name: str
    target: str


@dataclass(frozen=True)
class Application:
    predicate: str
    arguments: tuple[str, ...]
    literal: str | None = None


@dataclass(frozen=True)
class Context:
    name: str
    statements: tuple[Statement, ...]
    ordered: bool = False


Statement: TypeAlias = Ordinary | Reference | Application | Context


def render(statement: Statement, depth: int = 0) -> str:
    indent = "    " * depth
    if isinstance(statement, Ordinary):
        return f"{indent}node {statement.name};"
    if isinstance(statement, Reference):
        return f"{indent}ref({statement.target}) {statement.name};"
    if isinstance(statement, Application):
        args = list(statement.arguments)
        if statement.literal is not None:
            args.append(json.dumps(statement.literal, ensure_ascii=True))
        return f"{indent}{statement.predicate}({', '.join(args)});"
    opening, closing = ("[", "]") if statement.ordered else ("{", "}")
    return "\n".join((
        f"{indent}{statement.name} {opening}",
        *(render(child, depth + 1) for child in statement.statements),
        f"{indent}{closing}",
    ))


TOKEN = re.compile(r'\s+|//[^\n]*|"(?:[^"\\\x00-\x1f]|\\.)*"|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|[{}[\](),;]')
NAME = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*")


def parse_example(text: str) -> Context:
    tokens = []
    offset = 0
    while offset < len(text):
        match = TOKEN.match(text, offset)
        if match is None:
            raise ValueError(f"Invalid u+ example syntax at character {offset}")
        token = match.group()
        if not token.isspace() and not token.startswith("//"):
            tokens.append(token)
        offset = match.end()
    position = 0

    def take(expected: str | None = None) -> str:
        nonlocal position
        if position == len(tokens):
            raise ValueError(f"Unexpected end of example; expected {expected}")
        token = tokens[position]
        if expected is not None and token != expected:
            raise ValueError(f"Expected {expected!r}, found {token!r}")
        position += 1
        return token

    def name() -> str:
        token = take()
        if NAME.fullmatch(token) is None:
            raise ValueError(f"Expected name, found {token!r}")
        return token

    def statement() -> Statement:
        symbol = name()
        if symbol == "node":
            result = Ordinary(name())
            take(";")
            return result
        if symbol == "ref":
            take("(")
            target = name()
            take(")")
            reference = Reference(name(), target)
            take(";")
            return reference
        if position < len(tokens) and tokens[position] in ("{", "["):
            opening = take()
            closing = "}" if opening == "{" else "]"
            statements = []
            while position < len(tokens) and tokens[position] != closing:
                statements.append(statement())
            take(closing)
            return Context(symbol, tuple(statements), opening == "[")
        if not symbol.startswith("Req_"):
            raise ValueError(f"Unknown example statement {symbol!r}")
        take("(")
        args = [name()]
        literal = None
        while position < len(tokens) and tokens[position] == ",":
            take(",")
            if position < len(tokens) and tokens[position].startswith('"'):
                literal = json.loads(take())
                break
            args.append(name())
        take(")")
        take(";")
        return Application(symbol, tuple(args), literal)

    root = statement()
    if position != len(tokens) or not isinstance(root, Context) or root.name != "global" or root.ordered:
        raise ValueError("An example must contain exactly one unordered global context")
    return root


@dataclass(frozen=True)
class ResolvedApplication:
    owner: str
    predicate: str
    arguments: tuple[str, ...]
    literal: str | None


def validate_example(root: Context, extra_signatures: dict[str, int] | None = None
                     ) -> tuple[dict[str, Statement], tuple[ResolvedApplication, ...]]:
    from node import Graph
    from .catalog import BY_NAME, LITERAL_REQUIREMENTS
    from .scene_patterns import CLAIM_MARKERS
    from .model import check_literal

    graph = Graph()
    nodes = {"global": graph.root}
    definitions: dict[str, Statement] = {"global": root}
    applications = []

    def resolve(path: str, owner: str) -> str:
        if "." in path and not path.startswith("global."):
            raise ValueError(f"Nonlocal source path must start with global: {path}")
        absolute = path if path == "global" or path.startswith("global.") else owner + "." + path
        if absolute not in nodes:
            raise ValueError(f"Undeclared or forward reference: {absolute}")
        return absolute

    def populate(context: Context, owner: str) -> None:
        for item in context.statements:
            if isinstance(item, Application):
                if item.predicate in BY_NAME:
                    arity = len(BY_NAME[item.predicate].inputs)
                    permits_literal = item.predicate in LITERAL_REQUIREMENTS
                elif item.predicate in CLAIM_MARKERS:
                    arity, permits_literal = 1, False
                elif extra_signatures is not None and item.predicate in extra_signatures:
                    arity, permits_literal = extra_signatures[item.predicate], False
                else:
                    raise ValueError(f"Unknown input predicate: {item.predicate}")
                if len(item.arguments) != arity:
                    raise ValueError(f"Wrong arity for {item.predicate}")
                if item.literal is not None and not permits_literal:
                    raise ValueError(f"Unexpected literal on {item.predicate}")
                if item.literal is not None:
                    value = json.loads(item.literal) if item.predicate == "Req_IsNumber" else item.literal
                    check_literal(item.predicate, value, item.arguments[0])
                args = tuple(resolve(arg, owner) for arg in item.arguments)
                targets = (owner, *args)
                if len(set(targets)) != len(targets):
                    raise ValueError(f"Duplicate owner/argument targets: {item.predicate}")
                record = ResolvedApplication(owner, item.predicate, args, item.literal)
                if record in applications:
                    continue
                applications.append(record)
                fact = graph.create_node(len(targets))
                for slot, target in enumerate(targets):
                    graph.edit_link(fact, slot, nodes[target])
                continue
            if "." in item.name or item.name == "global" or NAME.fullmatch(item.name) is None:
                raise ValueError(f"Invalid local declaration name: {item.name}")
            path = owner + "." + item.name
            if path in nodes:
                raise ValueError(f"Duplicate local declaration: {path}")
            if isinstance(item, Context):
                node = graph.create_context()
            elif isinstance(item, Reference):
                node = graph.create_entity(2)
            else:
                node = graph.create_entity()
            nodes[path] = node
            definitions[path] = item
            graph.edit_link(node, 0, nodes[owner])
            if isinstance(item, Reference):
                graph.edit_link(node, 1, nodes[resolve(item.target, owner)])
            elif isinstance(item, Context):
                populate(item, path)

    if root.name != "global" or root.ordered:
        raise ValueError("Expected unordered global context")
    populate(root, "global")
    for record in applications:
        if record.predicate in CLAIM_MARKERS:
            if not isinstance(definitions[record.arguments[0]], Context):
                raise ValueError(f"{record.predicate} requires a context target")
            if record.predicate == "Req_IsAssertedContext" and any(
                item.arguments == record.arguments and item.predicate in CLAIM_MARKERS
                and item.predicate != "Req_IsAssertedContext" for item in applications
            ):
                raise ValueError("A quoted claim cannot also be an asserted decoration scope")
    graph.commit()
    return definitions, tuple(applications)
