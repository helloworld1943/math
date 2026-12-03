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


def scan(text: str) -> tuple[set[str], list[Record]]:
    if not isinstance(text, str) or len(text) > MAX_X:
        raise fail(f"Language X must be text of at most {MAX_X} characters")
    lexer = re.compile(r'\s+|//[^\n]*|"(?:[^"\\\x00-\x1f]|\\.)*"|[A-Za-z_][A-Za-z_0-9]*|[0-9]+|[(),;]')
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
    cursor, declared, records = 0, set(), []

    def take(expected=None):
        nonlocal cursor
        if cursor == len(tokens):
            raise fail(f"Expected {expected or 'token'} at end of input", line)
        raw, position = tokens[cursor]
        cursor += 1
        if expected is not None and raw != expected:
            raise fail(f"Expected {expected}, got {raw}", position)
        return raw, position

    while cursor < len(tokens):
        head, position = take()
        if head == "node":
            symbol, at = take()
            if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", symbol):
                raise fail("Expected a node identifier", at)
            take(";")
            if symbol in declared:
                raise fail(f"Duplicate node {symbol}", position)
            declared.add(symbol)
            if len(declared) > 200000:
                raise fail("Language X node limit exceeded", position)
            continue
        if not head.startswith("Req_"):
            raise fail("Only node declarations and Req statements are allowed", position)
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
                elif raw in declared:
                    arguments.append(Ref(raw))
                else:
                    raise fail(f"Unknown node or invalid argument {raw}", at)
                if cursor == len(tokens) or tokens[cursor][0] != ",":
                    break
                take(",")
        take(")")
        take(";")
        records.append(Record(len(records), head, tuple(arguments), position))
    return declared, records
