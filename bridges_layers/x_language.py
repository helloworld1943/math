"""Language X: node declarations and Req records, without embedded Nod source."""

from dataclasses import dataclass, field
from functools import lru_cache
import json
import re

from lark import Token, UnexpectedInput
from node import Node
from nod import standard
from nod.language import Composer, LanguageError, Program, decode_string, make_parser, parse

MAX_X = 8_000_000
SPECIAL = {
    "call": "Req_Apply", "binary": "Req_Operation", "class_decl": "Req_Class",
    "declaration": "Req_Binding", "Program": "Req_ProgramDescription",
}


def predicate(kind: str) -> str:
    return SPECIAL.get(kind, "Req_" + "".join(part[:1].upper() + part[1:] for part in kind.split("_")))


@lru_cache(maxsize=1)
def grammar_predicates() -> dict[str, str]:
    kinds = {"Program", "TokenSequence", "call", "variable"}
    for rule in make_parser().rules:
        if not str(rule.origin.name).startswith("__"):
            kinds.add(str(rule.alias or rule.origin.name))
    result = {predicate(kind): kind for kind in kinds}
    if len(result) != len(kinds):
        raise RuntimeError("Grammar constructors need distinct Language X names")
    return result


@dataclass(frozen=True)
class Ref:
    name: str


@dataclass(frozen=True)
class Record:
    id: int
    name: str
    arguments: tuple
    line: int


@dataclass
class Unit:
    name: str
    role: str
    program: Program
    symbols: dict[Node, str]
    rows: dict[Node, int]
    relation_info: dict[int, dict] = field(default_factory=dict)


def fail(message: str, line: int = 1) -> LanguageError:
    return LanguageError("language-x", message, line)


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

    def name():
        raw, position = take()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", raw):
            raise fail("Expected a node identifier", position)
        return raw

    while cursor < len(tokens):
        head, position = take()
        if head == "node":
            symbol = name()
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


def signature(program: Program) -> tuple:
    indices = {node: index for index, node in enumerate(program.graph.node_order)}
    return tuple(
        (info.kind, program.text(node) if info.token else None,
         tuple(indices[child] for child in info.children))
        for node in program.graph.node_order[1:] for info in (program.description(node),)
    )


def validate_grammar(program: Program) -> None:
    """Replay explicit token records through grammar actions, and compare every description."""
    composer = Composer()
    parser = make_parser(composer)
    interactive = parser.parse_interactive()
    offset, depth, tokens = 0, 0, []
    for original in program.tokens:
        info, raw = program.description(original), program.text(original)
        lexed = list(parser.lex(raw))
        if len(lexed) != 1 or lexed[0].type != info.kind or str(lexed[0]) != raw:
            raise fail(f"Token {info.kind} does not match its exact spelling")
        if info.kind in ("INTEGER", "DECIMAL") and len(raw) > 1024:
            raise fail("Numeric token exceeds 1024 characters")
        if info.kind == "STRING":
            decode_string(raw, info.line, info.column)
        if raw in ("{", "("):
            depth += 1
        elif raw in ("}", ")"):
            depth -= 1
        if depth > 80:
            raise fail("Syntax nesting exceeds 80 levels")
        token = Token(info.kind, raw, start_pos=offset, line=info.line, column=info.column)
        composer.token(token)
        tokens.append(token)
        offset += len(raw) + 1
    for token in tokens:
        interactive.feed_token(token)
    syntax = interactive.feed_eof()
    sequence = composer.compose("TokenSequence", tuple(composer.tokens))
    final = composer.compose("Program", (syntax, sequence))
    rebuilt = Program(composer.graph.commit(), final, composer.descriptions, tuple(composer.tokens))
    if signature(rebuilt) != signature(program):
        raise fail("Description records do not match the grammar reductions of their token records")


@lru_cache(maxsize=8)
def library_signature(package: str, source: str) -> tuple:
    return signature(parse(source))


