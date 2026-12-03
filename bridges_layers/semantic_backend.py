"""Canonical backend generation from semantic relations, without original source.

Generated grammar and token nodes exist only at this compiler boundary, so
Nod's existing semantic implementation can be reused without exposing its AST
as the user language.
"""

from dataclasses import dataclass
from functools import lru_cache
import json
import re

from node import Node
from nod import standard
from nod.language import Composer, LanguageError, Program, make_parser
from lark import UnexpectedInput

from .semantic_model import Model, identifier
from .x_language import Unit, fail
from .x_syntax import XError


@dataclass(frozen=True)
class Code:
    text: str
    marks: tuple[tuple[int, int, str], ...] = ()


def join(*parts: str | Code) -> Code:
    text, marks, offset = [], [], 0
    for part in parts:
        part = Code(part) if isinstance(part, str) else part
        text.append(part.text)
        marks.extend((start + offset, end + offset, symbol) for start, end, symbol in part.marks)
        offset += len(part.text)
    return Code("".join(text), tuple(marks))


def separated(parts: list[Code], separator: str = ",") -> Code:
    values = []
    for index, part in enumerate(parts):
        if index:
            values.append(separator)
        values.append(part)
    return join(*values)


def mark(symbol: str, code: str | Code) -> Code:
    code = Code(code) if isinstance(code, str) else code
    return Code(code.text, (*code.marks, (0, len(code.text), symbol)))


