"""The independent node/Req syntax. Standard library only; no Nod imports."""

from dataclasses import dataclass
import json
import re

MAX_X = 8_000_000


class XError(ValueError):
    def __init__(self, message: str, line: int = 1, stage: str = "language-x"):
        self.message, self.line, self.column, self.stage = message, line, 1, stage
        super().__init__(f"{stage} at {line}: {message}")

    def as_dict(self):
        return {"stage": self.stage, "message": self.message, "line": self.line, "column": 1}


def fail(message: str, line: int = 1) -> XError:
    return XError(message, line)


@dataclass(frozen=True)
class Ref:
    name: str


@dataclass(frozen=True)
class Record:
    id: int
    name: str
    arguments: tuple
    line: int
    context: str | None = None


@dataclass(frozen=True)
class ParsedGraph:
    declared: set[str]
    records: list[Record]
    containers: dict[str, str | None]
    contexts: frozenset[str]


def parse_graph(text: str, *, context_relation: str | None = "Req_Context") -> ParsedGraph:
    if not isinstance(text, str) or len(text) > MAX_X:
        raise fail(f"Language X must be text of at most {MAX_X} characters")
    lexer = re.compile(r'\s+|//[^\n]*|"(?:[^"\\\x00-\x1f]|\\.)*"|[A-Za-z_][A-Za-z_0-9]*|[0-9]+|[(),;{}.]')
    tokens, offset, line = [], 0, 1
    while offset < len(text):
        match = lexer.match(text, offset)
        if match is None:
            raise fail("Expected node declaration or Req statement", line)
        raw = match[0]
        if not raw.isspace() and not raw.startswith("//"):
            tokens.append((raw, line))
            if len(tokens) > 1_000_000:
                raise fail("Language X token limit exceeded", line)
        line += raw.count("\n")
        offset = match.end()
    cursor, records = 0, []
    scopes = {(): {}}
    containers, contexts, counts = {}, set(), {}
    current = ()

    def take(expected=None):
        nonlocal cursor
        if cursor == len(tokens):
            raise fail(f"Expected {expected or 'token'} at end of input", line)
        raw, position = tokens[cursor]
        cursor += 1
        if expected is not None and raw != expected:
            raise fail(f"Expected {expected}, got {raw}", position)
        return raw, position

    def declare(symbol, position, is_context=False):
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", symbol):
            raise fail("Expected a node identifier", position)
        if symbol in scopes[current]:
            raise fail(f"Duplicate node {symbol}", position)
        path = (*current, symbol)
        scopes[current][symbol] = path
        containers[path] = current or None
        counts[symbol] = counts.get(symbol, 0) + 1
        if len(containers) > 200000:
            raise fail("Language X node limit exceeded", position)
        if is_context:
            scopes[path] = {}
            contexts.add(path)
        return path

    def lookup(symbol, position):
        scope = current
        while True:
            if symbol in scopes[scope]:
                return scopes[scope][symbol]
            if not scope:
                raise fail(f"Unknown node or inaccessible context member {symbol}", position)
            scope = scope[:-1]

    while cursor < len(tokens):
        head, position = take()
        if head == "}":
            if not current:
                raise fail("Unexpected context closing brace", position)
            current = current[:-1]
            continue
        if head in ("node", "context"):
            symbol, at = take()
            is_context = head == "context"
            if is_context and context_relation is None:
                raise fail("This graph schema does not declare context support", position)
            path = declare(symbol, at, is_context)
            take("{" if is_context else ";")
            if is_context:
                records.append((context_relation, (path,), position, current or None))
                current = path
                if len(current) > 100:
                    raise fail("Context nesting limit exceeded", position)
            continue
        if not head.startswith("Req_"):
            raise fail("Only node/context declarations and Req statements are allowed", position)
        take("(")
        arguments = []
        if cursor < len(tokens) and tokens[cursor][0] != ")":
            while True:
                raw, at = take()
                if raw.startswith('"'):
                    try:
                        value = json.loads(raw)
                        value.encode("utf-8")
                    except (ValueError, UnicodeError) as error:
                        raise fail(f"Invalid quoted text: {error}", at) from error
                    arguments.append(value)
                elif raw.isdigit() and len(raw) <= 1024:
                    arguments.append(int(raw))
                elif re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", raw):
                    if cursor < len(tokens) and tokens[cursor][0] == ".":
                        raise fail("Context members are private; qualified node access is not allowed", at)
                    arguments.append(lookup(raw, at))
                else:
                    raise fail(f"Unknown node or invalid argument {raw}", at)
                if cursor == len(tokens) or tokens[cursor][0] != ",":
                    break
                take(",")
        take(")")
        take(";")
        records.append((head, tuple(arguments), position, current or None))
    if current:
        raise fail("Expected } at end of context", line)
    # Keep unique spellings stable for existing trace subjects. Repeated local
    # spellings get qualified internal identities, never source access paths.
    identity = {path: path[-1] if counts[path[-1]] == 1 else ".".join(path) for path in containers}
    rows = [Record(index, name, tuple(Ref(identity[arg]) if isinstance(arg, tuple) else arg
                                     for arg in arguments), at, identity[scope] if scope else None)
            for index, (name, arguments, at, scope) in enumerate(records)]
    return ParsedGraph(set(identity.values()), rows,
                       {identity[path]: identity[parent] if parent else None
                        for path, parent in containers.items()},
                       frozenset(identity[path] for path in contexts))


def scan(text: str) -> tuple[set[str], list[Record]]:
    parsed = parse_graph(text)
    return parsed.declared, parsed.records