def decode(text: str) -> tuple[list[Unit], list[Record], str]:
    declared, records = scan(text)
    constructors = grammar_predicates()
    definitions, origins, units, goals = {}, {}, [], []
    for row in records:
        args = row.arguments
        if row.name == "Req_CheckProgram":
            if len(args) != 1 or not isinstance(args[0], Ref):
                raise fail("Req_CheckProgram requires one unit node", row.line)
            goals.append(args[0].name)
            continue
        if not args or not isinstance(args[0], Ref):
            raise fail("A Req record needs a subject node", row.line)
        subject = args[0].name
        if row.name == "Req_Origin":
            if len(args) != 3 or any(type(value) is not int or value < 1 for value in args[1:]):
                raise fail("Req_Origin(node, positiveLine, positiveColumn) expected", row.line)
            if subject in origins:
                raise fail("Duplicate origin", row.line)
            origins[subject] = args[1:]
            continue
        if subject in definitions:
            raise fail(f"Repeated definition of {subject}", row.line)
        if row.name == "Req_Unit":
            if (len(args) != 4 or not isinstance(args[1], str)
                    or not isinstance(args[2], str) or not isinstance(args[3], Ref)):
                raise fail('Req_Unit(unit, "filename", "user or library:package", program) expected', row.line)
            units.append(row)
        elif row.name == "Req_Token":
            if len(args) != 3 or not all(isinstance(value, str) for value in args[1:]):
                raise fail('Req_Token(node, "token kind", "exact spelling") expected', row.line)
        elif row.name in constructors:
            if not all(isinstance(value, Ref) for value in args[1:]):
                raise fail("Grammar-constructor operands must be nodes", row.line)
        else:
            raise fail(f"Unknown requirement {row.name}", row.line)
        definitions[subject] = row
    if set(definitions) != declared:
        raise fail("Every declared node needs exactly one definition")
    if len(goals) != 1:
        raise fail("Exactly one Req_CheckProgram entry is required")
    if not 1 <= len(units) <= 40:
        raise fail("One to forty explicit compilation units are required")
    loaded, used, filenames = [], set(), set()
    for unit in units:
        subject, filename, role, final_ref = unit.arguments
        if (not filename or len(filename) > 255 or filename != filename.strip()
                or "\\" in filename or ":" in filename
                or any(ord(char) < 32 or ord(char) == 127 for char in filename)
                or any(part in ("", ".", "..") for part in filename.split("/"))
                or filename in filenames):
            raise fail("Unit filenames must be distinct safe relative paths", unit.line)
        filenames.add(filename)
        reachable, pending = set(), [final_ref.name]
        while pending:
            symbol = pending.pop()
            if symbol in reachable:
                continue
            row = definitions[symbol]
            if row.name == "Req_Unit":
                raise fail("A description cannot contain a compilation-unit node", row.line)
            reachable.add(symbol)
            pending.extend(arg.name for arg in row.arguments[1:] if isinstance(arg, Ref))
        if reachable & used:
            raise fail("Compilation units must not share description identities")
        used.update(reachable | {subject.name})
        composer = Composer()
        mapping, reverse, row_map = {}, {}, {}
        for row in records:
            if row.name == "Req_Origin" or row.name == "Req_CheckProgram" or not row.arguments:
                continue
            symbol = row.arguments[0].name
            if symbol not in reachable:
                continue
            if row.name == "Req_Token":
                _, kind, raw = row.arguments
                if len(composer.tokens) >= 5000:
                    raise fail("A unit exceeds 5000 tokens", row.line)
                node = composer.graph.create_node(value=raw.encode())
                composer.graph.edit_link(node, 0, composer.graph.root)
                from nod.language import Description
                line, column = origins.get(symbol, (1, 1))
                composer.descriptions[node] = Description(kind, (), (), line, column, True)
                composer.tokens.append(node)
            else:
                if any(arg.name not in mapping for arg in row.arguments[1:]):
                    raise fail("Description dependencies must be defined earlier (cycles are forbidden)", row.line)
                node = composer.compose(constructors[row.name], tuple(mapping[arg.name] for arg in row.arguments[1:]))
            mapping[symbol], reverse[node], row_map[node] = node, symbol, row.id
        if final_ref.name not in mapping:
            raise fail("Missing final program description", unit.line)
        program = Program(composer.graph.commit(), mapping[final_ref.name],
                          composer.descriptions, tuple(composer.tokens))
        try:
            validate_grammar(program)
        except LanguageError:
            raise
        except (ValueError, KeyError, UnexpectedInput) as error:
            raise fail(f"Invalid grammar description: {error}", unit.line) from error
        if role.startswith("library:"):
            package = role.removeprefix("library:")
            source = standard.source(package)
            if (source is None or filename != package + ".nod"
                    or signature(program) != library_signature(package, source)):
                raise fail("Library authority requires the exact installed standard-library description", unit.line)
        elif role != "user":
            raise fail("Unknown compilation-unit role", unit.line)
        loaded.append(Unit(filename, role, program, reverse, row_map))
    if used != declared or not set(origins) <= used - {row.arguments[0].name for row in units}:
        raise fail("Orphan nodes or origins outside the described compilation units")
    goal_unit = next((row for row in units if row.arguments[0].name == goals[0]), None)
    if goal_unit is None or goal_unit.arguments[1:3] != ("main.nod", "user"):
        raise fail("Req_CheckProgram must select the user unit main.nod")
    loaded.sort(key=lambda unit: (unit.name != "main.nod", unit.role != "user", unit.name))
    return loaded, records, goals[0]