class Emitter:
    def __init__(self, model: Model):
        self.m = model
        self.active: set[str] = set()
        self.reached: set[str] = set()

    def flag(self, symbol: str, predicate: str) -> bool:
        return self.m.one(symbol, predicate) is not None

    def name(self, symbol: str, default: bool = True) -> str:
        result = self.m.one(symbol, "Req_Name")
        return identifier(result[0] if result else symbol) if result or default else ""

    def ref(self, symbol: str, predicate: str) -> str:
        return self.m.one(symbol, predicate, True)[0].name

    def binding(self, symbol: str, scope: str, *, type_scope: str | None = None) -> Code:
        self.m.owner(symbol, scope)
        self.m.definition(symbol)
        if self.m.role(symbol) != "var":
            raise fail("A binding requires Req_IsVar")
        anonymous = self.flag(symbol, "Req_Anonymous")
        name = self.name(symbol, default=not anonymous)
        if anonymous and name:
            raise fail("An anonymous binding cannot also have Req_Name")
        declared = self.expr(self.ref(symbol, "Req_DeclaredType"), type_scope or scope)
        constant = "const " if self.flag(symbol, "Req_Const") else ""
        self.reached.add(symbol)
        return mark(symbol, join(constant, "(", declared, ")", (" " + name) if name else ""))

    def expr(self, symbol: str, scope: str, *, result_atom: bool = False) -> Code:
        if len(self.active) >= 180 or symbol in self.active:
            raise fail("Expression dependencies are cyclic or exceed 180 levels")
        self.active.add(symbol)
        self.reached.add(symbol)
        try:
            return self._expr(symbol, scope, result_atom=result_atom)
        finally:
            self.active.remove(symbol)

    def _expr(self, symbol: str, scope: str, *, result_atom: bool) -> Code:
        row = self.m.definition(symbol)
        args, kind = row.arguments[1:], self.m.role(symbol)
        if kind == "builtin":
            if args[0] not in ("Int", "Bool", "Float", "String", "SortU"):
                raise fail("Unknown builtin type")
            code = Code(args[0])
        elif kind == "sort":
            code = Code(f"Sort({args[0]})")
        elif kind == "integer":
            if len(str(args[0])) > 1024:
                raise fail("Integer literal exceeds Nod's 1024-digit limit")
            code = Code(str(args[0]))
        elif kind == "float":
            if not re.fullmatch(r"[0-9]+\.[0-9]+(?:[eE][+-]?[0-9]+)?|[0-9]+[eE][+-]?[0-9]+", args[0]):
                raise fail("Invalid Float constant representation")
            code = Code(args[0])
        elif kind == "string":
            if len(args[0]) > 32000:
                raise fail("String literal exceeds 32000 characters")
            code = Code(json.dumps(args[0], ensure_ascii=False))
        elif kind == "boolean":
            if args[0] not in ("true", "false"):
                raise fail("Boolean values are true or false")
            code = Code(args[0])
        elif kind == "nil":
            code = Code("nil")
        elif kind == "reference":
            if args[0].name != scope:
                raise fail(f"Reference {symbol} belongs to {args[0].name}, not {scope}")
            code = Code(identifier(args[1], path=True))
        elif kind == "var":
            owner = self.m.owners.get(symbol)
            current, seen = scope, set()
            while current != owner and current in self.m.owners and current not in seen:
                seen.add(current)
                current = self.m.owners[current]
            if current != owner:
                raise fail("Direct variable references must stay within the declaring lexical scope")
            if self.flag(symbol, "Req_Anonymous"):
                raise fail("An anonymous input needs an explicit lookup, not a direct variable reference")
            spelling = self.name(symbol)
            for other, parent in self.m.owners.items():
                if other != symbol and parent in seen and self.m.role(other) == "var":
                    names = self.m.properties.get((other, "Req_Name"))
                    if (names[0].arguments[1] if names else other) == spelling:
                        raise fail("A direct variable identity is shadowed here; use an explicit semantic reference")
            code = Code(spelling)
        elif kind == "call":
            target = self.expr(args[0].name, scope, result_atom=result_atom)
            values = [self.expr(arg.name, scope) for arg in args[1:]]
            code = join(target, "(", separated(values), ")")
        elif kind == "member":
            code = join("(", self.expr(args[0].name, scope), ").", identifier(args[1]))
        elif kind == "operation":
            operator, *operands = args
            unary = len(operands) == 1
            if (unary and operator not in ("+", "-", "!") or not unary
                    and (len(operands) != 2 or operator not in
                         ("+", "-", "*", "/", "%", "&&", "&", "||", "|", "==", "!=", "<", ">", "<=", ">="))):
                raise fail("Invalid arithmetic/logical operator or operand count")
            values = [self.expr(arg.name, scope) for arg in operands]
            code = join("(", operator, values[0], ")") if unary else join("(", values[0], operator, values[1], ")")
        elif kind in ("annotation", "arrow", "layout", "erased"):
            operands = [self.expr(arg.name, scope, result_atom=kind in ("layout", "erased") and result_atom) for arg in args]
            if kind == "erased":
                code = join("@@", operands[0]) if result_atom else join("(@@", operands[0], ")")
            else:
                operator = {"annotation": ":", "arrow": "->", "layout": "@"}[kind]
                code = join(operands[0], operator, operands[1]) if result_atom else join("(", operands[0], operator, operands[1], ")")
        elif kind == "dependent":
            self.m.owner(symbol, scope)
            binder, target = args
            self.binding(binder.name, symbol, type_scope=scope)
            # A dependent arrow's binder is an annotation, not an ordinary parameter declaration.
            declared = self.expr(self.ref(binder.name, "Req_DeclaredType"), scope)
            name = self.name(binder.name)
            if not name or self.flag(binder.name, "Req_Const"):
                raise fail("Dependent type binders require a non-const name")
            code = join("((", mark(binder.name, name), ":", declared, ")->", self.expr(target.name, symbol), ")")
        elif kind == "record":
            fields = []
            for field in self.m.ordered(symbol, "Req_InitializerField"):
                _, _, name, value = field.arguments
                fields.append(join(identifier(name), ":", self.expr(value.name, scope)))
            code = join(self.expr(args[0].name, scope), "{", separated(fields), "}")
        else:
            raise fail(f"{symbol} ({kind}) is not an expression")
        if result_atom and kind not in ("builtin", "sort", "reference", "call", "layout", "erased"):
            raise fail(f"The Nod backend does not permit {kind} in this result position")
        return mark(symbol, code)

    def body(self, symbol: str, owner: str) -> Code:
        self.m.owner(symbol, owner)
        self.m.definition(symbol)
        self.reached.add(symbol)
        if self.m.role(symbol) != "block":
            raise fail("Bodies require an explicit Req_IsBlock")
        if len(self.active) >= 180 or symbol in self.active:
            raise fail("Cyclic or excessively deep body graph")
        self.active.add(symbol)
        try:
            parts = [self.statement(row.arguments[2].name, symbol) for row in self.m.ordered(symbol, "Req_Item")]
        finally:
            self.active.remove(symbol)
        return mark(symbol, join("{\n", separated(parts, "\n"), "\n}"))

    def statement(self, symbol: str, scope: str) -> Code:
        self.m.owner(symbol, scope)
        row, kind = self.m.definition(symbol), self.m.role(symbol)
        self.reached.add(symbol)
        args = row.arguments[1:]
        public = "public " if self.flag(symbol, "Req_Public") else ""
        if kind == "var":
            binding = self.binding(symbol, scope)
            initializer = self.m.one(symbol, "Req_Initialize")
            code = join(binding, "=", self.expr(initializer[0].name, scope), ";") if initializer else join(binding, ";")
        elif kind == "class":
            name = self.name(symbol)
            target = self.expr(self.ref(symbol, "Req_SortOf"), scope, result_atom=True)
            abstract = self.flag(symbol, "Req_Abstract")
            if abstract:
                if target.text != "Sort(1)":
                    raise fail("Abstract classes require the ordinary Type sort")
                head = "class abstract " + name
            else:
                head = join("class ", name, ":", target)
            fields = [self.statement(child.arguments[2].name, symbol)
                      for child in self.m.ordered(symbol, "Req_Item")]
            code = join(head, "{\n", separated(fields, "\n"), "\n}")
        elif kind == "function":
            path = identifier(self.m.one(symbol, "Req_FunctionPath", True)[0], path=True)
            contract = self.m.one(symbol, "Req_Contract")
            result = self.m.one(symbol, "Req_Result")
            void = self.flag(symbol, "Req_NoResult")
            required, constructor, static = (self.flag(symbol, name) for name in
                                             ("Req_Required", "Req_Constructor", "Req_Static"))
            parameters = self.m.ordered(symbol, "Req_Parameter")
            if contract:
                if parameters or result or void or required or constructor:
                    raise fail("Whole-function contracts cannot also declare parameters/results or constructors")
                head = join("func ", self.expr(contract[0].name, symbol), " ", path)
            else:
                if (result is None) == (not void) or constructor and void or required and constructor:
                    raise fail("A function needs exactly one result contract or NoResult")
                inputs = [self.binding(param.arguments[2].name, symbol) for param in parameters]
                target = self.expr(result[0].name, symbol, result_atom=True) if result else Code("")
                head = join("constructor func " if constructor else "func ", path, "(",
                            separated(inputs), ")", " " if result else "", target)
            code = join("static " if static else "", head, ";" if required else " ",
                        "" if required else self.body(self.ref(symbol, "Req_Body"), symbol))
        elif kind in ("alias", "define"):
            constant = "const " if self.flag(symbol, "Req_Const") else ""
            code = join(constant, "Define " if kind == "define" else "TypeAlias ", self.name(symbol),
                        ":" if kind == "define" else "=", self.expr(args[0].name, scope,
                                                                   result_atom=kind == "define"), ";")
        elif kind in ("assign", "print", "return", "require", "evaluate", "check"):
            values = [self.expr(arg.name, scope) for arg in args]
            if kind == "assign":
                code = join(values[0], "=", values[1], ";")
            elif kind in ("print", "require"):
                code = join(kind, "(", values[0], ");")
            elif kind == "evaluate":
                code = join(values[0], ";")
            else:
                code = join(kind, " ", values[0], ";")
        elif kind in ("if", "while"):
            if len(args) not in ((2, 3) if kind == "if" else (2,)):
                raise fail("Invalid conditional/loop bodies")
            code = join(kind, "(", self.expr(args[0].name, scope), ")", self.body(args[1].name, symbol))
            if len(args) == 3:
                code = join(code, "else ", self.body(args[2].name, symbol))
        elif kind == "match":
            if len(args) < 2:
                raise fail("A match requires at least one case")
            cases = []
            for case_ref in args[1:]:
                case = self.m.definition(case_ref.name)
                self.m.owner(case_ref.name, symbol)
                self.reached.add(case_ref.name)
                if self.m.role(case_ref.name) != "case":
                    raise fail("A match alternative requires Req_Case")
                layout, binder, body = case.arguments[1:]
                self.m.definition(binder.name)
                self.m.owner(binder.name, case_ref.name)
                self.reached.add(binder.name)
                if self.m.role(binder.name) != "var":
                    raise fail("Case bindings require Req_IsVar")
                name = self.name(binder.name)
                target = self.expr(layout.name, scope, result_atom=True)
                identifier(target.text, path=True)
                cases.append(mark(case_ref.name, join("case ", target, " ", mark(binder.name, name), " ",
                                                       self.body(body.name, case_ref.name))))
            code = join("match (", self.expr(args[0].name, scope), "){\n", separated(cases, "\n"), "\n}")
        else:
            raise fail(f"{kind} is not a statement or declaration")
        return mark(symbol, join(public, code))

    def unit(self, symbol: str, owner: str) -> tuple[str, str, Code]:
        self.m.owner(symbol, owner)
        row = self.m.definition(symbol)
        self.reached.add(symbol)
        if self.m.role(symbol) != "unit":
            raise fail("Program children require Req_Unit")
        filename, role, *packages = row.arguments[1:]
        if (not filename or len(filename) > 255 or filename != filename.strip()
                or "\\" in filename or ":" in filename
                or any(ord(char) < 32 or ord(char) == 127 for char in filename)
                or any(part in ("", ".", "..") for part in filename.split("/"))):
            raise fail("Unit filenames must be safe relative paths")
        fragments = []
        for package in packages:
            self.m.owner(package.name, symbol)
            definition = self.m.definition(package.name)
            self.reached.add(package.name)
            if self.m.role(package.name) != "package":
                raise fail("Unit children require Req_IsPackage")
            name = identifier(definition.arguments[1], path=True)
            imports = [Code("import " + identifier(item.arguments[1], path=True) + ";")
                       for item in self.m.all(package.name, "Req_Import")]
            items = [self.statement(item.arguments[2].name, package.name)
                     for item in self.m.ordered(package.name, "Req_Item")]
            fragments.append(mark(package.name, join("package ", name, "{\n",
                                                      separated(imports + items, "\n"), "\n}")))
        return filename, role, mark(symbol, separated(fragments, "\n"))