def translate(source: str, sources: dict[str, str] | None = None) -> dict[str, object]:
    sources = {} if sources is None else sources
    if (not isinstance(sources, dict) or len(sources) > 32
            or any(not isinstance(key, str) or not isinstance(value, str) for key, value in sources.items())
            or "main.nod" in sources):
        raise fail("Additional sources must map up to 32 filenames (not main.nod) to text")
    if not isinstance(source, str) or len(source) + sum(map(len, sources.values())) > 128000:
        raise fail("At most 128000 aggregate source characters")
    programs = [(name, "user", parse(text)) for name, text in [("main.nod", source), *sorted(sources.items())]]
    for _, _, program in programs:
        family = next((node for node, info in program.descriptions.items()
                       if info.kind in ("family_schema_marker", "family_cases_marker")), None)
        if family is not None:
            raise program.fail("unsupported", family,
                               "Owned family normalization is not supported by the legacy grammar-X serializer")
    packages = {p.path(p.description(block).children[0]) for _, _, p in programs for block in p.top()}
    for _, _, program in programs:
        for block in program.top():
            for item in program.description(block).children[1:]:
                if program.description(item).kind != "import_decl":
                    continue
                package = program.path(program.description(item).children[0])
                if package not in packages and (library := standard.source(package)) is not None:
                    packages.add(package)
                    programs.append((package + ".nod", "library:" + package, parse(library)))
    lines, rows = [], []
    for index, (filename, role, program) in enumerate(programs):
        unit = f"u{index}"
        lines.append(f"node {unit};")
        for node in program.graph.node_order[1:]:
            symbol, info = f"u{index}n{node.number}", program.description(node)
            lines.append(f"node {symbol};")
            if info.token:
                statement = f"Req_Token({symbol}, {json.dumps(info.kind)}, {json.dumps(program.text(node))});"
            else:
                children = "".join(f", u{index}n{child.number}" for child in info.children)
                statement = f"{predicate(info.kind)}({symbol}{children});"
            lines.append(statement)
            rows.append({"line": len(lines), "symbol": symbol, "predicate": statement.split("(")[0],
                         "file": filename, "sourceLine": info.line, "sourceColumn": info.column,
                         "kind": info.kind, "text": statement})
            if info.token:
                lines.append(f"Req_Origin({symbol}, {info.line}, {info.column});")
        lines.append(f"Req_Unit({unit}, {json.dumps(filename)}, {json.dumps(role)}, u{index}n{program.final.number});")
    lines.append("Req_CheckProgram(u0);")
    text = "\n".join(lines) + "\n"
    if len(text) > MAX_X:
        raise fail("Expanded Language X exceeds its transport limit")
    return {"text": text, "rows": rows, "units": len(programs),
            "semantics": "Existing Nod semantics, extracted through actual Req invocations; not independent"}