def build_program(code: Code, model: Model) -> tuple[Program, dict[Node, str], dict[Node, int]]:
    composer = Composer(200000)
    parser = make_parser(composer)
    tokens = list(parser.lex(code.text))
    if len(tokens) > 100000:
        raise fail("Generated backend exceeds 100000 tokens")
    for token in tokens:
        composer.token(token)
    interactive = parser.parse_interactive()
    for token in tokens:
        interactive.feed_token(token)
    syntax = interactive.feed_eof()
    sequence = composer.compose("TokenSequence", tuple(composer.tokens))
    final = composer.compose("Program", (syntax, sequence))
    program = Program(composer.graph.commit(), final, composer.descriptions,
                      tuple(composer.tokens), tuple(composer.occurrences))
    spans = {entry["node"]: (entry["start"], entry["end"]) for entry in program.occurrences}
    marks = sorted(code.marks, key=lambda mark: mark[1] - mark[0])
    symbols, rows = {}, {}
    for node in program.graph.node_order[1:]:
        info = program.description(node)
        if not info.token:
            children = [spans[child.number] for child in info.children if child.number in spans]
            if children:
                spans[node.number] = (min(value[0] for value in children), max(value[1] for value in children))
        span = spans.get(node.number)
        symbol = next((symbol for start, end, symbol in marks
                       if span and start <= span[0] and span[1] <= end), code.marks[-1][2])
        symbols[node] = symbol
        rows[node] = model.definitions[symbol].id
    return program, symbols, rows


@lru_cache(maxsize=8)
def trusted_code(package: str, source: str) -> str:
    from .semantic_x import translate
    model = Model(translate(source)["text"])
    emitter = Emitter(model)
    program = model.definition(model.goal)
    return emitter.unit(program.arguments[1].name, model.goal)[2].text


def decode(text: str):
    try:
        return _decode(text)
    except XError as error:
        raise LanguageError(error.stage, error.message, error.line, error.column) from error


def _decode(text: str):
    model = Model(text)
    emitter = Emitter(model)
    program_row = model.definition(model.goal)
    emitter.reached.add(model.goal)
    model.one(model.goal, "Req_CheckProgram", True)
    unit_refs = program_row.arguments[1:]
    if not 1 <= len(unit_refs) <= 40 or len({unit.name for unit in unit_refs}) != len(unit_refs):
        raise fail("A program needs one to forty distinct compilation units")
    units, filenames = [], set()
    for unit in unit_refs:
        filename, role, code = emitter.unit(unit.name, model.goal)
        if filename in filenames:
            raise fail("Duplicate compilation-unit filename")
        filenames.add(filename)
        if role.startswith("library:"):
            package = role.removeprefix("library:")
            source = standard.source(package)
            if source is None or filename != package + ".nod" or code.text != trusted_code(package, source):
                raise fail("Library authority requires the installed library's normalized semantic graph")
        elif role != "user":
            raise fail("Unknown compilation-unit authority")
        try:
            backend, symbols, rows = build_program(code, model)
        except UnexpectedInput as error:
            raise fail(f"Semantic relations cannot be represented by this Nod backend: {error.get_context(code.text, span=30)}") from error
        units.append(Unit(filename, role, backend, symbols, rows))
    if not any(unit.name == "main.nod" and unit.role == "user" for unit in units):
        raise fail("A user compilation unit named main.nod is required")
    if emitter.reached != set(model.definitions):
        raise fail("Orphan semantic nodes are not part of this program")
    unused = [row for row in model.records if row.id not in model.consumed]
    if unused:
        raise fail(f"Unused or contradictory semantic relation {unused[0].name}", unused[0].line)
    info = {}
    for row in model.records:
        focus = row.arguments[0].name
        if row.name in ("Req_Initialize", "Req_DeclaredType", "Req_Result", "Req_Body", "Req_SortOf", "Req_InContext"):
            focus = row.arguments[1].name
        elif row.name in ("Req_Item", "Req_Parameter"):
            focus = row.arguments[2].name
        elif row.name == "Req_IsVar":
            owner = model.owners.get(focus)
            if owner and model.role(owner) == "function":
                focus = owner
        info[row.id] = {"focus": focus, "role": model.role(row.arguments[0].name),
                        "schemaChecked": True, "line": row.line}
    for unit in units:
        unit.relation_info = info
    units.sort(key=lambda unit: (unit.name != "main.nod", unit.role != "user", unit.name))
    return units, model.records, model.goal
