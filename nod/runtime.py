"""Checked nominal classes, explicit package visibility, and managed runtime values."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from node import Node
from .language import Composer, LanguageError, MAX_NODES, MAX_SOURCE, MAX_STEPS, MAX_STRING, Program, export_program, parse
from .type_terms import DataType, Static, format_static, references, replace_static, replace_type, type_references
from . import standard


BUILTINS = frozenset({"Int", "Bool", "Float", "String"})
NUMBERS = frozenset({"Int", "Float"})
TYPE_NAMES = BUILTINS | {"Type", "Prop", "SortU"}


@dataclass
class Module:
    package: str
    program: Program
    imports: set[str]
    declarations: dict[str, Declaration] = field(default_factory=dict)
    types: dict[Node, DataType] = field(default_factory=dict)
    bindings: dict[Node, Node] = field(default_factory=dict)
    annotations: dict[Node, dict[str, object]] = field(default_factory=dict)
    files: list[str] = field(default_factory=list)


@dataclass
class Declaration:
    name: str
    module: Module
    node: Node
    public: bool
    kind: str
    type: DataType | None = None


@dataclass
class ClassSpec(Declaration):
    fields: dict[str, tuple[DataType, bool, Node]] = field(default_factory=dict)
    aliases: dict[str, tuple[DataType, bool, Node]] = field(default_factory=dict)
    const_fields: set[str] = field(default_factory=set)
    symbols: dict[str, Static] = field(default_factory=dict)
    constructors: list[Function] = field(default_factory=list)
    level: int = 1
    dependent: bool = False
    target: DataType | None = None
    target_source: Node | None = None
    resolved: bool = False
    resolving: bool = False
    synthetic: bool = False
    abstract: bool = False
    requirements: dict[str, Function] = field(default_factory=dict)
    result_contract: DataType | None = None
    family_evidence: str | None = None
    family_schema: str | None = None
    family_receiver: str | None = None
    family_cases: dict[str, str] = field(default_factory=dict)
    family_case: str | None = None


@dataclass
class Function(Declaration):
    parameters: tuple[tuple[str, DataType, Node], ...] = ()
    body: Node | None = None
    receiver: ClassSpec | None = None
    constructor: ClassSpec | None = None
    owner: ClassSpec | None = None
    static: bool = False
    symbols: tuple[Static, ...] = ()
    static_body: Static | None = None
    resolving: bool = False
    checked: bool = False
    checking: bool = False
    field_values: dict[str, Static] = field(default_factory=dict)
    generator: bool = False
    schema_parameters: set[Static] = field(default_factory=set)
    contract: bool = False
    required: bool = False
    schema_bindings: dict[Static, Static] = field(default_factory=dict)

    def call_name(self) -> str:
        name = self.name
        owner = self.receiver or self.constructor or self.owner
        if owner is not None:
            name = (f"{owner.family_schema}.{owner.family_case}" if owner.family_case is not None
                    else owner.name + ("." + name if name else ""))
        return (self.module.package + "." if self.module.package and self.module.package != "main" else "") + name

    def signature(self) -> DataType:
        result = self.type
        if not self.parameters:
            return DataType("Function0", codomain=result)
        for (_, kind, _), symbol in reversed(tuple(zip(self.parameters, self.symbols))):
            result = DataType("Pi", domain=kind, codomain=result, binder=symbol)
        return result


@dataclass(eq=False)
class Instance:
    type: DataType
    fields: dict[str, Value]
    nil: bool = False
    constructing: bool = False
    layout: ClassSpec | None = None
    derivation: tuple[Function, Module, Node, tuple[Value, ...]] | None = None


@dataclass(frozen=True)
class Proposition:
    schema: ClassSpec
    fields: tuple[tuple[str, Static], ...]
    source: Node
    module: Module


@dataclass(eq=False)
class FunctionValue:
    function: Function
    receiver: Instance | None = None
    bound: tuple[Value, ...] = ()


Value = int | bool | float | str | Instance | DataType | FunctionValue | None


@dataclass(frozen=True)
class Access:
    name: str
    declaration: Declaration | None
    fields: tuple[str, ...] = ()


class Return(Exception):
    def __init__(self, value: Value) -> None:
        self.value = value


def descendant(child: str, parent: str) -> bool:
    return child == parent or bool(parent) and child.startswith(parent + ".")


class World:
    @classmethod
    def from_programs(cls, programs: dict[str, Program], *,
                      standard_provider: Callable[[str], Program | None] | None = None) -> World:
        """Check/execute compiled descriptions without invoking the source parser."""
        if not isinstance(programs, dict) or "main.nod" not in programs or any(
            not isinstance(name, str) or not isinstance(program, Program) for name, program in programs.items()
        ):
            raise LanguageError("input", "Compiled programs must include main.nod and map filenames to Program values")
        additional = {name: program for name, program in programs.items() if name != "main.nod"}
        return cls(programs["main.nod"], {}, _programs=additional, _standard_provider=standard_provider)

    def __init__(self, entry: Program, sources: dict[str, str], *,
                 _programs: dict[str, Program] | None = None,
                 _standard_provider: Callable[[str], Program | None] | None = None) -> None:
        if not isinstance(sources, dict) or any(
            not isinstance(key, str) or not isinstance(value, str) for key, value in sources.items()
        ):
            raise LanguageError("input", "sources must map filenames to source strings")
        if _programs is not None and sources:
            raise LanguageError("input", "Compiled programs and source strings cannot be mixed")
        inputs = sources if _programs is None else _programs
        if len(inputs) > 32 or sum(len(source) for source in sources.values()) > MAX_SOURCE * 4:
            raise LanguageError("limit", "At most 32 additional sources and 128000 source characters")
        if any(not key or len(key) > 255 or key != key.strip() or "\\" in key or ":" in key
               or any(ord(character) < 32 or ord(character) == 127 for character in key)
               or any(part in ("", ".", "..") for part in key.split("/")) or key == "main.nod"
               for key in inputs):
            raise LanguageError("input", "Source filenames must be safe relative paths other than reserved main.nod")
        self.modules: dict[str, Module] = {}
        self.composer = Composer(MAX_NODES * (len(inputs) + 2))
        self.file_programs: dict[str, Program] = {}
        self.main_blocks: list[tuple[str, Node]] = []
        self.entry = self.add_source(entry, "main.nod")
        for filename in sorted(inputs):
            if _programs is not None:
                program = _programs[filename]
            else:
                try:
                    program = parse(sources[filename])
                except LanguageError as error:
                    error.file = filename
                    raise
            self.add_source(program, filename)
        pending = list(self.modules.values())
        for module in pending:
            for package in sorted(module.imports):
                if package not in self.modules:
                    if _programs is not None:
                        program = _standard_provider(package) if _standard_provider is not None else None
                    else:
                        source = standard.source(package)
                        program = parse(source) if source is not None else None
                    if program is not None:
                        blocks = program.top()
                        if (len(blocks) != 1 or program.description(blocks[0]).kind != "package_block"
                                or program.path(program.description(blocks[0]).children[0]) != package):
                            raise LanguageError("package", f"Standard source must declare exact package '{package}'")
                        if f"{package}.nod" in self.file_programs:
                            raise LanguageError("input", f"Filename '{package}.nod' is reserved for the imported standard source")
                        self.add_source(program, f"{package}.nod", trusted=True)
                        pending.append(self.modules[package])
        if "main" in self.modules:
            self.entry = self.modules["main"]
        if self.entry is None and self.modules:
            self.entry = next(iter(self.modules.values()))
        if self.entry is None:
            self.entry = self.add_module(Program(self.composer.graph.commit(), self.composer.graph.root,
                                                self.composer.descriptions, (), scoped_top=()), "main")
        for module in self.modules.values():
            final = self.composer.compose("Package", module.program.top())
            module.program = replace(module.program, final=final)
        final = self.composer.compose("Sources", tuple(program.final for program in self.file_programs.values()))
        snapshot = self.composer.graph.commit()
        self.program = Program(snapshot, final, self.composer.descriptions,
                               tuple(node for program in self.file_programs.values() for node in program.tokens),
                               tuple(entry for program in self.file_programs.values() for entry in program.occurrences),
                               reachable_only=True)
        for module in self.modules.values():
            module.program = replace(module.program, graph=snapshot, descriptions=self.composer.descriptions)
        for filename, program in self.file_programs.items():
            self.file_programs[filename] = replace(program, graph=snapshot, descriptions=self.composer.descriptions)
        self.initialization_order: list[tuple[Module, Declaration]] = []
        self.execution_order: list[dict[str, object]] = []
        self.classes: dict[DataType, ClassSpec] = {}
        self.functions: list[Function] = []
        self.methods: dict[tuple[DataType, str], Function] = {}
        self.class_functions: dict[tuple[DataType, str], Function] = {}
        self.constructor_functions: dict[tuple[DataType, str], Function] = {}
        self.access: dict[tuple[str, Node], Access] = {}
        self.calls: dict[tuple[str, Node], Function | str] = {}
        self.family_receivers: dict[tuple[str, Node], Node | str] = {}
        self.family_receiver_terms: dict[tuple[str, Node], Static] = {}
        self.literals: dict[tuple[str, Node], ClassSpec] = {}
        self.cases: dict[tuple[str, Node], ClassSpec] = {}
        self.literal_defaults: dict[tuple[str, Node], dict[str, DataType]] = {}
        self.globals: dict[tuple[str, str], Value] = {}
        self.nil_objects: dict[DataType, Instance] = {}
        self.const_nodes: set[tuple[str, Node]] = set()
        self.alias_nodes: set[tuple[str, Node]] = set()
        self.parameter_nodes: set[tuple[str, Node]] = set()
        self.static_values: dict[Static, Static] = {}
        self.symbol_types: dict[Static, DataType] = {}
        self.type_values: dict[tuple[str, Node], DataType] = {}
        self.type_access: dict[tuple[str, Node], Declaration] = {}
        self.function_values: dict[tuple[str, Node], Function] = {}
        self.static_functions: dict[Static, Function] = {}
        self.active_constructor: Function | None = None
        self.initialized: dict[str, Static] = {}
        self.active_function: Function | None = None
        self.type_steps = 0
        self.proof_functions: dict[tuple[str, Node], Function] = {}
        self.resolving_variables: set[tuple[str, Node]] = set()
        self.variable_type_stack: list[Declaration] = []
        self.static_stack: list[Declaration] = []
        self.interface_reads: list[set[Static]] = []
        self.runtime_bindings: list[dict[Static, Value]] = [{}]
        self.propositions: dict[DataType, Proposition] = {}
        self.generated_calls: dict[tuple[str, Node], DataType] = {}
        self.static_initializing: set[tuple[str, Node]] = set()
        self.declarations_registered = False
        self.output: list[str] = []
        self.steps = 0
        self.depth = 0

    def add_source(self, program: Program, filename: str, *, trusted=False) -> Module | None:
        mapping = {program.graph.root: self.composer.graph.root}
        for original in program.graph.node_order:
            if original is program.graph.root:
                continue
            count = program.graph.get_output_count(original)
            node = self.composer.graph.create_node(count, value=original.value)
            for slot in range(count):
                self.composer.graph.edit_link(node, slot, mapping[program.graph.get_output(original, slot)])
            info = program.description(original)
            self.composer.descriptions[node] = replace(
                info, children=tuple(mapping[child] for child in info.children), file=filename,
            )
            mapping[original] = node
        token_numbers = {node.number: mapping[node] for node in program.tokens}
        program = Program(
            self.composer.graph.commit(), mapping[program.final], self.composer.descriptions,
            tuple(mapping[node] for node in program.tokens),
            tuple({**entry, "node": token_numbers[entry["node"]].number,
                   "file": filename} for entry in program.occurrences),
            reachable_only=True,
        )
        self.file_programs[filename] = program
        blocks = [node for node in program.top() if program.description(node).kind == "package_block"]
        packages = [program.path(program.description(block).children[0]) for block in blocks]
        current, ordinal, depth = None, 0, 0
        for token in program.tokens:
            if current is None:
                current = packages[ordinal]
                ordinal += 1
            self.composer.descriptions[token] = replace(program.description(token), package=current)
            spelling = program.text(token)
            if spelling == "{":
                depth += 1
            elif spelling == "}":
                depth -= 1
                if depth == 0:
                    current = None
        result = None
        for block in blocks:
            path, *children = program.description(block).children
            package = program.path(path)
            pending = [block]
            while pending:
                node = pending.pop()
                info = program.description(node)
                self.composer.descriptions[node] = replace(info, package=package)
                pending.extend(info.children)
            if package == "main" and not trusted:
                self.main_blocks.append((filename, block))
            module = self.add_module(replace(program, final=block, scoped_top=tuple(children)), package, trusted=trusted)
            result = result or module
        return result

    def add_module(self, program: Program, package: str = "", *, trusted=False) -> Module:
        imports = set()
        for node in program.top():
            info = program.description(node)
            if info.kind == "import_decl":
                name = program.path(info.children[0])
                if name in imports:
                    raise program.fail("package", node, f"Duplicate import '{name}'")
                imports.add(name)
        if standard.protected(package) and not trusted:
            raise program.fail("package", program.final, f"Protected standard package '{package}' cannot be supplied by user source")
        filename = program.description(program.final).file
        if package in self.modules:
            module = self.modules[package]
            module.imports.update(imports)
            module.program = replace(module.program, scoped_top=module.program.top() + program.top(),
                                     tokens=tuple(dict.fromkeys(module.program.tokens + program.tokens)),
                                     occurrences=tuple({entry["node"]: entry for entry in
                                                        module.program.occurrences + program.occurrences}.values()))
            if filename not in module.files:
                module.files.append(filename)
            return module
        module = Module(package, program, imports)
        if filename is not None:
            module.files.append(filename)
        self.modules[package] = module
        return module

    def fail(self, module: Module, node: Node, message: str) -> LanguageError:
        return module.program.fail("type", node, f"{module.package + ': ' if module.package else ''}{message}")

    def visible(self, caller: Module, declaration: Declaration) -> bool:
        return descendant(caller.package, declaration.module.package) or (
            declaration.public and declaration.module.package in caller.imports
        )

    def parents(self, module: Module) -> list[str]:
        components = module.package.split(".")
        return [".".join(components[:n]) for n in range(len(components) - 1, 0, -1)]

    def resolve(self, module: Module, spelling: str, node: Node) -> Declaration:
        if "." in spelling:
            package, name = spelling.rsplit(".", 1)
            target = self.modules.get(package)
            declaration = target.declarations.get(name) if target else None
            if declaration is None:
                owner = self.resolve(module, package, node)
                if isinstance(owner, ClassSpec):
                    if name in owner.family_cases:
                        declaration = owner.module.declarations[owner.family_cases[name]]
                    else:
                        declaration = self.class_functions.get((owner.type, name))
                elif owner.kind == "variable":
                    view = self.variable_type(owner)
                    schema = self.layout_class(view)
                    if schema is not None and view.name == "Sort" and name in schema.family_cases:
                        declaration = schema.module.declarations[schema.family_cases[name]]
            if declaration is None or not self.visible(module, declaration):
                raise self.fail(module, node, f"Inaccessible or unknown declaration '{spelling}' (import its exact package)")
            return declaration
        for package in [module.package, *self.parents(module)]:
            target = self.modules.get(package)
            if target and spelling in target.declarations:
                return target.declarations[spelling]
        candidates = [
            self.modules[package].declarations[spelling] for package in sorted(module.imports)
            if spelling in self.modules[package].declarations
            and self.modules[package].declarations[spelling].public
        ]
        if len(candidates) != 1:
            reason = "Ambiguous" if candidates else "Unknown or private"
            raise self.fail(module, node, f"{reason} name '{spelling}'")
        return candidates[0]

    def type_of(self, module: Module, node: Node) -> DataType:
        return self.elaborate_type(module, node, [])

    def variable_type(self, declaration: Declaration) -> DataType:
        if declaration.type is not None:
            return declaration.type
        key = declaration.module.package, declaration.node
        if key in self.resolving_variables:
            raise self.fail(declaration.module, declaration.node,
                            "Cyclic dependency in a variable's declared type: " +
                            self.declaration_cycle(self.variable_type_stack, declaration))
        self.resolving_variables.add(key)
        self.variable_type_stack.append(declaration)
        try:
            declaration.type = self.type_of(
                declaration.module, declaration.module.program.description(declaration.node).children[0],
            )
            self.symbol_types[self.symbol(declaration.module, declaration.node, declaration.name)] = declaration.type
            return declaration.type
        finally:
            self.resolving_variables.remove(key)
            self.variable_type_stack.pop()

    def declaration_cycle(self, stack: list[Declaration], repeated: Declaration) -> str:
        start = next((index for index, declaration in enumerate(stack) if declaration is repeated), 0)
        return " -> ".join(
            f"{declaration.module.package}.{declaration.name} ({declaration.module.program.description(declaration.node).file})"
            for declaration in [*stack[start:], repeated]
        )

    def static_declaration(self, declaration: Declaration) -> None:
        """Resolve a const type description privately, never execute runtime code."""
        key = declaration.module.package, declaration.node
        symbol = self.symbol(declaration.module, declaration.node, declaration.name)
        if symbol in self.static_values:
            return
        if declaration.kind == "alias":
            if key in self.static_initializing:
                raise self.fail(declaration.module, declaration.node, "Cyclic TypeAlias declaration: " +
                                self.declaration_cycle(self.static_stack, declaration))
            self.static_initializing.add(key)
            self.static_stack.append(declaration)
            try:
                definition = declaration.module.program.description(declaration.node).children[1]
                value = self.elaborate_type(declaration.module, definition, [])
                level = self.universe_of(declaration.module, definition, value)
                declaration.type = DataType("Sort", level=level)
                self.symbol_types[symbol] = declaration.type
                self.static_values[symbol] = Static("type", value)
                if declaration.public:
                    self.check_public_source(declaration.module, definition)
                    self.check_public_type(declaration.module, definition, value)
            finally:
                self.static_initializing.remove(key)
                self.static_stack.pop()
            return
        if key not in self.const_nodes:
            raise self.fail(declaration.module, declaration.node, "A proposition/type used in a declaration must be const")
        if key in self.static_initializing:
            raise self.fail(declaration.module, declaration.node, "Cyclic construction of a type/proposition description: " +
                            self.declaration_cycle(self.static_stack, declaration))
        declared = self.variable_type(declaration)
        if declared.name not in ("Sort", "SortU") and not self.value_semantics(declared):
            return
        args = declaration.module.program.description(declaration.node).children
        if len(args) != 3:
            raise self.fail(declaration.module, declaration.node, "A type/proposition declaration requires an initializer")
        self.static_initializing.add(key)
        self.static_stack.append(declaration)
        try:
            self.expression(declaration.module, args[2], [], declared)
            self.static_values[symbol] = self.static_value(declaration.module, args[2], [])
        finally:
            self.static_initializing.remove(key)
            self.static_stack.pop()

    def record_interface_read(self, term: Static) -> None:
        for collector in self.interface_reads:
            collector.update(references(term))

    def interface_type(self, module: Module, node: Node, scope, forbidden: set[Static]) -> DataType:
        observed: set[Static] = set()
        self.interface_reads.append(observed)
        try:
            result = self.elaborate_type(module, node, [scope])
        finally:
            self.interface_reads.pop()
        forbidden = forbidden | set().union(*(set(class_spec.symbols.values()) for class_spec in self.classes.values()))
        if (observed | type_references(result)) & forbidden or self.dependent_arrow(result):
            raise self.fail(module, node, "Function interfaces must be non-dependent; put this relationship in a class")
        return result

    def dependent_arrow(self, kind: DataType) -> bool:
        if kind.domain is None:
            return False
        return (
            kind.binder is not None and kind.binder in type_references(kind.codomain)
            or self.dependent_arrow(kind.domain) or self.dependent_arrow(kind.codomain)
        )

    def type_tick(self, module: Module, node: Node) -> None:
        self.type_steps += 1
        if self.type_steps > 30_000:
            raise self.fail(module, node, "Type-level checking exceeded its work budget")

    def symbol(self, module: Module, node: Node, name: str) -> Static:
        return Static("ref", (module.package, node, name))

    def function_symbol(self, function: Function) -> Static:
        symbol = Static("function", (function.module.package, function.node, function.name))
        self.static_functions[symbol] = function
        return symbol

    def native_type(self, name: str) -> DataType | None:
        if name in BUILTINS or name == "SortU":
            return DataType(name)
        if name == "Prop":
            return DataType("Sort", level=0)
        if name == "Type":
            return DataType("Sort", level=1)
        return None

    def sort_level(self, module: Module, node: Node, token: Node) -> int:
        raw = module.program.text(token)
        if len(raw) > 256:
            raise self.fail(module, node, "Sort level is too large")
        return int(raw)

    def semantic(self, kind: DataType) -> DataType:
        return replace(kind, layout=None, erased=False)

    def layout_class(self, kind: DataType) -> ClassSpec | None:
        if kind.erased:
            return None
        layout = kind.layout or self.semantic(kind)
        spec = self.classes.get(layout)
        return spec if spec is not None and spec.kind != "semantic type" and not spec.synthetic else None

    def declaration_node(self, module: Module, node: Node) -> tuple[Node, bool]:
        constant = False
        while module.program.description(node).kind == "const_declaration":
            constant = True
            node = module.program.description(node).children[0]
        return node, constant

    def normalize_static(self, module: Module, node: Node, term: Static, active=None) -> Static:
        self.type_tick(module, node)
        if active is None:
            active = set()
        if term in active:
            raise self.fail(module, node, "Cyclic type-level definition")
        if term.kind == "ref" and term not in self.static_values and self.declarations_registered:
            package, source, _ = term.value
            target = self.modules.get(package)
            declaration = next(
                (item for item in target.declarations.values() if item.node is source),
                None,
            ) if target is not None else None
            if declaration is not None:
                declared = self.variable_type(declaration)
                if declared.name in ("Sort", "SortU") or self.value_semantics(declared):
                    self.static_declaration(declaration)
        if term in self.static_values:
            return self.normalize_static(module, node, self.static_values[term], active | {term})
        if term.kind == "type":
            return Static("type", self.normalize_type(module, node, term.value))
        if term.kind == "field":
            owner = self.normalize_static(module, node, term.children[0], active)
            if owner.kind == "type" and owner.value.name == "$generated":
                proposition = self.propositions[owner.value]
                field = next((value for name, value in proposition.fields if name == term.value), None)
                if field is None:
                    raise self.fail(module, node, f"Unknown proposition metadata field '{term.value}'")
                return self.normalize_static(module, node, field, active)
            if owner.kind in ("record", "value-record"):
                for field_value in owner.children:
                    if field_value.value == term.value:
                        return self.normalize_static(module, node, field_value.children[0], active)
            return Static("field", term.value, (owner,))
        if term.kind == "function":
            function = self.static_functions[term]
            self.resolve_signature(function)
            if function.static_body is not None:
                self.check_function(function)
                return self.normalize_static(
                    module, node, Static("lambda", function.symbols, (function.static_body,)), active | {term},
                )
            return term
        children = tuple(self.normalize_static(module, node, child, active) for child in term.children)
        if term.kind == "call" and children[0].kind == "function":
            raise self.fail(module, node, "Type-level calls require a pure single-return type function")
        if term.kind == "call" and children[0].kind == "lambda":
            parameters = children[0].value
            arguments = children[1:]
            body = replace_static(children[0].children[0], dict(zip(parameters, arguments)))
            if len(arguments) < len(parameters):
                return Static("lambda", parameters[len(arguments):], (body,))
            if len(arguments) > len(parameters):
                body = Static("call", children=(body, *arguments[len(parameters):]))
            return self.normalize_static(module, node, body, active | {term, term.children[0]})
        if term.kind == "operator" and all(child.kind == "literal" for child in children):
            values = [child.value for child in children]
            operations = {
                "+": lambda: values[0] + values[1], "-": lambda: values[0] - values[1],
                "*": lambda: values[0] * values[1], "!": lambda: not values[0],
                "neg": lambda: -values[0], "pos": lambda: +values[0],
            }
            if term.value in operations:
                result = operations[term.value]()
                if isinstance(result, int) and result.bit_length() > 100_000:
                    raise self.fail(module, node, "Type-level integer resource budget exceeded")
                if isinstance(result, str) and len(result) > MAX_STRING:
                    raise self.fail(module, node, f"Type-level String exceeds {MAX_STRING} characters")
                return Static("literal", result)
        return Static(term.kind, term.value, children)

    def normalize_type(self, module: Module, node: Node, kind: DataType) -> DataType:
        self.type_tick(module, node)
        if kind.name in BUILTINS and not kind.nominal and not kind.package and kind.layout is None:
            return self.semantic(kind)
        if kind.layout is not None or kind.erased:
            normalized = self.normalize_type(module, node, self.semantic(kind))
            return replace(normalized, layout=kind.layout, erased=kind.erased)
        if kind.domain is not None:
            return DataType(
                "Pi", domain=self.normalize_type(module, node, kind.domain),
                codomain=self.normalize_type(module, node, kind.codomain), binder=kind.binder,
            )
        if kind.name == "$type":
            term = self.normalize_static(module, node, kind.term)
            if term.kind == "type":
                return term.value
            declared = self.static_reference_type(term)
            level = declared.level if declared is not None and declared.name == "Sort" else kind.level
            return DataType("$type", term=term, level=level)
        if kind.name == "$generated":
            fields = tuple((child.value, self.normalize_static(module, node, child.children[0]))
                           for child in kind.term.children)
            if kind in self.propositions and all(value == child.children[0]
                                                for (_, value), child in zip(fields, kind.term.children)):
                return self.classes[kind].type
            schema = next(spec for spec in self.classes.values()
                          if not spec.synthetic and spec.node == kind.term.value[1]
                          and spec.module.package == kind.term.value[0])
            return self.intern_proposition(module, node, schema, fields)
        return kind

    def value_semantics(self, kind: DataType, active=None) -> bool:
        """Only immutable layouts of a declared algebraic semantic type are values."""
        kind = self.semantic(kind)
        if kind.name in BUILTINS and not kind.nominal:
            return True
        spec = self.classes.get(kind)
        if spec is None or spec.kind != "semantic type" or spec.level == 0:
            return False
        active = set() if active is None else active
        if kind in active:
            return True
        for fn in self.functions:
            if (fn.constructor is not None and fn.module is spec.module
                    and fn.type is None and not fn.resolving):
                self.resolve_signature(fn)
        builders = [fn for fn in self.functions if fn.constructor is not None
                    and fn.type is not None and self.semantic(fn.type) == kind]
        return bool(builders) and all(
            fn.constructor.const_fields == set(fn.constructor.fields)
            and all(self.value_semantics(field_type, active | {kind})
                    for field_type, _, _ in fn.constructor.fields.values())
            for fn in builders
        )

    def same_type(self, module: Module, node: Node, actual: DataType, expected: DataType) -> bool:
        actual, expected = self.normalize_type(module, node, actual), self.normalize_type(module, node, expected)
        if actual.layout == self.semantic(actual):
            actual = replace(actual, layout=None)
        if expected.layout == self.semantic(expected):
            expected = replace(expected, layout=None)
        if not actual.nominal and actual.name not in ("$type",) and actual.layout is None:
            actual = replace(actual, erased=False)
        if not expected.nominal and expected.name not in ("$type",) and expected.layout is None:
            expected = replace(expected, erased=False)
        if actual.layout != expected.layout or actual.erased != expected.erased:
            return False
        if actual == expected:
            return True
        if actual.name == "$type" and expected.name == "$type" and actual.term == expected.term:
            # Universe-bound metadata is not a second identity for the same expression.
            return True
        if actual.name == "$generated" and expected.name == "$generated":
            return self.same_static(module, node, actual.term, expected.term)
        if actual.domain is not None and expected.domain is not None:
            if not self.same_type(module, node, actual.domain, expected.domain):
                return False
            substitutions = {}
            if actual.binder is not None and expected.binder is not None:
                substitutions[expected.binder] = actual.binder
            return self.same_type(module, node, actual.codomain, replace_type(expected.codomain, substitutions))
        return False

    def same_static(self, module: Module, node: Node, left: Static, right: Static) -> bool:
        self.type_tick(module, node)
        left, right = self.normalize_static(module, node, left), self.normalize_static(module, node, right)
        if left == right:
            return True
        if left.kind != right.kind or len(left.children) != len(right.children):
            return False
        if left.kind == "type":
            return self.same_type(module, node, left.value, right.value)
        if left.kind == "lambda":
            if len(left.value) != len(right.value):
                return False
            replacements = dict(zip(right.value, left.value))
            return all(
                self.same_static(module, node, a, replace_static(b, replacements))
                for a, b in zip(left.children, right.children)
            )
        if left.value != right.value:
            return False
        return all(self.same_static(module, node, a, b) for a, b in zip(left.children, right.children))

    def fits(self, module: Module, node: Node, actual: DataType, expected: DataType) -> bool:
        actual, expected = self.normalize_type(module, node, actual), self.normalize_type(module, node, expected)
        contract = self.classes.get(self.semantic(expected))
        if contract is not None and contract.abstract:
            implementation = self.layout_class(actual) or self.classes.get(self.semantic(actual))
            if implementation is None or actual.name in ("Sort", "SortU") or self.proof_type(module, node, actual):
                raise self.fail(module, node, f"Abstract contract {contract.type} requires an ordinary object")
            if implementation.synthetic:
                if not contract.requirements and implementation.kind == "semantic type":
                    return True
                raise self.fail(module, node, f"Missing known instance methods for {contract.type}")
            if (contract.requirements and not implementation.abstract
                    and self.semantic(actual) != implementation.type):
                raise self.fail(module, node, "Structural methods require the concrete class's own semantic type, not a construction-layout cast")
            pair = implementation.type, contract.type
            active = getattr(self, "structural_pairs", set())
            if pair in active:
                return True
            self.structural_pairs = active | {pair}
            try:
                for name, required in contract.requirements.items():
                    method = (implementation.requirements.get(name) if implementation.abstract
                              else self.methods.get((implementation.type, name)))
                    if method is None or not self.visible(module, method):
                        raise self.fail(module, node, f"Missing accessible method '{name}' for {contract.type}")
                    if required.public and not method.public:
                        raise self.fail(module, node, f"Missing public method '{name}' for {contract.type}")
                    self.resolve_signature(method)
                    try:
                        compatible = self.fits(module, node, method.signature(), required.signature())
                    except LanguageError as error:
                        raise self.fail(module, node, f"Incompatible method '{name}' for {contract.type}: {error.message}") from error
                    if not compatible:
                        raise self.fail(module, node, f"Incompatible method '{name}' for {contract.type}")
                return True
            finally:
                self.structural_pairs = active
        if expected.erased:
            if actual.domain is not None and expected.domain is not None:
                return self.fits(module, node, self.semantic(actual), self.semantic(expected))
            return self.same_type(module, node, self.semantic(actual), self.semantic(expected))
        if expected.layout is not None:
            actual_layout = self.layout_class(actual)
            return (
                actual_layout is not None and actual_layout.type == expected.layout
                and self.same_type(module, node, self.semantic(actual), self.semantic(expected))
            )
        expected_layout = self.layout_class(expected)
        if expected_layout is not None:
            actual_layout = self.layout_class(actual)
            return (
                actual_layout is not None and actual_layout.type == expected_layout.type
                and self.same_type(module, node, self.semantic(actual), self.semantic(expected))
            )
        if expected.name == "SortU" and actual.name in ("Sort", "SortU"):
            return True
        if actual.domain is not None and expected.domain is not None:
            if not self.fits(module, node, expected.domain, actual.domain):
                return False
            substitutions = {expected.binder: actual.binder} if (
                actual.binder is not None and expected.binder is not None
            ) else {}
            return self.fits(module, node, actual.codomain, replace_type(expected.codomain, substitutions))
        if actual.name == expected.name == "Function0":
            return self.fits(module, node, actual.codomain, expected.codomain)
        return self.same_type(module, node, self.semantic(actual), self.semantic(expected))

    def universe_of(self, module: Module, node: Node, kind: DataType) -> int | None:
        kind = self.semantic(self.normalize_type(module, node, kind))
        if kind.name == "Sort":
            return kind.level + 1
        if kind.name == "SortU":
            return None
        if kind.nominal:
            return self.classes[kind].level
        if kind.domain is not None:
            domain = self.universe_of(module, node, kind.domain)
            codomain = self.universe_of(module, node, kind.codomain)
            return 0 if codomain == 0 else None if domain is None or codomain is None else max(domain, codomain)
        if kind.name == "$type":
            return kind.level
        if kind.name in BUILTINS or kind.name == "Void":
            return 1
        raise self.fail(module, node, f"Not a valid type: {kind}")

    def proof_type(self, module: Module, node: Node, kind: DataType) -> bool:
        kind = self.semantic(self.normalize_type(module, node, kind))
        if kind.domain is not None or kind.name == "Function0":
            return self.proof_type(module, node, kind.codomain)
        return (kind.nominal and self.classes[kind].level == 0) or (kind.name == "$type" and kind.level == 0)

    def elaborate_type(self, module: Module, node: Node, scopes) -> DataType:
        p = module.program
        node = p.type_node(node)
        args, kind = p.description(node).children, p.description(node).kind
        if kind in ("layout_type", "erased_type"):
            semantic = self.elaborate_type(module, args[-1], scopes)
            if kind == "erased_type":
                return self.normalize_type(module, node, replace(self.semantic(semantic), erased=True))
            semantic_class = self.classes.get(self.semantic(semantic))
            if semantic_class is not None and semantic_class.abstract:
                raise self.fail(module, node, "Abstract method contracts use plain or @@ views, not @ layout claims")
            if semantic.layout is not None or semantic.erased:
                raise self.fail(module, node, "A layout pair requires one semantic type, not nested @ views")
            left = p.type_node(args[0])
            spelling = self.path_expression(module, left)
            spec = None
            if spelling is not None and "." in spelling and any(
                spelling.split(".")[0] in scope for scope in scopes
            ):
                prefix, case = spelling.rsplit(".", 1)
                schema = self.layout_class(self.path_type(module, prefix, left, scopes))
                if schema is not None and case in schema.family_cases:
                    spec = schema.module.declarations[schema.family_cases[case]]
            elif spelling is not None:
                spec = self.resolve(module, spelling, left)
            if not isinstance(spec, ClassSpec) or spec.synthetic or spec.abstract:
                raise self.fail(module, node, "The left side of @ must name a construction class")
            self.resolve_class(spec)
            if spec.family_case is not None:
                self.check_family_case(module, node, spec, self.semantic(semantic), spelling, scopes)
            if spec.family_cases and not spec.synthetic and self.semantic(semantic).name != "Sort":
                raise self.fail(module, node, "Select a construction case as Family.case@P, not a shared family instance layout")
            if spec.family_evidence is not None and self.semantic(semantic).name != "Sort":
                spec = spec.module.declarations[spec.family_evidence]
            return replace(semantic, layout=spec.type)
        if kind in ("sort", "sort_type"):
            return DataType("Sort", level=self.sort_level(module, node, args[0]))
        if kind in ("variable", "named_type"):
            name = p.path(args[0])
            native = None if name in module.declarations else self.native_type(name)
            if native is not None:
                return native
            if "." in name and any(name.split(".")[0] in scope for scope in scopes):
                prefix, alias_name = name.rsplit(".", 1)
                view = self.path_type(module, prefix, node, scopes)
                spec = self.layout_class(view)
                if spec is not None and alias_name in spec.aliases:
                    if not spec.public and not descendant(module.package, spec.module.package):
                        raise self.fail(module, node, f"Private layout '{spec.type}'")
                    if self.proof_type(module, node, view):
                        raise self.fail(module, node, "Proof layout aliases are opaque")
                    definition, public, _ = spec.aliases[alias_name]
                    if not public and not descendant(module.package, spec.module.package):
                        raise self.fail(module, node, f"Private TypeAlias '{name}'")
                    owner = self.static_path(module, prefix, node, scopes)
                    normalized = self.normalize_static(module, node, owner)
                    if normalized.kind == "type" and normalized.value.name == "$generated":
                        replacements = {
                            spec.symbols[field]: value
                            for field, value in self.propositions[normalized.value].fields
                        }
                    else:
                        replacements = {
                            symbol: Static("field", field, (owner,)) for field, symbol in spec.symbols.items()
                        }
                    return self.normalize_type(module, node, replace_type(definition, replacements))
            if not any(name.split(".")[0] in scope for scope in scopes):
                alias = self.alias_type(module, name, node)
                if alias is not None:
                    return alias
            if not any(name.split(".")[0] in scope for scope in scopes):
                declaration = None
                try:
                    declaration = self.resolve(module, name, node)
                except LanguageError:
                    pass
                if isinstance(declaration, ClassSpec):
                    self.type_access[module.package, node] = declaration
                    self.resolve_class(declaration)
                    return declaration.target or declaration.type
                if declaration is not None and declaration.kind == "alias":
                    self.static_declaration(declaration)
                    return self.type_values[module.package, node] if (module.package, node) in self.type_values else self.normalize_static(
                        module, node, self.symbol(declaration.module, declaration.node, declaration.name),
                    ).value
        if kind == "arrow_type":
            domain_node, _, result_node = args
            left = p.type_node(domain_node)
            if p.description(left).kind == "annotation":
                name_node, domain_node = p.description(left).children
                name = self.path_expression(module, name_node)
                if name is None or "." in name:
                    raise self.fail(module, node, "Dependent arrow binder must be a simple name")
                if name in TYPE_NAMES or name == "this":
                    raise self.fail(module, node, "A type binder cannot shadow a native type name or this")
                binder_node = left
            else:
                name, binder_node = None, node
            domain = self.elaborate_type(module, domain_node, scopes)
            binder = self.symbol(module, binder_node, name) if name is not None else None
            if binder is not None:
                self.const_nodes.add((module.package, binder_node))
                self.parameter_nodes.add((module.package, binder_node))
                self.symbol_types[binder] = domain
                scopes = [*scopes, {name: (domain, binder_node)}]
            result = self.elaborate_type(module, result_node, scopes)
            return DataType("Pi", domain=domain, codomain=result, binder=binder)
        actual = self.expression(module, node, scopes)
        actual = self.normalize_type(module, node, actual)
        if actual.name not in ("Sort", "SortU"):
            raise self.fail(module, node, f"A type expression must inhabit a Sort, got {actual}")
        term = self.static_value(module, node, scopes)
        normalized = self.normalize_static(module, node, term)
        return normalized.value if normalized.kind == "type" else DataType("$type", term=normalized, level=actual.level)

    def static_value(self, module: Module, node: Node, scopes) -> Static:
        p = module.program
        _, node = p.expression_layers(node)
        args, kind = p.description(node).children, p.description(node).kind
        if kind in ("integer", "boolean"):
            return Static("literal", int(p.text(args[0])) if kind == "integer" else p.text(args[0]) == "true")
        if kind == "string":
            return Static("literal", p.string(args[0]))
        if (module.package, node) in self.type_values:
            return Static("type", self.type_values[module.package, node])
        if (module.package, node) in self.generated_calls:
            return Static("type", self.generated_calls[module.package, node])
        if (module.package, node) in self.function_values:
            return self.function_symbol(self.function_values[module.package, node])
        if kind in ("variable", "named_type"):
            name = p.path(args[0])
            native = None if name in module.declarations else self.native_type(name)
            if native is not None:
                return Static("type", native)
            metadata = self.proposition_projection(module, node, scopes)
            if metadata is not None:
                return metadata[1]
            path = name.split(".")
            for scope in reversed(scopes):
                if path[0] in scope:
                    value_type, declaration_node = scope[path[0]]
                    key = module.package, declaration_node
                    if key in self.parameter_nodes:
                        self.const_nodes.add(key)
                    if key not in self.const_nodes and key not in self.alias_nodes:
                        raise self.fail(module, node, f"Type dependency '{path[0]}' must be const")
                    result = self.symbol(module, declaration_node, path[0])
                    suffix = path[1:]
                    break
            else:
                for length in range(len(path), 0, -1):
                    try:
                        declaration = self.resolve(module, ".".join(path[:length]), node)
                    except LanguageError:
                        continue
                    if isinstance(declaration, ClassSpec):
                        return Static("type", declaration.type)
                    if isinstance(declaration, Function):
                        return self.function_symbol(declaration)
                    if (declaration.module.package, declaration.node) not in self.const_nodes:
                        raise self.fail(module, node, f"Type dependency '{declaration.name}' must be const")
                    value_type = self.variable_type(declaration)
                    result = self.symbol(declaration.module, declaration.node, declaration.name)
                    suffix = path[length:]
                    break
                else:
                    raise self.fail(module, node, f"Unknown static name '{name}'")
            for field_name in suffix:
                class_spec = self.layout_class(value_type)
                if class_spec is None and value_type.erased:
                    raise self.fail(module, node, "A type-only view has no accessible layout dependencies")
                if class_spec is None or field_name not in class_spec.const_fields:
                    raise self.fail(module, node, f"Type dependency field '{field_name}' must be const through every alias")
                value_type = self.field_type(module, value_type, field_name, node, result)
                result = Static("field", field_name, (result,))
            self.record_interface_read(result)
            return result
        if kind in ("arrow_type", "sort", "sort_type"):
            return Static("type", self.elaborate_type(module, node, scopes))
        if kind == "member":
            owner = self.static_value(module, args[0], scopes)
            owner_type = self.expression(module, args[0], scopes)
            name = p.name(args[1])
            spec = self.layout_class(owner_type)
            if spec is None or name not in spec.const_fields:
                raise self.fail(module, node, f"Type dependency field '{name}' must be const")
            return Static("field", name, (owner,))
        if kind == "call":
            function = self.calls.get((module.package, node))
            if isinstance(function, Function) and function.constructor is not None:
                self.check_function(function)
                needed = set()
                for name, value in function.field_values.items():
                    if name in function.constructor.const_fields:
                        needed |= references(value)
                replacements = {
                    symbol: self.call_static_argument(module, node, argument, scopes)
                    for symbol, argument in zip(function.symbols, self.call_arguments(module, node))
                    if symbol in needed
                }
                algebraic = (self.value_semantics(function.type)
                             and all(value.kind != "unresolved-field"
                                     for value in function.field_values.values()))
                return Static(
                    "value-record" if algebraic else "record", function.type,
                    (() if algebraic else (Static("identity", (module.package, node)),)) +
                    tuple(Static("fieldvalue", name, (replace_static(value, replacements),))
                          for name, value in function.field_values.items()
                          if name in function.constructor.const_fields and value.kind != "unresolved-field"),
                )
            function = self.static_value(module, args[0], scopes)
            result_type = module.types.get(node)
            if result_type is not None and result_type.name not in ("Sort", "SortU"):
                reduced = self.normalize_static(module, node, function)
                if reduced.kind != "lambda":
                    raise self.fail(module, node, "A runtime callback cannot participate in a type-level dependency")
            arguments = tuple(self.static_value(module, arg, scopes) for arg in p.description(args[1]).children)
            return Static("call", children=(function, *arguments))
        if kind in ("unary", "binary"):
            operator = p.text(args[0 if kind == "unary" else 1])
            if kind == "unary":
                operator = {"-": "neg", "+": "pos"}.get(operator, operator)
                children = (self.static_value(module, args[1], scopes),)
            else:
                children = (self.static_value(module, args[0], scopes), self.static_value(module, args[2], scopes))
            return Static("operator", operator, children)
        if kind == "annotation":
            return self.static_value(module, args[0], scopes)
        if kind == "class_literal":
            class_spec = self.literals[module.package, node]
            fields = [Static("identity", (module.package, node))]
            for initializer in p.description(args[1]).children:
                name_node, value = p.description(initializer).children
                name = p.name(name_node)
                if name in class_spec.const_fields:
                    fields.append(Static("fieldvalue", name, (self.static_value(module, value, scopes),)))
            return Static("record", class_spec.type, tuple(fields))
        raise self.fail(module, node, "This expression is not a stable type-level dependency")

    def can_capture_static(self, module: Module, node: Node, scopes) -> bool:
        """A const snapshot may be valid even when its precise value is unknown."""
        p = module.program
        _, node = p.expression_layers(node)
        args, kind = p.description(node).children, p.description(node).kind
        if kind in ("integer", "boolean", "string") or (module.package, node) in self.type_values:
            return True
        if (module.package, node) in self.function_values:
            return True
        if kind == "variable":
            access = self.access.get((module.package, node))
            if access is None:
                return False
            if access.declaration is not None:
                key = access.declaration.module.package, access.declaration.node
            else:
                declaration = next((scope[access.name][1] for scope in reversed(scopes) if access.name in scope), None)
                if declaration is None:
                    return False
                key = module.package, declaration
            if key not in self.const_nodes:
                return False
            if access.fields:
                kind = self.variable_type(access.declaration) if access.declaration is not None else next(
                    scope[access.name][0] for scope in reversed(scopes) if access.name in scope
                )
                owner = Static("ref", (key[0], key[1], access.name))
                for name in access.fields:
                    kind = self.normalize_type(module, node, kind)
                    class_spec = self.layout_class(kind)
                    if class_spec is None or name not in class_spec.const_fields:
                        return False
                    kind = self.field_type(module, kind, name, node, owner)
                    owner = Static("field", name, (owner,))
            return True
        if kind == "class_literal":
            class_spec = self.literals[module.package, node]
            return all(
                self.can_capture_static(module, p.description(initializer).children[1], scopes)
                for initializer in p.description(args[1]).children
                if p.name(p.description(initializer).children[0]) in class_spec.const_fields
            )
        if kind == "call":
            function = self.calls.get((module.package, node))
            if isinstance(function, Function) and function.constructor:
                self.check_function(function)
                needed = set()
                for name, value in function.field_values.items():
                    if name in function.constructor.const_fields:
                        needed |= references(value)
                return all(
                    isinstance(argument, str) or self.can_capture_static(module, argument, scopes)
                    for symbol, argument in zip(function.symbols, self.call_arguments(module, node))
                    if symbol in needed
                )
            if function == "function-value":
                if not self.can_capture_static(module, args[0], scopes):
                    return False
                target = self.normalize_static(module, node, self.static_value(module, args[0], scopes))
                return target.kind == "lambda" and all(
                    self.can_capture_static(module, argument, scopes) for argument in p.description(args[1]).children
                )
            return isinstance(function, Function) and function.static_body is not None and all(
                self.can_capture_static(module, argument, scopes) for argument in p.description(args[1]).children
            )
        if kind == "unary":
            return self.can_capture_static(module, args[1], scopes)
        if kind == "binary":
            return self.can_capture_static(module, args[0], scopes) and self.can_capture_static(module, args[2], scopes)
        if kind == "annotation":
            return self.can_capture_static(module, args[0], scopes)
        return False

    def records(self, module: Module):
        for node in module.program.items():
            public = module.program.description(node).kind == "public_item"
            if public:
                node = module.program.description(node).children[0]
            if module.program.description(node).kind == "statement":
                node = module.program.description(node).children[0]
            yield node, public

    def function_owner(self, function: Function) -> tuple[ClassSpec, str]:
        module, p = function.module, function.module.program
        path_node = p.description(function.node).children[0]
        spelling = p.path(path_node) if function.kind == "constructor" else function.name
        if function.kind == "constructor":
            package, _, name = spelling.rpartition(".")
            target = self.modules.get(package)
            exact = target.declarations.get(name) if target else None
            if "." not in spelling or isinstance(exact, ClassSpec):
                owner_name, name = spelling, ""
            else:
                owner_name, name = spelling.rsplit(".", 1)
        else:
            owner_name, name = spelling.rsplit(".", 1)
        owner = self.resolve(module, owner_name, path_node)
        if not isinstance(owner, ClassSpec) or owner.synthetic or owner.module is not module:
            label = "Constructors" if function.kind == "constructor" else "Functions/methods"
            raise self.fail(module, path_node, f"{label} must be declared in the class's package")
        return owner, name

    def initialize_definitions(self) -> list[Module]:
        for module in self.modules.values():
            for package in module.imports:
                source = next(node for node in module.program.top()
                              if module.program.description(node).kind == "import_decl"
                              and module.program.path(module.program.description(node).children[0]) == package)
                if package not in self.modules:
                    raise module.program.fail("package", source, f"{module.package}: missing exact import '{package}'")
                if package == module.package:
                    raise module.program.fail("package", source, "A package cannot import itself")
            for node, public in self.records(module):
                info = module.program.description(node)
                static = info.kind == "static_function"
                if static:
                    module.annotations[node] = {"static": True}
                    node = info.children[0]
                    info = module.program.description(node)
                if info.kind == "define_decl":
                    name = module.program.name(info.children[0])
                    universe = self.type_of(module, info.children[1])
                    if universe.name != "Sort" or universe.layout is not None or universe.erased:
                        raise self.fail(module, node, "Define only introduces fresh types in Type, Prop, or Sort(n); it never assumes a value")
                    value = ClassSpec(name, module, node, public, "semantic type",
                                      DataType(name, module.package, True), level=universe.level,
                                      resolved=True, synthetic=True)
                elif info.kind == "type_alias":
                    name = module.program.name(info.children[0])
                    value = Declaration(name, module, node, public, "alias")
                    self.const_nodes.add((module.package, node))
                    self.alias_nodes.add((module.package, node))
                elif info.kind in ("class_decl", "abstract_class"):
                    name = module.program.name(info.children[0])
                    value = ClassSpec(name, module, node, public, "class", DataType(name, module.package, True))
                    value.abstract = info.kind == "abstract_class"
                    for child in info.children[1:]:
                        annotation = module.program.description(child)
                        if annotation.kind == "class_sort_name":
                            spelling = module.program.path(annotation.children[0])
                            if spelling in ("Type", "Prop"):
                                value.level = 0 if spelling == "Prop" else 1
                            else:
                                if spelling in TYPE_NAMES:
                                    raise self.fail(module, child, "A class sort must be Type, Prop, Sort(n), or a generated proposition")
                                value.target_source = annotation.children[0]
                        elif annotation.kind == "class_sort_level":
                            value.level = self.sort_level(module, child, annotation.children[0])
                        elif annotation.kind == "family_schema_marker":
                            value.family_evidence = module.program.name(annotation.children[0])
                        elif annotation.kind == "family_instance_marker":
                            value.family_schema = module.program.name(annotation.children[0])
                            value.family_receiver = module.program.name(annotation.children[1])
                elif info.kind in ("function", "contract_function", "procedure", "constructor"):
                    if info.kind in ("function", "procedure"):
                        name = module.program.path(info.children[0])
                    elif info.kind == "constructor":
                        name = module.program.path(info.children[0])
                        self.functions.append(Function(name, module, node, public, "constructor"))
                        continue
                    else:
                        name = module.program.path(info.children[1])
                    if "." not in name:
                        raise self.fail(module, node, "Function declarations require a class owner; use static func Owner.name(...) ReturnType or an instance method")
                    self.functions.append(Function(name, module, node, public, "function", static=static,
                                                   contract=info.kind == "contract_function"))
                    continue
                else:
                    statement = module.program.description(info.children[0]) if info.kind == "statement" else info
                    if statement.kind == "const_declaration":
                        declaration_node, _ = self.declaration_node(module, info.children[0] if info.kind == "statement" else node)
                        statement = module.program.description(declaration_node)
                        self.const_nodes.add((module.package, declaration_node))
                    if statement.kind != "declaration":
                        continue
                    if info.kind == "statement":
                        node = info.children[0]
                    node, constant = self.declaration_node(module, node)
                    if constant:
                        self.const_nodes.add((module.package, node))
                    name = module.program.name(statement.children[1])
                    value = Declaration(name, module, node, public, "variable")
                native_definition = info.kind == "define_decl" and module.package not in ("", "main") and name in BUILTINS
                if isinstance(value, ClassSpec):
                    for child in info.children:
                        annotation = module.program.description(child)
                        if annotation.kind == "family_cases_marker":
                            for entry in annotation.children:
                                entry_info = module.program.description(entry)
                                if entry_info.kind == "family_case_entry":
                                    case, layout = entry_info.children
                                    value.family_cases[module.program.name(case)] = module.program.name(layout)
                        elif annotation.kind == "family_case_marker":
                            value.family_schema = module.program.name(annotation.children[0])
                            value.family_case = module.program.name(annotation.children[1])
                            value.type = DataType(f"{value.family_schema}.{value.family_case}",
                                                  module.package, True)
                if name in module.declarations or name in TYPE_NAMES and not native_definition or name == "this":
                    raise self.fail(module, node, f"Duplicate or reserved declaration '{name}'")
                module.declarations[name] = value
                if isinstance(value, ClassSpec):
                    self.classes[value.type] = value
        self.declarations_registered = True
        # Register ownership before resolving bodies/types that may generate P.
        for function in self.functions:
            owner, function.name = self.function_owner(function)
            if function.kind != "constructor":
                if owner.abstract and not function.static:
                    raise self.fail(function.module, function.node, "Abstract classes declare required signatures, not instance implementations")
                key = owner.type, function.name
                members = self.class_functions if function.static else self.methods
                if key in members:
                    raise self.fail(function.module, function.node, f"Duplicate member '{function.name}'")
                members[key] = function
                if function.static:
                    function.owner = owner
                else:
                    function.receiver = owner
                continue
            function.constructor = owner
            if owner.abstract:
                raise self.fail(function.module, function.node, "An abstract class cannot have constructors")
            key = owner.type, function.name
            if key in self.constructor_functions:
                label = f"constructor '{function.name}'" if function.name else f"unnamed constructor for '{owner.type}'"
                raise self.fail(function.module, function.node, f"Duplicate {label}")
            self.constructor_functions[key] = function
            owner.constructors.append(function)
        for class_spec in tuple(self.classes.values()):
            self.resolve_class(class_spec)
        for module in self.modules.values():
            for declaration in module.declarations.values():
                if declaration.kind == "alias":
                    self.static_declaration(declaration)
                if declaration.kind == "variable":
                    self.variable_type(declaration)
                    if declaration.public:
                        self.check_public_source(module, module.program.description(declaration.node).children[0])
                        self.check_public_type(module, declaration.node, declaration.type)
        for function in self.functions:
            self.resolve_signature(function)
        self.validate_result_contracts()
        order, active, done = [], [], set()
        def visit(module):
            if module.package in active:
                cycle = active[active.index(module.package):] + [module.package]
                raise LanguageError("package", "Cyclic package dependency: " + " -> ".join(
                    f"{package} ({', '.join(self.modules[package].files)})" for package in cycle))
            if module.package in done:
                return
            active.append(module.package)
            for dependency in sorted(module.imports | set(self.parents(module)) & self.modules.keys()):
                visit(self.modules[dependency])
            active.pop()
            done.add(module.package)
            order.append(module)
        for module in self.modules.values():
            visit(module)
        return order

    def resolve_class(self, class_spec: ClassSpec) -> None:
        if class_spec.resolved or class_spec.synthetic:
            return
        if class_spec.resolving:
            if class_spec.target_source is not None:
                raise self.fail(class_spec.module, class_spec.node, "Cyclic evidence specification target")
            return
        class_spec.resolving = True
        try:
            if class_spec.target_source is not None:
                spelling = class_spec.module.program.path(class_spec.target_source)
                target = self.resolve(class_spec.module, spelling, class_spec.target_source)
                self.type_access[class_spec.module.package, class_spec.node] = target
                if target.kind != "variable":
                    raise self.fail(class_spec.module, class_spec.target_source, "Evidence target must name a particular generated proposition")
                self.static_declaration(target)
                term = self.normalize_static(
                    class_spec.module, class_spec.target_source, self.symbol(target.module, target.node, target.name),
                )
                if term.kind != "type" or term.value.name != "$generated":
                    raise self.fail(class_spec.module, class_spec.target_source, "A class annotation must be a universe or a generated proposition target")
                proposition = self.propositions[term.value]
                if proposition.schema.module is not class_spec.module:
                    raise self.fail(class_spec.module, class_spec.target_source, "Evidence rules must be declared in the generated proposition's package")
                class_spec.target = term.value
                class_spec.level = 0
            scope = {}
            for field_node in class_spec.module.program.description(class_spec.node).children[1:]:
                field_info = class_spec.module.program.description(field_node)
                if class_spec.abstract:
                    member = field_node
                    while class_spec.module.program.description(member).kind in (
                        "abstract_member", "public_required_method", "public_abstract_alias",
                    ):
                        member = class_spec.module.program.description(member).children[0]
                    member_info = class_spec.module.program.description(member)
                    public = field_info.kind in ("public_required_method", "public_abstract_alias")
                    if field_info.kind == "abstract_member":
                        public = class_spec.module.program.description(field_info.children[0]).kind in (
                            "public_required_method", "public_abstract_alias",
                        )
                    if member_info.kind in ("required_method", "required_procedure"):
                        name_node, params, *result = member_info.children
                        name = class_spec.module.program.name(name_node)
                        if name in class_spec.requirements or name in class_spec.aliases:
                            raise self.fail(class_spec.module, member, f"Duplicate abstract member '{name}'")
                        parameters = []
                        parameter_names = {"this", *TYPE_NAMES}
                        for index, parameter in enumerate(class_spec.module.program.description(params).children):
                            type_node, parameter_name, _, _ = class_spec.module.program.binding(parameter)
                            parameter_name = parameter_name or f"$arg{index}"
                            if parameter_name in parameter_names:
                                raise self.fail(class_spec.module, parameter, f"Duplicate or reserved parameter '{parameter_name}'")
                            parameter_names.add(parameter_name)
                            simple = class_spec.module.program.type_node(type_node)
                            if class_spec.module.program.description(simple).kind not in (
                                "variable", "named_type", "layout_type", "erased_type", "sort", "sort_type",
                            ):
                                raise self.fail(class_spec.module, parameter, "Required method parameters use simple types or TypeAlias")
                            declared = self.interface_type(class_spec.module, type_node, scope, set())
                            parameters.append((parameter_name, declared, parameter))
                        returns = self.interface_type(class_spec.module, result[0], scope, set()) if result else DataType("Void")
                        requirement = Function(name, class_spec.module, member, public, "required method",
                                               returns, parameters=tuple(parameters), receiver=class_spec, required=True,
                                               symbols=tuple(self.symbol(class_spec.module, param, name)
                                                             for name, _, param in parameters))
                        class_spec.requirements[name] = requirement
                        self.methods[class_spec.type, name] = requirement
                        self.functions.append(requirement)
                        if public:
                            for parameter in class_spec.module.program.description(params).children:
                                self.check_public_source(class_spec.module,
                                                         class_spec.module.program.binding(parameter)[0], class_spec)
                            if result:
                                self.check_public_source(class_spec.module, result[0], class_spec)
                            for kind in (returns, *(kind for _, kind, _ in parameters)):
                                self.check_public_type(class_spec.module, member, kind)
                        continue
                    if member_info.kind != "type_alias":
                        raise self.fail(class_spec.module, member, "Abstract classes only declare TypeAlias and required methods")
                    field_node = member
                    field_info = replace(member_info, kind="public_type_alias" if public else "type_alias")
                if field_info.kind.startswith("class_sort") or field_info.kind in (
                    "family_schema_marker", "family_instance_marker", "family_cases_marker", "family_case_marker",
                ):
                    continue
                unwrapped = field_node
                while class_spec.module.program.description(unwrapped).kind in ("const_field", "public_const_field"):
                    unwrapped = class_spec.module.program.description(unwrapped).children[0]
                if unwrapped is not field_node and class_spec.module.program.description(unwrapped).kind in ("type_alias", "public_type_alias"):
                    raise self.fail(class_spec.module, field_node, "TypeAlias is a checked alias, not const field storage")
                if field_info.kind in ("type_alias", "public_type_alias"):
                    name_node, type_node = field_info.children
                    name = class_spec.module.program.name(name_node)
                    if name in class_spec.fields or name in class_spec.aliases or name in class_spec.requirements or name in TYPE_NAMES or name == "this":
                        raise self.fail(class_spec.module, field_node, f"Duplicate or reserved alias '{name}'")
                    declared = self.elaborate_type(class_spec.module, type_node, [scope])
                    level = self.universe_of(class_spec.module, field_node, declared)
                    if class_spec.level != 0 and (level is None or level > class_spec.level):
                        raise self.fail(class_spec.module, field_node, "Alias type exceeds the class universe")
                    public = field_info.kind == "public_type_alias"
                    if public:
                        self.check_public_source(class_spec.module, type_node, class_spec)
                        self.check_public_type(class_spec.module, field_node, declared)
                    class_spec.aliases[name] = declared, public, field_node
                    symbol = self.symbol(class_spec.module, field_node, name)
                    self.symbol_types[symbol] = DataType("Sort", level=level) if level is not None else DataType("SortU")
                    self.static_values[symbol] = Static("type", declared)
                    self.alias_nodes.add((class_spec.module.package, field_node))
                    scope[name] = self.symbol_types[symbol], field_node
                    continue
                field_type, name, constant, public = class_spec.module.program.binding(field_node)
                if name is None:
                    raise self.fail(class_spec.module, field_node, "Class fields require names")
                if name in TYPE_NAMES or name in ("this", "Copy"):
                    raise self.fail(class_spec.module, field_node, f"Reserved field name '{name}'")
                if name in class_spec.fields or name in class_spec.aliases:
                    raise self.fail(class_spec.module, field_node, f"Duplicate field '{name}'")
                declared = self.elaborate_type(class_spec.module, field_type, [scope])
                if public:
                    self.check_public_source(class_spec.module, field_type, class_spec)
                    self.check_public_type(class_spec.module, field_node, declared)
                if class_spec.target is not None and self.contains_type(class_spec.module, field_node, declared, class_spec.target):
                    raise self.fail(class_spec.module, field_node, "Recursive evidence specifications need explicit positivity rules and are not supported")
                dependencies = type_references(declared)
                class_spec.dependent = class_spec.dependent or bool(dependencies & set(class_spec.symbols.values())) or declared.name == "SortU"
                class_spec.fields[name] = declared, public, field_node
                if constant or class_spec.level == 0:
                    class_spec.const_fields.add(name)
                    self.const_nodes.add((class_spec.module.package, field_node))
                class_spec.symbols[name] = self.symbol(class_spec.module, field_node, name)
                self.symbol_types[class_spec.symbols[name]] = declared
                scope[name] = declared, field_node
                if class_spec.level != 0 and name != class_spec.family_receiver:
                    field_level = self.universe_of(class_spec.module, field_node, declared)
                    if field_level is not None and field_level > class_spec.level:
                        raise self.fail(class_spec.module, field_node, f"Field type lives in Sort({field_level}), above class Sort({class_spec.level})")
            if class_spec.family_cases and (
                set(class_spec.family_cases) | {"cls"}
            ) & (class_spec.fields.keys() | class_spec.aliases.keys()):
                raise self.fail(class_spec.module, class_spec.node,
                                "Family metadata names cannot shadow cls or construction cases")
            class_spec.resolved = True
        finally:
            class_spec.resolving = False

    def alias_type(self, module: Module, spelling: str, node: Node) -> DataType | None:
        try:
            direct = self.resolve(module, spelling, node)
        except LanguageError:
            direct = None
        if direct is not None and direct.kind == "alias":
            self.type_access[module.package, node] = direct
            self.static_declaration(direct)
            return self.static_values[self.symbol(direct.module, direct.node, direct.name)].value
        if "." not in spelling:
            return None
        owner_name, name = spelling.rsplit(".", 1)
        try:
            owner = self.resolve(module, owner_name, node)
        except LanguageError:
            return None
        if owner.kind == "variable" and self.variable_type(owner).name == "Sort":
            self.type_access[module.package, node] = owner
            view = self.variable_type(owner)
            if view.erased or view.layout is None:
                raise self.fail(module, node, "A type-only view has no proposition layout aliases")
            self.static_declaration(owner)
            term = self.normalize_static(module, node, self.symbol(owner.module, owner.node, owner.name))
            if term.kind != "type" or term.value.name != "$generated":
                return None
            proposition = self.propositions[term.value]
            schema = proposition.schema
            if name not in schema.aliases:
                return None
            kind, public, _ = schema.aliases[name]
            if not public and not descendant(module.package, schema.module.package):
                raise self.fail(module, node, f"Private TypeAlias '{spelling}'")
            replacements = {schema.symbols[field]: value for field, value in proposition.fields}
            return self.normalize_type(module, node, replace_type(kind, replacements))
        if owner.kind == "variable":
            self.type_access[module.package, node] = owner
            view = self.variable_type(owner)
            spec = self.layout_class(view)
            if spec is None or name not in spec.aliases:
                return None
            if not spec.public and not descendant(module.package, spec.module.package):
                raise self.fail(module, node, f"Private layout '{spec.type}'")
            if self.proof_type(module, node, view):
                raise self.fail(module, node, "Proof layout aliases are opaque")
            if (owner.module.package, owner.node) not in self.const_nodes:
                raise self.fail(module, node, "A specialized layout alias requires a const owner")
            kind, public, _ = spec.aliases[name]
            if not public and not descendant(module.package, spec.module.package):
                raise self.fail(module, node, f"Private TypeAlias '{spelling}'")
            reference = self.symbol(owner.module, owner.node, owner.name)
            replacements = {symbol: Static("field", field, (reference,)) for field, symbol in spec.symbols.items()}
            return self.normalize_type(module, node, replace_type(kind, replacements))
        if not isinstance(owner, ClassSpec):
            return None
        self.resolve_class(owner)
        if name not in owner.aliases:
            return None
        kind, public, _ = owner.aliases[name]
        if not public and not descendant(module.package, owner.module.package):
            raise self.fail(module, node, f"Private TypeAlias '{spelling}'")
        self.type_access[module.package, node] = owner
        return kind

    def resolve_contract(self, function: Function) -> None:
        module, p = function.module, function.module.program
        contract_node, _, body = p.description(function.node).children
        owner = function.owner or function.receiver
        self.resolve_class(owner)
        if function.name in owner.fields or function.name in owner.aliases or (owner.type, function.name) in self.constructor_functions:
            raise self.fail(module, function.node, f"Duplicate member '{function.name}'")
        spelling = self.path_expression(module, p.type_node(contract_node))
        if spelling is None:
            raise self.fail(module, contract_node, "Named contracts require a class TypeAlias name")
        if "." not in spelling:
            if spelling not in owner.aliases:
                raise self.fail(module, contract_node, "Named contracts require a class TypeAlias")
            contract, public, _ = owner.aliases[spelling]
        else:
            contract = self.alias_type(module, spelling, contract_node)
            alias_owner_name, alias_name = spelling.rsplit(".", 1)
            alias_owner = self.resolve(module, alias_owner_name, contract_node)
            public = isinstance(alias_owner, ClassSpec) and alias_name in alias_owner.aliases and alias_owner.aliases[alias_name][1]
            if alias_owner.kind == "variable":
                term = self.normalize_static(module, contract_node, self.symbol(
                    alias_owner.module, alias_owner.node, alias_owner.name,
                ))
                if term.kind == "type" and term.value.name == "$generated":
                    schema = self.propositions[term.value].schema
                    public = alias_name in schema.aliases and schema.aliases[alias_name][1]
        if contract is None or contract.domain is None:
            raise self.fail(module, contract_node, "A named contract must define a complete arrow type")
        if function.public and not public:
            raise self.fail(module, contract_node, "A public function cannot expose a private TypeAlias")
        if function.receiver is not None:
            raise self.fail(module, contract_node, "Named contracts must be static; capture stable paths explicitly")
        free_schema_symbols = set().union(*(set(class_spec.symbols.values()) for class_spec in self.classes.values()))
        if type_references(contract) & free_schema_symbols:
            raise self.fail(module, contract_node, "Named contracts require explicit capture binders, not unbound schema fields")
        parameters, symbols, replacements = [], [], {}
        while contract.domain is not None:
            original = contract.binder
            if original is None:
                raise self.fail(module, contract_node, "Named contracts require named arrow binders")
            package, source, name = original.value
            if any(parameter[0] == name for parameter in parameters):
                raise self.fail(module, contract_node, "Contract binders must be distinct")
            if package != module.package:
                source = function.node
            symbol = self.symbol(module, source, name)
            parameters.append((name, replace_type(contract.domain, replacements), source))
            symbols.append(symbol)
            replacements[original] = symbol
            self.symbol_types[symbol] = parameters[-1][1]
            self.parameter_nodes.add((module.package, source))
            self.const_nodes.add((module.package, source))
            contract = contract.codomain
        function.parameters, function.symbols = tuple(parameters), tuple(symbols)
        function.type, function.body = replace_type(contract, replacements), body
        if function.public:
            self.check_public_type(module, function.node, owner.type)
            for kind in [function.type, *(kind for _, kind, _ in parameters)]:
                self.check_public_type(module, function.node, kind)
        if function.type.name in ("Sort", "SortU"):
            statements = p.description(body).children
            statement = p.description(statements[0]).children[0] if len(statements) == 1 else None
            if statement is None or p.description(statement).kind != "return_stmt":
                raise self.fail(module, body, "Type-producing contracts require a pure single return")
            scope = {name: (kind, source) for name, kind, source in parameters}
            function.static_body = self.static_value(module, p.description(statement).children[0], [scope])

    def resolve_signature(self, function: Function) -> None:
        if function.type is not None:
            return
        module, p = function.module, function.module.program
        if function.resolving:
            raise self.fail(module, function.node, "Cyclic dependency in a function's type signature")
        function.resolving = True
        try:
            info = p.description(function.node)
            if function.contract:
                self.resolve_contract(function)
                return
            if info.kind == "procedure":
                name, params, body = info.children
                result = None
            else:
                name, params, result, body = info.children
            if info.kind == "constructor":
                self.resolve_class(function.constructor)
                parameter_fields = {}
                pending = [body]
                while pending:
                    candidate = pending.pop()
                    candidate_info = p.description(candidate)
                    if candidate_info.kind == "assignment":
                        destination = self.path_expression(module, candidate_info.children[0])
                        value_name = self.path_expression(module, candidate_info.children[1])
                        if destination is not None and destination.startswith("this.") and value_name is not None and "." not in value_name:
                            field_name = destination[5:]
                            if field_name in function.constructor.fields:
                                parameter_fields.setdefault(value_name, set()).add(field_name)
                    pending.extend(candidate_info.children)
                result_scope, result_fields = {}, {}
                result_seen = {"this", *TYPE_NAMES}
                for index, parameter in enumerate(p.description(params).children):
                    type_node, parameter_name, constant, _ = p.binding(parameter)
                    simple = p.type_node(type_node)
                    if p.description(simple).kind not in (
                        "variable", "named_type", "sort", "sort_type", "layout_type", "erased_type",
                    ):
                        raise self.fail(module, parameter, "Formal parameter types must be simple names; use TypeAlias for complex contracts")
                    erased = p.description(simple).kind == "erased_type"
                    if erased:
                        simple = p.type_node(p.description(simple).children[0])
                    spelling = self.path_expression(module, simple)
                    template = (function.constructor.fields.get(spelling)
                                or function.constructor.aliases.get(spelling))
                    parameter_name = parameter_name or (spelling if spelling in function.constructor.fields else f"$arg{index}")
                    if parameter_name in result_seen:
                        raise self.fail(module, parameter, f"Duplicate or reserved parameter '{parameter_name}'")
                    result_seen.add(parameter_name)
                    if template is not None:
                        declared = replace_type(template[0], result_fields)
                        if erased:
                            declared = replace(self.semantic(declared), erased=True)
                        if type_references(declared) & set(function.constructor.symbols.values()):
                            raise self.fail(module, parameter, "Inferred constructor parameters must follow their field dependency order")
                    else:
                        declared = self.interface_type(module, type_node, result_scope, set())
                    symbol = self.symbol(module, parameter, parameter_name)
                    self.symbol_types[symbol] = declared
                    result_scope[parameter_name] = declared, parameter
                    if constant or declared.name in ("Sort", "SortU"):
                        self.const_nodes.add((module.package, parameter))
                    self.parameter_nodes.add((module.package, parameter))
                    schema_field = self.schema_field(function.constructor, module, parameter, declared,
                                                     parameter_name, result_fields,
                                                     next(iter(parameter_fields[parameter_name]))
                                                     if len(parameter_fields.get(parameter_name, ())) == 1 else spelling)
                    if schema_field is not None:
                        result_fields[function.constructor.symbols[schema_field]] = symbol
                explicit = self.elaborate_type(module, result, [result_scope])
                semantic = self.semantic(explicit)
                function.generator = semantic == DataType("Sort", level=0) or (
                    (function.constructor.family_evidence is not None or bool(function.constructor.family_cases))
                    and semantic == DataType("Sort", level=1))
                if (function.constructor.family_evidence is not None or function.constructor.family_cases) and not function.generator:
                    raise self.fail(module, result, "A family formation function must return its layout at Prop or Type")
                target = function.constructor.target or function.constructor.type
                symbolic_schema = None
                if semantic.name == "$type":
                    parameter = semantic.term
                    parameter_type = self.symbol_types.get(parameter)
                    symbolic_schema = self.layout_class(parameter_type) if parameter_type is not None else None
                    if (parameter not in result_fields.values() or parameter_type is None
                            or (self.semantic(parameter_type) != DataType("Sort", level=0)
                                and not (function.constructor.family_schema is not None
                                         and self.semantic(parameter_type) == DataType("Sort", level=1)))
                            or symbolic_schema is None
                            or symbolic_schema.const_fields != set(symbolic_schema.fields)):
                        raise self.fail(module, result, "Dependent constructor results require a stable schema-directed proposition parameter")
                    generators = [fn for fn in symbolic_schema.constructors if fn is not function]
                    for generator in generators:
                        self.resolve_signature(generator)
                    if not any(fn.generator for fn in generators):
                        raise self.fail(module, result, "Dependent proposition parameters require a known immutable generator layout")
                    if symbolic_schema.module is not module:
                        raise self.fail(module, result, "Evidence rules must be declared in the proposition generator schema's package")
                if explicit.erased or explicit.layout is not None and explicit.layout != function.constructor.type:
                    raise self.fail(module, result, "A constructor result must preserve its actual class layout")
                if (not function.generator and explicit.layout is None and target != function.constructor.type
                        and self.same_type(module, result, semantic, target)):
                    spelling = self.path_expression(module, result)
                    declaration = self.resolve(module, spelling, result) if spelling is not None else None
                    if declaration is not function.constructor:
                        raise self.fail(module, result, "A semantic constructor result must explicitly preserve its layout as X@Y")
                    explicit = replace(semantic, layout=function.constructor.type)
                if not function.generator and not self.same_type(module, result, semantic, target):
                    specification = self.classes.get(semantic)
                    if symbolic_schema is not None:
                        specification = ClassSpec("$symbolic", symbolic_schema.module, result, False,
                                                  "generated proposition", semantic, level=semantic.level, resolved=True, synthetic=True)
                    if specification is None or specification.kind not in ("semantic type", "generated proposition"):
                        raise self.fail(module, result, "A constructor result must be its own type or a declared semantic construction rule")
                    if explicit.layout is None:
                        raise self.fail(module, result, "A semantic construction rule must explicitly preserve its class as X@Y")
                    if specification.module is not module:
                        raise self.fail(module, result, "Construction rules must be declared in the semantic type's package")
                    if function.constructor.level > specification.level and specification.level != 0:
                        raise self.fail(module, result, "Construction layout exceeds the semantic type's universe")
                    if specification.level == 0:
                        for template, _, field_node in function.constructor.fields.values():
                            if self.contains_type(module, field_node, replace_type(template, result_fields), semantic):
                                raise self.fail(module, field_node, "Recursive proof rules require explicit positivity/totality rules and are not supported")
                if function.generator and explicit.layout is None:
                    raise self.fail(module, result, "A proposition generator must declare its actual layout as X@Prop")
                if function.generator and (function.constructor.target is not None or function.constructor.level == 0):
                    raise self.fail(module, result, "A proposition generator needs a data specification class, not a proof/evidence class")
                if function.generator and function.constructor.const_fields != set(function.constructor.fields):
                    raise self.fail(module, result, "Every proposition specification field must be const")
                if self.proof_type(module, result, semantic):
                    function.constructor.const_fields.update(function.constructor.fields)
                constructor_result = explicit
            owner = function.receiver or function.owner
            if owner is not None:
                self.resolve_class(owner)
                if owner.target is not None:
                    raise self.fail(module, function.node, "Evidence specifications define constructors, not ordinary functions/methods")
                if function.name in owner.fields or function.name in owner.aliases or (function.static and (owner.type, function.name) in self.constructor_functions):
                    raise self.fail(module, function.node, f"Duplicate member '{function.name}'")
            scope = {}
            receiver = function.receiver or function.constructor
            if owner is not None:
                for alias_name, (_, _, alias_node) in owner.aliases.items():
                    alias_symbol = self.symbol(module, alias_node, alias_name)
                    scope[alias_name] = self.symbol_types[alias_symbol], alias_node
            if receiver is not None:
                this_type = constructor_result if function.constructor is not None and not function.generator else receiver.type
                scope["this"] = this_type, function.node
                self.symbol_types[self.symbol(module, function.node, "this")] = this_type
                self.const_nodes.add((module.package, function.node))
            parameters, symbols, seen = [], [], {"this", *TYPE_NAMES}
            forbidden = {self.symbol(module, function.node, "this")} if receiver is not None else set()
            if owner is not None:
                forbidden.update(owner.symbols.values())
            field_parameters = {}
            for index, parameter in enumerate(p.description(params).children):
                type_node, name, constant, _ = p.binding(parameter)
                inferred_field = None
                schema_name = None
                if function.constructor is not None:
                    type_info = p.description(p.type_node(type_node))
                    if type_info.kind == "erased_type":
                        type_info = p.description(p.type_node(type_info.children[0]))
                    if type_info.kind == "variable":
                        candidate = p.path(type_info.children[0])
                        if candidate in function.constructor.fields:
                            name = name or candidate
                            schema_name = candidate
                            inferred_field = function.constructor.fields[candidate]
                        elif candidate in function.constructor.aliases:
                            inferred_field = function.constructor.aliases[candidate]
                simple = p.type_node(type_node)
                if p.description(simple).kind == "annotation":
                    simple = p.type_node(p.description(simple).children[1])
                if p.description(simple).kind not in ("variable", "named_type", "sort", "sort_type", "layout_type", "erased_type"):
                    raise self.fail(module, parameter, "Formal parameter types must be simple names; use TypeAlias for complex contracts")
                name = name if name is not None else f"$arg{index}"
                if name in seen:
                    raise self.fail(module, parameter, f"Duplicate or reserved parameter '{name}'")
                seen.add(name)
                if inferred_field is not None:
                    declared = replace_type(inferred_field[0], field_parameters)
                    if p.description(p.type_node(type_node)).kind == "erased_type":
                        declared = replace(self.semantic(declared), erased=True)
                    missing = type_references(declared) & set(function.constructor.symbols.values())
                    if missing:
                        raise self.fail(module, parameter, "Inferred constructor parameters must follow their field dependency order")
                else:
                    declared = self.interface_type(module, type_node, scope, forbidden)
                    if function.constructor is not None:
                        schema_name = self.schema_field(function.constructor, module, parameter, declared,
                                                        name, field_parameters,
                                                        next(iter(parameter_fields[name]))
                                                        if len(parameter_fields.get(name, ())) == 1 else None)
                self.parameter_nodes.add((module.package, parameter))
                if constant or declared.name in ("SortU", "Sort") or function.generator:
                    self.const_nodes.add((module.package, parameter))
                scope[name] = declared, parameter
                parameters.append((name, declared, parameter))
                symbol = self.symbol(module, parameter, name)
                symbols.append(symbol)
                self.symbol_types[symbol] = declared
                forbidden.add(symbol)
                if schema_name is not None:
                    field_parameters[function.constructor.symbols[schema_name]] = symbol
                if inferred_field is not None or schema_name is not None:
                    function.schema_parameters.add(symbol)
            function.parameters = tuple(parameters)
            function.symbols = tuple(symbols)
            function.schema_bindings = dict(field_parameters)
            if function.constructor is not None:
                function.type = constructor_result
            else:
                function.type = self.interface_type(module, result, scope, forbidden) if result is not None else DataType("Void")
            function.body = body
            if function.public:
                if result is not None:
                    self.check_public_source(module, result, function.constructor or owner)
                for parameter in p.description(params).children:
                    self.check_public_source(module, p.binding(parameter)[0], function.constructor or owner)
                exposed = [function.type, *(kind for _, kind, _ in function.parameters)]
                if receiver is not None:
                    exposed.append(receiver.type)
                elif function.owner is not None:
                    exposed.append(function.owner.type)
                for kind in exposed:
                    self.check_public_type(module, function.node, kind)
            if function.type.name in ("Sort", "SortU") and not function.generator:
                statements = p.description(body).children
                statement = statements[0] if len(statements) == 1 else None
                if statement is not None and p.description(statement).kind == "statement":
                    statement = p.description(statement).children[0]
                if statement is None or p.description(statement).kind != "return_stmt":
                    raise self.fail(module, body, "Type-producing functions must be pure single-return expressions")
                self.expression(module, p.description(statement).children[0], [scope], function.type)
                function.static_body = self.static_value(module, p.description(statement).children[0], [scope])
        finally:
            function.resolving = False

    def schema_field(self, spec: ClassSpec, module: Module, node: Node, declared: DataType,
                     name: str, bindings: dict[Static, Static], hint: str | None = None) -> str | None:
        candidates = ([hint] if hint in spec.fields else [name] if name in spec.fields
                      else [field for field, symbol in spec.symbols.items() if symbol not in bindings])
        matched = []
        for candidate in candidates:
            kind = replace_type(spec.fields[candidate][0], bindings)
            if not type_references(kind) & set(spec.symbols.values()) and self.same_type(module, node, declared, kind):
                matched.append(candidate)
        return matched[0] if len(matched) == 1 else None

    def validate_result_contracts(self) -> None:
        for spec in tuple(self.classes.values()):
            if not spec.constructors:
                continue
            for function in spec.constructors:
                result = self.normalize_type(function.module, function.node, function.type)
                inverse = {parameter: field for field, parameter in function.schema_bindings.items()}
                if type_references(result) & set(function.symbols) - inverse.keys():
                    raise self.fail(function.module, function.node, "Constructor result dependence must map to checked schema fields")
                result = replace_type(self.semantic(result), inverse)
                if spec.result_contract is None:
                    spec.result_contract = result
                elif not self.same_type(function.module, function.node, result, spec.result_contract):
                    raise self.fail(function.module, function.node,
                                    f"All constructors of '{spec.type}' must share one result contract: "
                                    f"expected {spec.result_contract}, got {result}")

    def check_public_type(self, module: Module, node: Node, kind: DataType) -> None:
        if kind.layout is not None:
            self.check_public_type(module, node, kind.layout)
        if kind.nominal and not self.classes[self.semantic(kind)].public:
            raise self.fail(module, node, f"Public signature exposes private type '{kind}'")
        if kind.domain is not None:
            self.check_public_type(module, node, kind.domain)
            self.check_public_type(module, node, kind.codomain)
        if kind.term is not None:
            self.check_public_static(module, node, kind.term)
            for term in type_references(kind):
                package, declaration_node, _ = term.value
                target = self.modules[package]
                for declaration in target.declarations.values():
                    if declaration.node is declaration_node and not declaration.public:
                        raise self.fail(module, node, "Public dependent signature exposes a private declaration")
                for spec in self.classes.values():
                    for name, (_, public, source) in spec.fields.items():
                        if spec.module is target and source is declaration_node and not public and name != spec.family_receiver:
                            raise self.fail(module, node, f"Public dependent signature uses private field '{name}'")

    def check_public_source(self, module: Module, node: Node, owner: ClassSpec | None = None) -> None:
        """Visibility is checked before transparent aliases erase source dependencies."""
        p = module.program
        pending, nodes, bound = [node], [], set()
        while pending:
            source = pending.pop()
            nodes.append(source)
            info = p.description(source)
            if info.kind == "arrow_type":
                left = p.type_node(info.children[0])
                if p.description(left).kind == "annotation":
                    spelling = self.path_expression(module, p.description(left).children[0])
                    if spelling is not None:
                        bound.add(spelling)
            pending.extend(info.children)
        for source in nodes:
            info = p.description(source)
            if info.kind not in ("variable", "named_type"):
                continue
            spelling = p.path(info.children[0])
            if spelling.split(".")[0] in bound:
                continue
            if owner is not None and spelling in owner.aliases and not owner.aliases[spelling][1]:
                raise self.fail(module, source, f"Public signature uses private TypeAlias '{spelling}'")
            components = spelling.split(".")
            for length in range(len(components), 0, -1):
                try:
                    declaration = self.resolve(module, ".".join(components[:length]), source)
                except LanguageError:
                    continue
                if not declaration.public:
                    raise self.fail(module, source, f"Public signature uses private declaration '{declaration.name}'")
                spec = declaration if isinstance(declaration, ClassSpec) else (
                    self.layout_class(self.variable_type(declaration)) if declaration.kind == "variable" else None
                )
                for member in components[length:]:
                    if spec is None:
                        break
                    if member in spec.aliases:
                        if not spec.aliases[member][1]:
                            raise self.fail(module, source, f"Public signature uses private TypeAlias '{spelling}'")
                        break
                    if member not in spec.fields:
                        break
                    template, public, _ = spec.fields[member]
                    if not public:
                        raise self.fail(module, source, f"Public signature uses private field '{member}'")
                    spec = self.layout_class(template)
                break

    def static_reference_type(self, term: Static) -> DataType | None:
        if term.kind == "ref":
            return self.symbol_types.get(term)
        if term.kind == "field":
            owner = self.static_reference_type(term.children[0])
            class_spec = self.layout_class(owner) if owner is not None else None
            return class_spec.fields[term.value][0] if class_spec is not None and term.value in class_spec.fields else None
        return None

    def check_public_static(self, module: Module, node: Node, term: Static) -> None:
        if term.kind == "field":
            owner = self.static_reference_type(term.children[0])
            class_spec = self.layout_class(owner) if owner is not None else None
            if class_spec is not None and not class_spec.fields[term.value][1]:
                raise self.fail(module, node, f"Public dependent signature uses private field '{term.value}'")
        if term.kind == "type":
            self.check_public_type(module, node, term.value)
        for child in term.children:
            self.check_public_static(module, node, child)

    def check_field_universe(self, module: Module, node: Node, class_spec: ClassSpec, kind: DataType, value_type: DataType) -> None:
        if class_spec.level == 0:
            return
        field_type = value_type if kind.name == "SortU" else kind
        level = self.universe_of(module, node, field_type)
        if level is None:
            raise self.fail(module, node, "A data class needs a bounded universe; use Sort(n) rather than an unbounded SortU constructor parameter")
        if level > class_spec.level:
            raise self.fail(module, node, f"Field requires Sort({level}), above class Sort({class_spec.level})")

    def contains_type(self, module: Module, node: Node, kind: DataType, target: DataType) -> bool:
        kind = self.normalize_type(module, node, kind)
        if self.same_type(module, node, self.semantic(kind), self.semantic(target)):
            return True
        if kind.domain is not None:
            return self.contains_type(module, node, kind.domain, target) or self.contains_type(module, node, kind.codomain, target)
        if kind.term is not None:
            return self.static_contains_type(module, node, kind.term, target)
        return False

    def static_contains_type(self, module: Module, node: Node, term: Static, target: DataType) -> bool:
        if term.kind == "type" and self.contains_type(module, node, term.value, target):
            return True
        return any(self.static_contains_type(module, node, child, target) for child in term.children)

    def proposition_projection(self, module: Module, node: Node, scopes) -> tuple[DataType, Static] | None:
        """Project immutable metadata from a type description, never from its proof."""
        spelling = self.path_expression(module, node)
        if spelling is None or "." not in spelling:
            return None
        parts = spelling.split(".")
        # A package-qualified ordinary declaration is not a field projection.
        for scope in reversed(scopes):
            if parts[0] in scope:
                declared, source = scope[parts[0]]
                if declared.name != "Sort" or (module.package, source) not in self.const_nodes:
                    return None
                if declared.erased or declared.layout is None:
                    raise self.fail(module, node, "A type-only view has no proposition layout metadata")
                owner = self.normalize_static(module, node, self.symbol(module, source, parts[0]))
                suffix = parts[1:]
                break
        else:
            for length in range(len(parts) - 1, 0, -1):
                try:
                    declaration = self.resolve(module, ".".join(parts[:length]), node)
                except LanguageError:
                    continue
                if declaration.kind != "variable" or self.variable_type(declaration).name != "Sort":
                    continue
                view = self.variable_type(declaration)
                if view.erased or view.layout is None:
                    raise self.fail(module, node, "A type-only view has no proposition layout metadata")
                self.static_declaration(declaration)
                owner = self.normalize_static(module, node, self.symbol(declaration.module, declaration.node, declaration.name))
                suffix = parts[length:]
                break
            else:
                return None
        if owner.kind != "type" or owner.value.name != "$generated":
            return None
        if len(suffix) != 1:
            raise self.fail(module, node, "Proposition metadata projections use one declared field at a time")
        proposition = self.propositions[owner.value]
        name = suffix[0]
        if name not in proposition.schema.fields:
            raise self.fail(module, node, f"Unknown proposition metadata field '{name}'")
        field_type, public, _ = proposition.schema.fields[name]
        if not public and not descendant(module.package, proposition.schema.module.package):
            raise self.fail(module, node, f"Private proposition metadata field '{name}'")
        replacements = {
            proposition.schema.symbols[field_name]: value
            for field_name, value in proposition.fields
        }
        value = dict(proposition.fields)[name]
        return self.normalize_type(module, node, replace_type(field_type, replacements)), value

    def generate_proposition(self, module: Module, node: Node, function: Function, values: tuple[Node, ...], scopes) -> DataType:
        self.check_function(function)
        if any(value.kind == "unresolved-field" for value in function.field_values.values()):
            raise self.fail(module, node, "Every generated proposition field requires an explicit stable value")
        substitutions = {
            symbol: self.static_value(module, value, scopes)
            for symbol, value in zip(function.symbols, values)
        }
        raw_fields = tuple(
            (name, replace_static(function.field_values[name], substitutions))
            for name in function.constructor.fields
        )
        frozen_fields = []
        for name, value in raw_fields:
            normalized = self.normalize_static(module, node, value)
            unresolved = references(normalized)
            if any((ref.value[0], ref.value[1]) not in self.const_nodes
                   or not self.value_semantics(self.symbol_types[ref])
                   or not self.symbol_types[ref].nominal
                   or ((ref.value[0], ref.value[1]) not in self.parameter_nodes
                       and not any(ref in spec.symbols.values() for spec in self.classes.values()
                                   if not spec.synthetic))
                   for ref in unresolved):
                raise self.fail(module, node, "Proposition generation requires statically established field information, not an unresolved runtime argument")
            frozen_fields.append(Static("fieldvalue", name, (normalized,)))
        result = self.intern_proposition(module, node, function.constructor,
                                        tuple((field.value, field.children[0]) for field in frozen_fields),
                                        raw_fields)
        self.generated_calls[module.package, node] = result
        self.type_values[module.package, node] = result
        return result

    def intern_proposition(self, module: Module, node: Node, schema: ClassSpec,
                           fields: tuple[tuple[str, Static], ...],
                           raw_fields: tuple[tuple[str, Static], ...] | None = None) -> DataType:
        identity = Static(
            "proposition",
            (schema.module.package, schema.node, schema.name),
            tuple(Static("fieldvalue", name, (value,)) for name, value in fields),
        )
        raw_fields = fields if raw_fields is None else raw_fields
        label = f"{schema.type}({', '.join(f'{name}={format_static(value)}' for name, value in raw_fields)})"
        generator = next(fn for fn in schema.constructors if fn.generator)
        level = self.semantic(generator.type).level
        result = DataType("$generated", nominal=True, term=identity, level=level, label=label)
        if result not in self.propositions:
            self.propositions[result] = Proposition(schema, raw_fields, node, module)
            self.classes[result] = ClassSpec(
                str(result), schema.module, schema.node,
                schema.public, "generated proposition", result,
                level=level, resolved=True, synthetic=True,
            )
        return result

    def lookup(self, module: Module, node: Node, scopes) -> tuple[DataType, Access]:
        p = module.program
        _, node = p.expression_layers(node)
        info = p.description(node)
        if info.kind == "member":
            base_type = self.expression(module, info.children[0], scopes)
            name = p.name(info.children[1])
            field_type = self.field_type(module, base_type, name, node)
            if type_references(field_type):
                owner = self.reference_value(module, info.children[0], scopes)
                field_type = self.field_type(module, base_type, name, node, owner)
            module.types[node] = field_type
            return field_type, Access("", None, (name,))
        if info.kind not in ("variable", "named_type"):
            raise self.fail(module, node, "Assignment target must be a variable or field")
        path = p.path(info.children[0]).split(".")
        for scope in reversed(scopes):
            if path[0] in scope:
                kind, declaration = scope[path[0]]
                access = Access(path[0], None, tuple(path[1:]))
                module.bindings[node] = declaration
                owner = self.symbol(module, declaration, path[0])
                break
        else:
            found = None
            for length in range(len(path), 0, -1):
                try:
                    candidate = self.resolve(module, ".".join(path[:length]), node)
                except LanguageError:
                    continue
                if candidate.kind == "variable":
                    found = candidate, length
                    break
                if length == len(path):
                    raise self.fail(module, node, f"'{'.'.join(path)}' is not a variable")
            if found is None:
                raise self.fail(module, node, f"Unknown variable '{'.'.join(path)}'")
            candidate, length = found
            kind = self.variable_type(candidate)
            access = Access(candidate.name, candidate, tuple(path[length:]))
            owner = self.symbol(candidate.module, candidate.node, candidate.name)
            if candidate.module is module:
                module.bindings[node] = candidate.node
        for field_name in access.fields:
            kind = self.field_type(module, kind, field_name, node, owner)
            owner = Static("field", field_name, (owner,))
        self.access[module.package, node] = access
        module.types[node] = kind
        return kind, access

    def reference_value(self, module: Module, node: Node, scopes) -> Static:
        p = module.program
        _, node = p.expression_layers(node)
        info = p.description(node)
        if info.kind == "member":
            return Static("field", p.name(info.children[1]), (self.reference_value(module, info.children[0], scopes),))
        if info.kind in ("variable", "named_type"):
            parts = p.path(info.children[0]).split(".")
            for scope in reversed(scopes):
                if parts[0] in scope:
                    result = self.symbol(module, scope[parts[0]][1], parts[0])
                    suffix = parts[1:]
                    break
            else:
                for length in range(len(parts), 0, -1):
                    try:
                        declaration = self.resolve(module, ".".join(parts[:length]), node)
                    except LanguageError:
                        continue
                    if declaration.kind == "variable":
                        result = self.symbol(declaration.module, declaration.node, declaration.name)
                        suffix = parts[length:]
                        break
                else:
                    raise self.fail(module, node, "Dependent field access requires an explicit instance reference")
            for name in suffix:
                result = Static("field", name, (result,))
            return result
        return self.static_value(module, node, scopes)

    def field_type(self, module, kind, name, node, owner: Static | None = None):
        kind = self.normalize_type(module, node, kind)
        class_spec = self.layout_class(kind)
        if kind.erased:
            raise self.fail(module, node, "A type-only @@ view has no accessible layout fields")
        if class_spec is None or name not in class_spec.fields:
            raise self.fail(module, node, f"Unknown field '{name}' on {kind}")
        if not class_spec.public and not descendant(module.package, class_spec.module.package):
            raise self.fail(module, node, f"Private layout '{class_spec.type}'")
        result, public, _ = class_spec.fields[name]
        if not public and not descendant(module.package, class_spec.module.package):
            raise self.fail(module, node, f"Private field '{name}'")
        if (self.proof_type(module, node, kind) or class_spec.level == 0) and (
            self.active_constructor is None or self.active_constructor.constructor is not class_spec
        ):
            raise self.fail(module, node, "Prop class fields are opaque outside their constructors (no unrestricted data extraction)")
        if class_spec.family_receiver is not None and self.semantic(kind).name == "$generated":
            result = replace_type(result, {
                class_spec.symbols[class_spec.family_receiver]:
                    Static("type", self.semantic(kind)),
            })
        if owner is not None:
            replacements = {
                symbol: Static("field", field_name, (owner,))
                for field_name, symbol in class_spec.symbols.items()
            }
            if self.active_constructor and owner == self.symbol(module, self.active_constructor.node, "this"):
                if name not in self.initialized:
                    raise self.fail(module, node, f"Constructor reads field '{name}' before initialization")
                replacements.update({
                    class_spec.symbols[field_name]: value for field_name, value in self.initialized.items()
                })
            result = replace_type(result, replacements)
        return self.normalize_type(module, node, result)

    def path_expression(self, module: Module, node: Node) -> str | None:
        p = module.program
        _, node = p.expression_layers(node)
        info = p.description(node)
        return p.path(info.children[0]) if info.kind in ("variable", "named_type") else None

    def expression(self, module: Module, node: Node, scopes, expected: DataType | None = None) -> DataType:
        p = module.program
        if expected is not None:
            expected = self.normalize_type(module, node, expected)
        layers, node = p.expression_layers(node)
        args, kind = p.description(node).children, p.description(node).kind
        if kind == "integer":
            result = expected if expected and expected.name in ("Int", "Float") and not expected.nominal else DataType("Int")
        elif kind == "decimal":
            result = DataType("Float")
        elif kind == "boolean":
            result = DataType("Bool")
        elif kind == "string":
            result = DataType("String")
        elif kind == "nil_literal":
            if expected is None or not expected.nominal:
                raise self.fail(module, node, "nil requires an expected class type")
            self.allow_creation(module, node, expected, nil=True)
            self.check_default(module, node, expected, set())
            result = expected
        elif kind in ("variable", "named_type"):
            name = p.path(args[0])
            metadata = self.proposition_projection(module, node, scopes)
            if metadata is not None:
                result = metadata[0]
                module.types[node] = result
                for layer in layers:
                    module.types[layer] = result
                if expected is not None and not self.fits(module, node, result, expected):
                    wanted = f"{self.semantic(expected)} (type-only {expected})" if expected.erased else str(expected)
                    raise self.fail(module, node, f"Expected {wanted}, got {result}")
                return result
            if name == "this" and self.active_constructor and len(self.initialized) != len(self.active_constructor.constructor.fields):
                raise self.fail(module, node, "An unfinished constructor instance cannot escape")
            if name == "this" and self.active_constructor and (
                self.active_constructor.generator or self.active_constructor.constructor.target is not None
            ):
                raise self.fail(module, node, "Use return this to finish this construction; its internal schema object cannot escape")
            native = None if name in module.declarations else self.native_type(name)
            local = any(name.split(".")[0] in scope for scope in scopes)
            declaration = None
            if not local and native is None:
                try:
                    declaration = self.resolve(module, name, node)
                except LanguageError:
                    pass
            if native is not None or isinstance(declaration, ClassSpec):
                if isinstance(declaration, ClassSpec):
                    self.resolve_class(declaration)
                value = native if native is not None else declaration.type
                if isinstance(declaration, ClassSpec) and declaration.target is not None:
                    value = declaration.target
                self.type_values[module.package, node] = value
                level = self.universe_of(module, node, value)
                if value.name == "SortU":
                    raise self.fail(module, node, "SortU is a native checking marker, not a first-class type of all universes")
                result = DataType("Sort", level=level) if level is not None else DataType("SortU")
            elif isinstance(declaration, Function):
                self.resolve_signature(declaration)
                self.function_values[module.package, node] = declaration
                result = declaration.signature()
            else:
                result, _ = self.lookup(module, node, scopes)
        elif kind == "member":
            result, _ = self.lookup(module, node, scopes)
        elif kind in ("sort", "sort_type", "arrow_type", "layout_type", "erased_type"):
            value = self.elaborate_type(module, node, scopes)
            self.type_values[module.package, node] = value
            level = self.universe_of(module, node, value)
            result = DataType("Sort", level=level) if level is not None else DataType("SortU")
        elif kind == "annotation":
            declared = self.elaborate_type(module, args[1], scopes)
            self.expression(module, args[0], scopes, declared)
            result = declared
        elif kind == "class_literal":
            spelling = self.path_expression(module, args[0])
            if spelling is None:
                raise self.fail(module, node, "Class literal requires a type name")
            class_spec = self.resolve(module, spelling, node)
            if not isinstance(class_spec, ClassSpec):
                raise self.fail(module, node, f"'{spelling}' is not a class")
            self.allow_creation(module, node, class_spec.type)
            given = {}
            replacements = {}
            defaults = {}
            initializers = p.description(args[1]).children
            supplied = {}
            for initializer in initializers:
                name_node, value = p.description(initializer).children
                name = p.name(name_node)
                if name in supplied:
                    raise self.fail(module, initializer, f"Duplicate initializer '{name}'")
                if name not in class_spec.fields:
                    raise self.fail(module, initializer, f"Unknown field '{name}'")
                supplied[name] = initializer
            if class_spec.dependent and list(supplied) != [name for name in class_spec.fields if name in supplied]:
                raise self.fail(module, node, "Dependent class initializers must follow field declaration order")
            for name, (template, public, field_node) in class_spec.fields.items():
                initializer = supplied.get(name)
                if initializer is None:
                    default_type = self.normalize_type(module, node, replace_type(template, replacements))
                    self.check_default(module, node, default_type, set())
                    defaults[name] = default_type
                    continue
                name_node, value = p.description(initializer).children
                if not public and not descendant(module.package, class_spec.module.package):
                    raise self.fail(module, initializer, f"Private field '{name}'")
                field_type = replace_type(template, replacements)
                actual = self.expression(module, value, scopes, field_type)
                self.check_field_universe(module, value, class_spec, self.normalize_type(module, value, field_type), actual)
                given[name] = value
                if name in class_spec.const_fields:
                    replacements[class_spec.symbols[name]] = self.static_value(module, value, scopes)
            self.literals[module.package, node] = class_spec
            self.literal_defaults[module.package, node] = defaults
            result = class_spec.type
        elif kind == "call":
            result = self.check_call(module, node, scopes)
        elif kind == "unary":
            operator = p.text(args[0])
            target = DataType("Bool") if operator == "!" else expected if expected and expected.name in NUMBERS else None
            result = self.expression(module, args[1], scopes, target)
            if operator != "!" and (result.nominal or result.name not in NUMBERS):
                raise self.fail(module, node, "Unary arithmetic requires a numeric type")
        elif kind == "binary":
            operator = p.text(args[1])
            left_hint = expected if expected and expected.name in NUMBERS else None
            _, left_node = p.expression_layers(args[0])
            _, right_node = p.expression_layers(args[2])
            if p.description(left_node).kind in ("integer", "nil_literal") and p.description(right_node).kind not in ("integer", "nil_literal"):
                right_type = self.expression(module, args[2], scopes)
                left = self.expression(module, args[0], scopes, right_type)
                right = right_type
            else:
                left = self.expression(module, args[0], scopes, left_hint)
                equality = operator in ("==", "!=")
                right_hint = (replace(self.semantic(left), erased=True) if equality else left)
                if equality and left.nominal and p.description(right_node).kind != "nil_literal":
                    right_hint = None
                right = self.expression(module, args[2], scopes, right_hint)
                if equality and right_hint is None:
                    right_contract = self.classes.get(self.semantic(right))
                    if right_contract is not None and right_contract.abstract:
                        compatible = self.fits(module, node, left, right)
                    else:
                        compatible = self.fits(module, node, right, replace(self.semantic(left), erased=True))
                    if not compatible:
                        raise self.fail(module, node, f"Expected {self.semantic(left)}, got {right}")
            if operator in ("&&", "||", "&", "|"):
                if not self.same_type(module, node, left, DataType("Bool")) or not self.same_type(module, node, right, left):
                    raise self.fail(module, node, "Boolean operators require Bool operands")
                result = DataType("Bool")
            elif operator in ("==", "!="):
                result = DataType("Bool")
            elif operator == "+" and not left.nominal and left.name == "String":
                result = left
            else:
                if left.nominal or left.name not in NUMBERS:
                    raise self.fail(module, node, "Arithmetic/comparison requires numeric operands")
                result = DataType("Bool") if operator in ("<", ">", "<=", ">=") else left
        else:
            raise self.fail(module, node, f"Not a runtime expression: {kind}")
        if expected is not None and not self.fits(module, node, result, expected):
            wanted = f"{self.semantic(expected)} (type-only {expected})" if expected.erased else str(expected)
            raise self.fail(module, node, f"Expected {wanted}, got {result}")
        if self.proof_type(module, node, result):
            function = self.function_values.get((module.package, node))
            if function is not None:
                self.proof_functions[function.module.package, function.node] = function
        module.types[node] = result
        for layer in layers:
            module.types[layer] = result
        return result

    def check_call(self, module: Module, node: Node, scopes) -> DataType:
        p = module.program
        target, arguments_node = p.description(node).children
        values = p.description(arguments_node).children
        family = self.family_call(module, node, target, scopes)
        if family is not None:
            receiver_node, _ = family
            self.family_receivers[module.package, node] = receiver_node
            values = (receiver_node, *values)
        spelling = self.path_expression(module, target)
        metadata_callable = family is None and self.proposition_projection(module, target, scopes) is not None
        local = spelling is not None and any(spelling.split(".")[0] in scope for scope in scopes)
        declaration = None
        if spelling is not None and not local and (spelling not in TYPE_NAMES or spelling in module.declarations):
            try:
                declaration = self.resolve(module, spelling, node)
            except LanguageError:
                pass
        function = family[1] if family is not None else declaration if isinstance(declaration, Function) else None
        if isinstance(declaration, ClassSpec):
            function = self.constructor_functions.get((declaration.type, ""))
            if function is None:
                if len(values) != 1 or p.description(p.expression_layers(values[0])[1]).kind != "nil_literal":
                    raise self.fail(module, node, f"No unnamed constructor for '{declaration.type}'; call a declared named constructor")
                self.allow_creation(module, node, declaration.type, nil=True)
                self.expression(module, values[0], scopes, declaration.type)
                self.calls[module.package, node] = "typed-nil"
                return declaration.type
        if spelling in BUILTINS and declaration is None:
            if len(values) != 1:
                raise self.fail(module, node, f"{spelling} expects one argument")
            actual = self.expression(module, values[0], scopes)
            if actual.nominal or actual.name not in NUMBERS or spelling not in NUMBERS:
                raise self.fail(module, node, "Numeric conversions require numeric scalar types")
            self.calls[module.package, node] = spelling
            return DataType(spelling)
        receiver = None
        receiver_type = None
        method_name = None
        if function is None and spelling and "." in spelling and not metadata_callable:
            prefix, method_name = spelling.rsplit(".", 1)
            type_declaration = None
            if not local:
                try:
                    type_declaration = self.resolve(module, prefix, node)
                except LanguageError:
                    pass
            if isinstance(type_declaration, ClassSpec):
                function = self.constructor_functions.get((type_declaration.type, method_name))
                if function is None:
                    raise self.fail(module, node, f"Unknown constructor '{spelling}'")
            else:
                receiver_type = self.path_type(module, prefix, target, scopes)
                receiver_contract = self.classes.get(self.semantic(receiver_type))
                function = self.methods.get((self.semantic(receiver_type), method_name)) if (
                    not receiver_type.erased or receiver_contract is not None and receiver_contract.abstract
                ) else None
                receiver = prefix
        elif function is None and spelling is None:
            _, base = p.expression_layers(target)
            member = p.description(base)
            if member.kind == "member":
                receiver_type = self.expression(module, member.children[0], scopes)
                method_name = p.name(member.children[1])
                receiver_contract = self.classes.get(self.semantic(receiver_type))
                function = self.methods.get((self.semantic(receiver_type), method_name)) if (
                    not receiver_type.erased or receiver_contract is not None and receiver_contract.abstract
                ) else None
                receiver = member.children[0]
        receiver_spec = self.layout_class(receiver_type) if receiver_type is not None else None
        if function is None and method_name == "Copy" and receiver_spec is not None:
            if values:
                raise self.fail(module, node, "Copy() expects no arguments")
            class_spec = receiver_spec
            if class_spec.abstract:
                raise self.fail(module, node, "An abstract view only exposes its required methods; Copy is not implicit")
            if class_spec.constructors or class_spec.level == 0 or self.semantic(receiver_type) != class_spec.type:
                raise self.fail(module, node, "Constructor-controlled/Prop classes require an explicit checked Copy method")
            self.calls[module.package, node] = "implicit-copy"
            self.receivers[module.package, node] = receiver
            return receiver_type
        if function is not None:
            self.resolve_signature(function)
            if not self.visible(module, function):
                raise self.fail(module, node, f"Private or unimported function/method '{function.call_name()}'")
            if function.contract and 0 < len(values) < len(function.parameters):
                callable_type = self.expression(module, target, scopes)
                for value in values:
                    self.expression(module, value, scopes, callable_type.domain)
                    substitutions = {}
                    if callable_type.binder in type_references(callable_type.codomain):
                        substitutions[callable_type.binder] = self.static_value(module, value, scopes)
                    callable_type = replace_type(callable_type.codomain, substitutions)
                self.calls[module.package, node] = "function-value"
                return self.normalize_type(module, node, callable_type)
            if len(values) != len(function.parameters):
                raise self.fail(module, node, f"'{function.call_name()}' expects {len(function.parameters)} arguments, got {len(values)}")
            substitutions = {}
            if receiver is not None:
                self.receivers[module.package, node] = receiver
                this_symbol = self.symbol(function.module, function.node, "this")
                if this_symbol in type_references(function.type) or any(
                    this_symbol in type_references(kind) for _, kind, _ in function.parameters
                ):
                    if isinstance(receiver, str):
                        substitutions[this_symbol] = self.static_path(module, receiver, target, scopes)
                    else:
                        substitutions[this_symbol] = self.static_value(module, receiver, scopes)
            for index, (value, (_, kind, _), symbol) in enumerate(zip(values, function.parameters, function.symbols)):
                expected = replace_type(kind, substitutions)
                if isinstance(value, str):
                    actual = self.path_type(module, value, target, scopes)
                    if not self.fits(module, node, actual, expected):
                        raise self.fail(module, node, f"Expected {expected}, got {actual}")
                else:
                    self.expression(module, value, scopes, expected)
                remaining = type_references(function.type)
                for _, later_type, _ in function.parameters[index + 1:]:
                    remaining |= type_references(later_type)
                if symbol in remaining:
                    substitutions[symbol] = (self.static_path(module, value, node, scopes)
                                             if isinstance(value, str) else self.static_value(module, value, scopes))
            self.calls[module.package, node] = function
            if function.constructor:
                self.check_function(function)
            if function.generator:
                self.generate_proposition(module, node, function, values, scopes)
                return function.type
            result = self.normalize_type(module, node, replace_type(function.type, substitutions))
            if self.proof_type(module, node, result):
                self.proof_functions[function.module.package, function.node] = function
            return result

        # A parameter/local/field can hold a function without naming a declaration.
        receiver_layout = self.layout_class(receiver_type) if receiver_type is not None else None
        field_callable = receiver_layout is not None and method_name in receiver_layout.fields
        if spelling is not None and declaration is None and not local and not field_callable and not metadata_callable:
            raise self.fail(module, node, f"Unknown function or method '{spelling}'")
        callable_type = self.normalize_type(module, node, self.expression(module, target, scopes))
        if callable_type.name == "Function0":
            if values:
                raise self.fail(module, node, "A zero-argument function value expects no arguments")
            self.calls[module.package, node] = "function-value"
            return callable_type.codomain
        if callable_type.domain is None:
            raise self.fail(module, node, f"Variable '{spelling or 'expression'}' is not callable")
        for value in values:
            if callable_type.domain is None:
                raise self.fail(module, node, "Too many arguments for function value")
            self.expression(module, value, scopes, callable_type.domain)
            substitutions = {}
            if callable_type.binder is not None and callable_type.binder in type_references(callable_type.codomain):
                substitutions[callable_type.binder] = self.static_value(module, value, scopes)
            callable_type = self.normalize_type(module, node, replace_type(callable_type.codomain, substitutions))
        if not values:
            raise self.fail(module, node, "A function value requires an argument")
        self.calls[module.package, node] = "function-value"
        return callable_type

    def family_call(self, module: Module, node: Node, target: Node, scopes):
        p = module.program
        info = p.description(p.type_node(target))
        spelling = self.path_expression(module, target)
        if info.kind == "member":
            receiver, name_node = info.children
            name = p.name(name_node)
            receiver_type = self.expression(module, receiver, scopes)
        elif spelling is not None and "." in spelling:
            receiver, name = spelling.rsplit(".", 1)
            local = any(receiver.split(".")[0] in scope for scope in scopes)
            if not local:
                declaration = None
                try:
                    declaration = self.resolve(module, receiver, target)
                except LanguageError:
                    return None
                if isinstance(declaration, ClassSpec):
                    if declaration.family_cases and not declaration.synthetic and name in declaration.family_cases:
                        raise self.fail(module, node, "Select a family receiver explicitly with Family.cls(A,B).case(...) or P.case(...)")
                    if declaration.family_evidence is not None:
                        evidence = declaration.module.declarations[declaration.family_evidence]
                        if (evidence.type, name) in self.constructor_functions:
                            raise self.fail(module, node, "Select a family receiver explicitly: P.Evidance(h) or Family(A,B).Evidance(h)")
                    return None
                if declaration.kind not in ("variable", "alias"):
                    return None
            receiver_type = self.path_type(module, receiver, target, scopes)
        else:
            return None
        schema = self.layout_class(receiver_type)
        if schema is None or not (schema.family_evidence or schema.family_cases) or self.semantic(receiver_type).name != "Sort":
            return None
        if schema.family_cases:
            layout = schema.family_cases.get(name)
            if layout is None:
                if name in schema.fields or name in schema.aliases:
                    return None
                raise self.fail(module, node, f"Unknown family construction case '{name}'")
            evidence = schema.module.declarations[layout]
            function = self.constructor_functions.get((evidence.type, ""))
        else:
            evidence = schema.module.declarations[schema.family_evidence]
            function = self.constructor_functions.get((evidence.type, name))
        if function is None:
            if name in schema.fields or name in schema.aliases:
                return None
            raise self.fail(module, node, f"Unknown family instance constructor '{name}'")
        if isinstance(receiver, str):
            term = self.static_path(module, receiver, node, scopes)
        else:
            term = self.static_value(module, receiver, scopes)
        self.family_receiver_terms[module.package, node] = term
        return receiver, function

    def check_family_case(self, module, node, layout, semantic, spelling, scopes):
        schema = layout.module.declarations[layout.family_schema]
        if schema.synthetic:
            if not self.same_type(module, node, semantic, schema.type):
                raise self.fail(module, node, "Case layout belongs to a different semantic family")
            return
        parameter_type = self.symbol_types.get(semantic.term) if semantic.name == "$type" else None
        matches = (
            semantic.name == "$generated" and self.propositions[semantic].schema is schema
            or parameter_type is not None and parameter_type.layout == schema.type
        )
        if not matches:
            raise self.fail(module, node, "Case layout requires a selected instance of its own family")
        if spelling is not None and "." in spelling:
            prefix = spelling.rsplit(".", 1)[0]
            local = any(prefix.split(".")[0] in scope for scope in scopes)
            owner = None if local else self.resolve(module, prefix, node)
            if local or not isinstance(owner, ClassSpec):
                term = self.normalize_static(module, node, self.static_path(module, prefix, node, scopes))
                selected = term.value if term.kind == "type" else DataType("$type", term=term, level=semantic.level)
                if not self.same_type(module, node, selected, semantic):
                    raise self.fail(module, node, "Case receiver selects a different family instance")

    def call_arguments(self, module: Module, node: Node):
        arguments = module.program.description(module.program.description(node).children[1]).children
        receiver = self.family_receivers.get((module.package, node))
        return arguments if receiver is None else (receiver, *arguments)

    def call_static_argument(self, module: Module, node: Node, argument: Node | str, scopes) -> Static:
        return (self.static_path(module, argument, node, scopes) if isinstance(argument, str)
                else self.static_value(module, argument, scopes))

    def static_path(self, module: Module, spelling: str, node: Node, scopes) -> Static:
        parts = spelling.split(".")
        for scope in reversed(scopes):
            if parts[0] in scope:
                kind, declaration = scope[parts[0]]
                key = module.package, declaration
                if key in self.parameter_nodes:
                    self.const_nodes.add(key)
                if key not in self.const_nodes:
                    raise self.fail(module, node, f"Type dependency '{parts[0]}' must be const")
                result = self.symbol(module, declaration, parts[0])
                suffix = parts[1:]
                break
        else:
            for length in range(len(parts), 0, -1):
                try:
                    declaration = self.resolve(module, ".".join(parts[:length]), node)
                except LanguageError:
                    continue
                if declaration.kind == "variable":
                    if (declaration.module.package, declaration.node) not in self.const_nodes:
                        raise self.fail(module, node, "Dependent receiver must be const")
                    kind = self.variable_type(declaration)
                    result = self.symbol(declaration.module, declaration.node, declaration.name)
                    suffix = parts[length:]
                    break
            else:
                raise self.fail(module, node, "Unknown dependent receiver")
        for name in suffix:
            class_spec = self.layout_class(kind)
            if class_spec is None:
                raise self.fail(module, node, "A type-only view cannot project a layout dependency")
            if name not in class_spec.const_fields:
                raise self.fail(module, node, f"Type dependency field '{name}' must be const")
            kind = self.field_type(module, kind, name, node, result)
            result = Static("field", name, (result,))
        self.record_interface_read(result)
        return result

    def allow_creation(self, module: Module, node: Node, kind: DataType, *, nil=False) -> None:
        contract = self.classes.get(self.semantic(kind))
        if contract is not None and contract.abstract:
            raise self.fail(module, node, "Abstract classes cannot be constructed, defaulted, or nil-initialized")
        class_spec = self.classes[self.semantic(kind)]
        if not class_spec.public and not descendant(module.package, class_spec.module.package):
            raise self.fail(module, node, f"Private construction layout '{class_spec.type}'")
        if class_spec.kind == "semantic type" or kind.layout not in (None, self.semantic(kind)):
            raise self.fail(module, node, f"'{kind}' requires an explicit construction rule; defaults and nil are forbidden")
        if class_spec.level == 0 or class_spec.constructors:
            raise self.fail(module, node, f"'{kind}' requires a declared constructor; direct fields, defaults, nil and automatic proof introduction are forbidden")
        if nil and class_spec.dependent:
            raise self.fail(module, node, "Typed nil is not available for dependent classes without a complete initialization")

    def check_default(self, module: Module, node: Node, kind: DataType, visited: set[DataType]) -> None:
        kind = self.normalize_type(module, node, kind)
        if kind in visited:
            return
        if kind.nominal:
            self.allow_creation(module, node, kind, nil=True)
            visited.add(kind)
            for field_type, _, _ in self.classes[self.semantic(kind)].fields.values():
                self.check_default(module, node, field_type, visited)
        elif kind.name not in BUILTINS:
            raise self.fail(module, node, f"'{kind}' has no automatic default; initialize it explicitly")

    def constructor_assignment(self, module: Module, node: Node, target: Node, value: Node, scopes) -> bool:
        if self.active_constructor is None:
            return False
        spelling = self.path_expression(module, target)
        if spelling is None or not spelling.startswith("this.") or spelling.count(".") != 1:
            return False
        function = self.active_constructor
        class_spec = function.constructor
        name = spelling.split(".")[1]
        if name not in class_spec.fields:
            raise self.fail(module, target, f"Unknown constructor field '{name}'")
        if name in self.initialized:
            if name in class_spec.const_fields:
                raise self.fail(module, target, f"Const field '{name}' is already initialized")
            return False
        expected_name = list(class_spec.fields)[len(self.initialized)]
        if name != expected_name:
            raise self.fail(module, target, f"Initialize constructor field '{expected_name}' before '{name}'")
        substitutions = {class_spec.symbols[field_name]: item for field_name, item in self.initialized.items()}
        expected = replace_type(class_spec.fields[name][0], substitutions)
        actual = self.expression(module, value, scopes, expected)
        if name != class_spec.family_receiver:
            self.check_field_universe(module, value, class_spec, self.normalize_type(module, value, expected), actual)
        determines_type = any(class_spec.symbols[name] in type_references(field_type) for field_type, _, _ in class_spec.fields.values())
        item = (
            self.static_value(module, value, scopes)
            if name in class_spec.const_fields and (determines_type or self.can_capture_static(module, value, scopes))
            else Static("unresolved-field", name)
        )
        self.initialized[name] = item
        target = module.program.expression_layers(target)[1]
        self.access[module.package, target] = Access("this", None, (name,))
        module.types[target] = expected
        return True

    def const_target(self, module: Module, target: Node, scopes) -> None:
        p = module.program
        _, target = p.expression_layers(target)
        info = p.description(target)
        if info.kind == "member":
            owner = self.expression(module, info.children[0], scopes)
            name = p.name(info.children[1])
            if name in self.layout_class(owner).const_fields:
                raise self.fail(module, target, f"Cannot reassign const field '{name}' through any alias")
            return
        parts = p.path(info.children[0]).split(".")
        access = self.access[module.package, target]
        if access.fields:
            owner_type = self.path_type(module, ".".join(parts[:-1]), target, scopes)
            if parts[-1] in self.layout_class(owner_type).const_fields:
                raise self.fail(module, target, f"Cannot reassign const field '{parts[-1]}' through any alias")
        else:
            if access.declaration is not None:
                key = access.declaration.module.package, access.declaration.node
            else:
                declaration = next(scope[access.name][1] for scope in reversed(scopes) if access.name in scope)
                key = module.package, declaration
            if key in self.const_nodes:
                raise self.fail(module, target, f"Cannot reassign const/type-dependent binding '{access.name}'")

    def path_type(self, module, spelling, node, scopes):
        parts = spelling.split(".")
        for scope in reversed(scopes):
            if parts[0] in scope:
                kind = scope[parts[0]][0]
                owner = self.symbol(module, scope[parts[0]][1], parts[0])
                suffix = parts[1:]
                break
        else:
            for length in range(len(parts), 0, -1):
                try:
                    declaration = self.resolve(module, ".".join(parts[:length]), node)
                except LanguageError:
                    continue
                if declaration.kind == "variable":
                    kind, suffix = self.variable_type(declaration), parts[length:]
                    owner = self.symbol(declaration.module, declaration.node, declaration.name)
                    break
            else:
                raise self.fail(module, node, f"Unknown receiver '{spelling}'")
        for name in suffix:
            kind = self.field_type(module, kind, name, node, owner)
            owner = Static("field", name, (owner,))
        return kind

    def statement(self, module, node, scopes, returns=None, *, top=False):
        p = module.program
        info = p.description(node)
        if info.kind == "statement":
            return self.statement(module, info.children[0], scopes, returns, top=top)
        if info.kind == "const_declaration":
            inner, _ = self.declaration_node(module, node)
            self.const_nodes.add((module.package, inner))
            return self.statement(module, inner, scopes, returns, top=top)
        args, kind = info.children, info.kind
        if kind == "type_alias" and not top:
            name = p.name(args[0])
            if name in scopes[-1] or name in TYPE_NAMES or name == "this":
                raise self.fail(module, node, f"Duplicate or reserved alias '{name}'")
            value = self.elaborate_type(module, args[1], scopes)
            level = self.universe_of(module, node, value)
            symbol = self.symbol(module, node, name)
            declared = DataType("Sort", level=level)
            self.symbol_types[symbol] = declared
            self.static_values[symbol] = Static("type", value)
            self.const_nodes.add((module.package, node))
            self.alias_nodes.add((module.package, node))
            scopes[-1][name] = declared, node
            module.types[node] = declared
            module.annotations[node] = {"alias": True, "name": name, "definition": str(value)}
            return False
        if kind in ("type_alias", "define_decl"):
            return False
        if kind == "declaration":
            name, declared = p.name(args[1]), self.elaborate_type(module, args[0], scopes)
            if not top and (name in scopes[-1] or name == "this" or name in TYPE_NAMES):
                raise self.fail(module, node, f"Duplicate declaration or reserved name '{name}'")
            if len(args) == 3:
                self.expression(module, args[2], scopes, declared)
                if (module.package, node) in self.const_nodes and self.can_capture_static(module, args[2], scopes):
                    reference = self.symbol(module, node, name)
                    value = self.static_value(module, args[2], scopes)
                    self.static_values[reference] = value
            elif declared.nominal:
                self.allow_creation(module, node, declared)
                class_spec = self.classes[self.semantic(declared)]
                if class_spec.constructors or class_spec.level == 0:
                    raise self.fail(module, node, "Default creation cannot bypass a constructor or introduce a proof")
                for field_type, _, _ in class_spec.fields.values():
                    self.check_default(module, node, field_type, set())
            elif declared.name not in BUILTINS:
                raise self.fail(module, node, f"'{declared}' requires an explicit initializer")
            elif (module.package, node) in self.const_nodes:
                default = self.default_value(declared)
                self.static_values[self.symbol(module, node, name)] = Static("literal", default)
            if not top:
                scopes[-1][name] = declared, node
            self.symbol_types[self.symbol(module, node, name)] = declared
            module.types[node] = declared
        elif kind == "assignment":
            if self.proposition_projection(module, args[0], scopes) is not None:
                raise self.fail(module, args[0], "Generated proposition metadata is immutable")
            if self.constructor_assignment(module, node, args[0], args[1], scopes):
                return False
            declared, _ = self.lookup(module, args[0], scopes)
            _, target = p.expression_layers(args[0])
            access = self.access.get((module.package, target))
            if access and access.name == "this" and not access.fields:
                raise self.fail(module, node, "this cannot be reassigned")
            self.const_target(module, args[0], scopes)
            self.expression(module, args[1], scopes, declared)
        elif kind in ("print_stmt", "expression_statement"):
            self.expression(module, args[0], scopes)
        elif kind == "require_stmt":
            self.expression(module, args[0], scopes, DataType("Bool"))
        elif kind == "match_stmt":
            if self.active_constructor and len(self.initialized) != len(self.active_constructor.constructor.fields):
                raise self.fail(module, node, "Initialize constructor fields before matching")
            subject = self.expression(module, args[0], scopes)
            semantic = self.semantic(subject)
            if not semantic.nominal or self.proof_type(module, node, semantic):
                raise self.fail(module, node, "match requires nominal data, never a proof or native scalar")
            for function in self.functions:
                self.resolve_signature(function)
            alternatives = {
                fn.constructor.type: fn.constructor for fn in self.functions
                if fn.constructor is not None and not fn.generator
                and self.same_type(module, node, self.semantic(fn.type), semantic)
            }
            family = self.propositions[semantic].schema if semantic.name == "$generated" else None
            if family is not None and family.family_cases:
                alternatives.update({spec.type: spec for name in family.family_cases.values()
                                     for spec in (family.module.declarations[name],)})
            spec = self.classes.get(semantic)
            if spec is not None and not spec.synthetic and not spec.constructors and spec.level != 0:
                alternatives[spec.type] = spec
            if not alternatives:
                raise self.fail(module, node, "match requires registered data construction layouts")
            seen, branch_returns = set(), []
            for case in args[1:]:
                path, binding, block = p.description(case).children
                layout = self.resolve(module, p.path(path), path)
                if not isinstance(layout, ClassSpec) or layout.type not in alternatives:
                    raise self.fail(module, case, "Case is not a construction layout of the subject's semantic type")
                if layout.family_case is not None:
                    self.check_family_case(module, case, layout, semantic, p.path(path), scopes)
                if layout.type in seen:
                    raise self.fail(module, case, "Duplicate case layout")
                builders = [fn for fn in layout.constructors
                            if layout.family_receiver is not None
                            or self.same_type(module, node, self.semantic(fn.type), semantic)]
                if builders and not any(self.visible(module, fn) for fn in builders):
                    raise self.fail(module, case, "Case requires a visible construction rule")
                seen.add(layout.type)
                name = p.name(binding)
                if name in TYPE_NAMES or name == "this":
                    raise self.fail(module, binding, "Reserved case binding")
                view = replace(semantic, layout=layout.type)
                self.cases[module.package, case] = layout
                self.const_nodes.add((module.package, case))
                self.symbol_types[self.symbol(module, case, name)] = view
                module.types[case] = view
                module.annotations[case] = {"caseLayout": str(layout.type), "caseBinding": name}
                scopes.append({name: (view, case)})
                try:
                    guaranteed = False
                    for statement in p.description(block).children:
                        guaranteed = self.statement(module, statement, scopes, returns) or guaranteed
                    branch_returns.append(guaranteed)
                finally:
                    scopes.pop()
            if seen != alternatives.keys():
                missing = ", ".join(str(layout) for layout in alternatives.keys() - seen)
                raise self.fail(module, node, f"Nonexhaustive match; missing layouts: {missing}")
            module.annotations[node] = {"exhaustive": True, "caseLayouts": sorted(str(layout) for layout in seen)}
            return all(branch_returns)
        elif kind == "return_stmt":
            if returns is None:
                raise self.fail(module, node, "return is only allowed inside a function")
            if self.active_constructor and self.path_expression(module, args[0]) != "this":
                raise self.fail(module, node, "A constructor must finish its own this instance, not return another object")
            if self.active_constructor:
                if len(self.initialized) != len(self.active_constructor.constructor.fields):
                    raise self.fail(module, node, "An unfinished construction cannot return before every field is initialized")
                expression = p.expression_layers(args[0])[1]
                module.types[expression] = returns
                return True
            self.expression(module, args[0], scopes, returns)
            return True
        elif kind in ("if_stmt", "while_stmt"):
            if self.active_constructor and len(self.initialized) != len(self.active_constructor.constructor.fields):
                raise self.fail(module, node, "Initialize constructor fields in order before branching or looping")
            self.expression(module, args[0], scopes, DataType("Bool"))
            branch_returns = []
            for block in args[1:]:
                scopes.append({})
                try:
                    guaranteed = False
                    for statement in p.description(block).children:
                        guaranteed = self.statement(module, statement, scopes, returns) or guaranteed
                    branch_returns.append(guaranteed)
                finally:
                    scopes.pop()
            return kind == "if_stmt" and len(branch_returns) == 2 and all(branch_returns)
        else:
            raise self.fail(module, node, f"Not a runtime statement: {kind}")
        return False

    def check(self):
        self.receivers: dict[tuple[str, Node], Node | str] = {}
        order = self.initialize_definitions()
        for (receiver, name), function in self.methods.items():
            if name == "Copy" and (function.parameters or function.type != receiver):
                raise self.fail(function.module, function.node, "Copy method requires no arguments and must return its receiver type")
        for module in order:
            for node, _ in self.records(module):
                if module.program.description(node).kind not in ("function", "contract_function", "static_function", "procedure", "constructor", "class_decl", "abstract_class", "check_command"):
                    self.statement(module, node, [{}], top=True)
        for class_spec in self.classes.values():
            if class_spec.level == 0:
                continue
            for name, (field_type, _, field_node) in class_spec.fields.items():
                if name == class_spec.family_receiver:
                    continue
                level = self.universe_of(class_spec.module, field_node, field_type)
                if level is not None and level > class_spec.level:
                    raise self.fail(class_spec.module, field_node, f"Field type lives in Sort({level}), above class Sort({class_spec.level})")
        for function in self.functions:
            normalized_types = [self.normalize_type(function.module, function.node, function.type)]
            normalized_types.extend(
                self.normalize_type(function.module, node, kind) for _, kind, node in function.parameters
            )
            forbidden = set(function.symbols)
            if function.receiver or function.constructor:
                forbidden.add(self.symbol(function.module, function.node, "this"))
            for kind in normalized_types:
                if (self.dependent_arrow(kind) or type_references(kind) & forbidden) and not function.schema_parameters and not function.contract:
                    raise self.fail(function.module, function.node, "Function interfaces must be non-dependent; package the dependency in a class")
                if function.public:
                    self.check_public_type(function.module, function.node, kind)
            self.check_function(function)
            if self.proof_type(function.module, function.node, function.type):
                self.proof_functions[function.module.package, function.node] = function
        for function in tuple(self.proof_functions.values()):
            self.audit_proof_function(function, set())
        self.order_initializers(order)
        return order

    def order_initializers(self, order: list[Module]) -> None:
        variables = [declaration for module in order for declaration in module.declarations.values()
                     if declaration.kind == "variable"]
        by_symbol = {self.symbol(decl.module, decl.node, decl.name): (decl.module.package, decl.name)
                     for decl in variables}
        declarations = {(decl.module.package, decl.name): decl for decl in variables}
        dependencies = {}
        def known_callable(module: Module, node: Node, active=None) -> bool:
            node = module.program.type_node(node)
            key = module.package, node
            active = set() if active is None else active
            if key in active:
                return False
            if key in self.function_values:
                return True
            access = self.access.get(key)
            if access is not None and isinstance(access.declaration, Function):
                return True
            if access is not None and access.declaration is not None and not access.fields:
                declaration = access.declaration
                args = declaration.module.program.description(declaration.node).children
                if len(args) == 3:
                    return known_callable(declaration.module, args[2], active | {key})
            if access is not None and access.declaration is not None and access.fields:
                term = self.symbol(access.declaration.module, access.declaration.node, access.declaration.name)
                for name in access.fields:
                    term = Static("field", name, (term,))
                if self.normalize_static(module, node, term).kind == "lambda":
                    return True
            binding = module.bindings.get(node)
            if binding is not None and (module.package, binding) in self.parameter_nodes:
                return True
            kind = module.types.get(node)
            if kind is not None and kind.name in ("Sort", "SortU"):
                return True
            # Named pure lambda captures and immutable function fields are already checked static terms.
            for symbol, term in self.static_values.items():
                if symbol.kind == "ref" and symbol.value[:2] == (module.package, node):
                    return self.normalize_static(module, node, term).kind == "lambda"
            if module.program.description(node).kind == "call":
                callee = self.calls.get(key)
                if isinstance(callee, Function) and callee.static_body is not None:
                    return True
                target = module.program.type_node(module.program.description(node).children[0])
                definition = self.function_values.get((module.package, target))
                if callee == "function-value" and definition is not None and definition.static_body is not None:
                    return True
            return False
        for declaration in variables:
            reads, visited = set(), set()

            def scan(module: Module, root: Node) -> None:
                pending = [(module, root)]
                while pending:
                    module, root = pending.pop()
                    key = module.package, root
                    if key in visited:
                        continue
                    visited.add(key)
                    info = module.program.description(root)
                    type_declaration = self.type_access.get(key)
                    if type_declaration is not None:
                        if type_declaration.kind == "variable":
                            reads.add((type_declaration.module.package, type_declaration.name))
                        else:
                            pending.append((type_declaration.module, type_declaration.node))
                    binding = module.bindings.get(root)
                    if binding is not None and (module.package, binding) in self.alias_nodes:
                        pending.append((module, binding))
                    access = self.access.get(key)
                    if access is not None and access.declaration is not None and access.declaration.kind == "variable":
                        reads.add((access.declaration.module.package, access.declaration.name))
                    if access is not None and isinstance(access.declaration, Function):
                        pending.append((access.declaration.module, access.declaration.node))
                    kind = module.types.get(root)
                    if kind is not None:
                        reads.update(by_symbol[symbol] for symbol in type_references(kind) if symbol in by_symbol)
                    if info.kind == "call":
                        callee = self.calls.get(key)
                        term = self.family_receiver_terms.get(key)
                        if term is not None:
                            reads.update(by_symbol[symbol] for symbol in references(term) if symbol in by_symbol)
                        if isinstance(callee, Function) and not callee.required:
                            arguments = self.call_arguments(module, root)
                            for argument, (_, parameter_type, _) in zip(arguments, callee.parameters):
                                if (parameter_type.domain is not None or parameter_type.name == "Function0") and (
                                    isinstance(argument, str) or not known_callable(module, argument)
                                ):
                                    raise self.fail(module, root if isinstance(argument, str) else argument,
                                                    "Initializer dependencies cannot be tracked through an unknown callback; use a sequential assignment")
                            pending.append((callee.module, callee.node))
                        elif callee == "function-value" and (
                            kind is not None and kind.name in ("Sort", "SortU")
                            or known_callable(module, info.children[0])
                        ):
                            pass
                        elif callee == "function-value" or isinstance(callee, Function) and callee.required:
                            raise self.fail(module, root, "Initializer dependencies cannot be tracked through an unknown callback or abstract dispatch; use a sequential assignment")
                    pending.extend((module, child) for child in info.children)

            scan(declaration.module, declaration.node)
            # A binding's own declaration is not a read; explicit initializer reads still are.
            dependencies[declaration.module.package, declaration.name] = reads
        active, complete = [], set()

        def validate(key):
            pending = [(key, False)]
            while pending:
                key, finishing = pending.pop()
                if finishing:
                    active.pop()
                    complete.add(key)
                    continue
                if key in active:
                    cycle = active[active.index(key):] + [key]
                    detail = " -> ".join(
                        f"{package}.{name} ({declarations[package, name].module.program.description(declarations[package, name].node).file})"
                        for package, name in cycle
                    )
                    declaration = declarations[key]
                    raise self.fail(declaration.module, declaration.node, f"Cyclic variable initialization: {detail}")
                if key in complete:
                    continue
                active.append(key)
                pending.append((key, True))
                pending.extend((dependency, False) for dependency in sorted(dependencies[key], reverse=True))

        for key in declarations:
            validate(key)
        initialized = set()
        self.initialization_order = []
        for module in order:
            remaining = [decl for decl in variables if decl.module is module]
            while remaining:
                ready = next((decl for decl in remaining
                              if dependencies[module.package, decl.name] <= initialized), None)
                if ready is None:
                    raise self.fail(module, remaining[0].node, "Initializer dependency requires an exact imported package")
                self.initialization_order.append((module, ready))
                initialized.add((module.package, ready.name))
                remaining.remove(ready)

    def order_entry(self, module: Module, node: Node, phase: str, name: str | None = None) -> dict[str, object]:
        info = module.program.description(node)
        return {"file": info.file, "package": module.package, "node": node.number,
                "name": name, "phase": phase, "line": info.line, "column": info.column}

    def audit_proof_function(self, function: Function, active: set[tuple[str, Node]]) -> None:
        if function.required:
            raise self.fail(function.module, function.node, "Abstract dispatch cannot establish a statically checked proof")
        key = function.module.package, function.node
        if key in active:
            raise self.fail(function.module, function.node, "Recursive code cannot serve as a proof; the proof fragment must be total")
        self.check_function(function)
        self.audit_proof_body(function.module, function.body, function, active | {key})

    def audit_proof_body(self, module: Module, root: Node, function: Function, active: set[tuple[str, Node]]) -> None:
        pending, seen = [root], set()
        p = module.program
        while pending:
            node = pending.pop()
            if node in seen:
                continue
            seen.add(node)
            self.type_tick(module, node)
            info = p.description(node)
            if info.kind in ("while_stmt", "print_stmt", "require_stmt"):
                raise self.fail(module, node, "Proof-producing code cannot loop, require runtime validation, or perform print effects")
            if info.kind == "assignment" and not (
                function.constructor is not None
                and self.path_expression(module, info.children[0]) is not None
                and self.path_expression(module, info.children[0]).startswith("this.")
            ):
                raise self.fail(module, node, "Proof-producing code cannot mutate runtime state")
            if info.kind == "variable":
                access = self.access.get((module.package, node))
                if access and access.declaration and (access.declaration.module.package, access.declaration.node) not in self.const_nodes:
                    raise self.fail(module, node, "Proof-producing code cannot read mutable globals")
                spelling = self.path_expression(module, node)
                if access and access.fields and not (
                    function.constructor is not None and spelling.startswith("this.")
                ):
                    self.static_path(module, spelling, node, self.proof_scope(function))
            if info.kind == "binary" and p.text(info.children[1]) in ("/", "%"):
                denominator = p.expression_layers(info.children[2])[1]
                if p.description(denominator).kind != "integer" or int(p.text(p.description(denominator).children[0])) == 0:
                    raise self.fail(module, node, "Proof code needs a statically nonzero divisor")
            if info.kind == "call":
                callee = self.calls.get((module.package, node))
                if isinstance(callee, Function):
                    self.audit_proof_function(callee, active)
                elif callee == "function-value":
                    target_type = module.types.get(p.expression_layers(info.children[0])[1])
                    if target_type is None or not self.proof_type(module, node, target_type):
                        raise self.fail(module, node, "An unknown runtime callback cannot determine a proof")
                elif callee in ("Float", "Int"):
                    raise self.fail(module, node, "Partial numeric conversion is not permitted in proof code")
            pending.extend(info.children)

    def proof_scope(self, function: Function):
        scope = {name: (kind, node) for name, kind, node in function.parameters}
        if function.receiver or function.constructor:
            kind = function.type if function.constructor is not None and not function.generator else (
                function.receiver or function.constructor
            ).type
            scope["this"] = kind, function.node
        return [scope]

    def check_function(self, function: Function) -> None:
        if function.required:
            return
        if function.checked:
            return
        if function.checking:
            raise self.fail(function.module, function.node, "Recursive constructor checking would bypass complete initialization")
        self.resolve_signature(function)
        saved = self.active_constructor, self.initialized, self.active_function
        self.active_constructor = function if function.constructor else None
        self.initialized = {}
        self.active_function = function
        function.checking = True
        scopes = [{name: (kind, node) for name, kind, node in function.parameters}]
        receiver = function.receiver or function.constructor
        if receiver:
            kind = function.type if function.constructor is not None and not function.generator else receiver.type
            scopes[0]["this"] = kind, function.node
        try:
            guaranteed = False
            for node in function.module.program.description(function.body).children:
                if guaranteed and function.constructor:
                    raise self.fail(function.module, node, "Code after a guaranteed return is not allowed")
                guaranteed = self.statement(function.module, node, scopes, function.type) or guaranteed
            if function.constructor:
                missing = set(function.constructor.fields) - self.initialized.keys()
                if missing:
                    raise self.fail(function.module, function.body, f"Constructor leaves required fields uninitialized: {', '.join(sorted(missing))}")
                function.field_values = dict(self.initialized)
                if function.generator:
                    self.audit_generator_body(function)
            elif function.type.name != "Void" and not guaranteed:
                raise self.fail(function.module, function.node, "Function must return a value on every path")
            function.checked = True
        finally:
            function.checking = False
            self.active_constructor, self.initialized, self.active_function = saved

    def audit_generator_body(self, function: Function) -> None:
        """A proposition generator composes metadata, not arbitrary runtime effects."""
        p = function.module.program
        for statement in p.description(function.body).children:
            if p.description(statement).kind == "statement":
                statement = p.description(statement).children[0]
            info = p.description(statement)
            if info.kind == "assignment":
                path = self.path_expression(function.module, info.children[0])
                if path is not None and path.startswith("this.") and path.count(".") == 1:
                    continue
            if info.kind == "return_stmt" and self.path_expression(function.module, info.children[0]) == "this":
                continue
            raise self.fail(function.module, statement, "A proposition generator only initializes its const schema fields and finishes; no print, loops, or external effects")

    def tick(self, module, node):
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise module.program.fail("runtime", node, f"Execution exceeded {MAX_STEPS} steps")

    def runtime_error(self, module, node, message):
        return module.program.fail("runtime", node, message)

    def default_value(self, kind: DataType) -> Value:
        """Field defaults use the one mutable nil object for each nominal type."""
        kind = self.semantic(kind)
        if kind.nominal:
            return self.nil_object(kind)
        if kind.name == "Bool":
            return False
        if kind.name == "Float":
            return 0.0
        if kind.name == "Int":
            return 0
        if kind.name == "String":
            return ""
        raise RuntimeError(f"No default for checked type {kind}")

    def nil_object(self, kind: DataType) -> Instance:
        kind = self.semantic(kind)
        class_spec = self.classes[kind]
        if class_spec.level == 0 or class_spec.constructors or class_spec.dependent:
            raise RuntimeError("Checker allowed forbidden nil construction")
        if kind not in self.nil_objects:
            result = Instance(kind, {}, nil=True)
            # Register before descending: self/mutually recursive fields share it.
            self.nil_objects[kind] = result
            result.fields.update(self.default_fields(kind))
        return self.nil_objects[kind]

    def default_fields(self, kind: DataType) -> dict[str, Value]:
        class_spec = self.classes[self.semantic(kind)]
        return {
            name: self.default_value(self.normalize_type(class_spec.module, node, field_type))
            for name, (field_type, _, node) in class_spec.fields.items()
        }

    def default_declaration(self, kind: DataType) -> Value:
        kind = self.semantic(kind)
        return Instance(kind, self.default_fields(kind)) if kind.nominal else self.default_value(kind)

    def instance(self, module: Module, node: Node, value: Value) -> Instance:
        if not isinstance(value, Instance):
            raise RuntimeError("Checked class expression did not produce an instance")
        return value

    def path_value(self, module, spelling, scopes, node):
        parts = spelling.split(".")
        for scope in reversed(scopes):
            if parts[0] in scope:
                value, suffix = scope[parts[0]], parts[1:]
                break
        else:
            for length in range(len(parts), 0, -1):
                try:
                    declaration = self.resolve(module, ".".join(parts[:length]), node)
                except LanguageError:
                    continue
                if declaration.kind == "variable":
                    key = declaration.module.package, declaration.name
                    if key not in self.globals:
                        raise self.runtime_error(module, node, f"Global '{spelling}' used before initialization")
                    value, suffix = self.globals[key], parts[length:]
                    break
            else:
                raise RuntimeError("Checked variable disappeared")
        for name in suffix:
            value = self.read_runtime_field(module, node, value, name)
        return value

    def read_runtime_field(self, module: Module, node: Node, value: Value, name: str) -> Value:
        if isinstance(value, DataType) and value.name == "$generated":
            field = dict(self.propositions[value].fields).get(name)
            if field is None:
                raise RuntimeError("Checked proposition metadata field disappeared")
            return self.materialize_static(module, node, field)
        return self.instance(module, node, value).fields[name]

    def materialize_static(self, module: Module, node: Node, term: Static) -> Value:
        if term.kind == "literal":
            return term.value
        if term.kind == "type":
            return self.runtime_type(module, node, term.value)
        if term.kind == "function":
            return FunctionValue(self.static_functions[term])
        if term.kind == "value-record":
            return Instance(self.semantic(term.value),
                            {child.value: self.materialize_static(module, node, child.children[0])
                             for child in term.children},
                            layout=self.layout_class(term.value))
        if term.kind == "call" and term.children[0].kind == "function":
            function = self.static_functions[term.children[0]]
            arguments = term.children[1:]
            if len(arguments) < len(function.parameters):
                return FunctionValue(function, bound=tuple(
                    self.materialize_static(module, node, argument) for argument in arguments
                ))
        if term.kind in ("ref", "field"):
            return self.runtime_reference(module, node, term)
        if term.kind == "lambda":
            for symbol, function in self.static_functions.items():
                if term.value == function.symbols and self.same_static(module, node, term, symbol):
                    return FunctionValue(function)
        normalized = self.normalize_static(module, node, term)
        if normalized != term:
            return self.materialize_static(module, node, normalized)
        raise self.runtime_error(module, node, "Unsupported runtime projection from a generated proposition")

    def copy_value(self, module, node, value):
        self.tick(module, node)
        if not isinstance(value, Instance):
            return value
        return Instance(value.type, dict(value.fields), layout=value.layout)

    def set_field(self, module: Module, node: Node, instance: Instance, name: str, value: Value) -> None:
        class_spec = instance.layout or self.classes[instance.type]
        if name in class_spec.const_fields and (not instance.constructing or name in instance.fields):
            raise self.runtime_error(module, node, f"Cannot mutate const field '{name}' through an alias")
        instance.fields[name] = value

    def runtime_reference(self, module: Module, node: Node, term: Static) -> Value:
        if term.kind == "field":
            owner = self.runtime_reference(module, node, term.children[0])
            return self.read_runtime_field(module, node, owner, term.value)
        if term.kind != "ref":
            raise RuntimeError("Type substitution requires a bound reference")
        for scope in reversed(self.runtime_bindings):
            if term in scope:
                return scope[term]
        package, _, name = term.value
        if (package, name) in self.globals:
            return self.globals[package, name]
        raise self.runtime_error(module, node, f"Type parameter '{name}' has no runtime binding")

    def runtime_static(self, module: Module, node: Node, term: Static) -> Static:
        if term.kind in ("ref", "field"):
            value = self.runtime_reference(module, node, term)
            if isinstance(value, DataType):
                return Static("type", value)
            if isinstance(value, FunctionValue):
                function = self.function_symbol(value.function)
                if value.bound:
                    arguments = []
                    for argument in value.bound:
                        if isinstance(argument, DataType):
                            arguments.append(Static("type", argument))
                        elif isinstance(argument, (int, bool, float, str)):
                            arguments.append(Static("literal", argument))
                        else:
                            raise self.runtime_error(module, node, "Unsupported bound type-level argument")
                    function = Static("call", children=(function, *arguments))
                return function
            if isinstance(value, (int, bool, float, str)):
                return Static("literal", value)
            if isinstance(value, Instance) and self.value_semantics(value.type):
                return self.freeze_value(value)
            raise self.runtime_error(module, node, "A type expression cannot consume mutable object contents implicitly")
        if term.kind == "type":
            return Static("type", self.runtime_type(module, node, term.value))
        return Static(term.kind, term.value, tuple(self.runtime_static(module, node, child) for child in term.children))

    def runtime_type(self, module: Module, node: Node, kind: DataType) -> DataType:
        if kind.layout is not None or kind.erased:
            return replace(self.runtime_type(module, node, self.semantic(kind)), layout=kind.layout, erased=kind.erased)
        if kind.name == "$generated":
            replacements = {symbol: self.runtime_static(module, node, symbol)
                            for symbol in type_references(kind)}
            return self.normalize_type(module, node, replace_type(kind, replacements))
        if kind.domain is not None:
            replacements = {
                symbol: self.runtime_static(module, node, symbol)
                for symbol in type_references(kind)
            }
            return self.normalize_type(module, node, replace_type(kind, replacements))
        if kind.term is not None:
            return self.normalize_type(module, node, DataType(
                kind.name, term=self.runtime_static(module, node, kind.term), level=kind.level,
            ))
        return kind

    def freeze_value(self, value: Value) -> Static:
        if isinstance(value, Instance):
            return Static("value-record", replace(value.type, layout=value.layout.type),
                          tuple(Static("fieldvalue", name, (self.freeze_value(child),))
                                for name, child in value.fields.items()))
        return Static("literal", value)

    def invoke(self, module: Module, node: Node, function: FunctionValue, values: list[Value]) -> Value:
        self.depth += 1
        if self.depth > 64:
            raise self.runtime_error(module, node, "Function call depth exceeded 64")
        try:
            definition = function.function
            values = [*function.bound, *values]
            if len(values) < len(definition.parameters):
                return FunctionValue(definition, function.receiver, tuple(values))
            consumed, trailing = values[:len(definition.parameters)], values[len(definition.parameters):]
            frame = {name: value for (name, _, _), value in zip(definition.parameters, consumed)}
            if definition.constructor:
                receiver = Instance(
                    definition.constructor.type if definition.generator else self.semantic(definition.type),
                    {}, constructing=True, layout=definition.constructor,
                )
                frame["this"] = receiver
            elif definition.receiver:
                frame["this"] = function.receiver
            bindings = dict(zip(definition.symbols, consumed))
            if definition.receiver or definition.constructor:
                bindings[self.symbol(definition.module, definition.node, "this")] = frame["this"]
            self.runtime_bindings.append(bindings)
            try:
                if definition.constructor and not definition.generator:
                    checked_result = module.types.get(node)
                    result_type = (checked_result if checked_result is not None
                                   and not type_references(checked_result) else definition.type)
                    receiver.type = self.semantic(self.runtime_type(definition.module, definition.node, result_type))
                try:
                    for statement in definition.module.program.description(definition.body).children:
                        self.execute(definition.module, statement, [frame])
                except Return as returned:
                    result = returned.value
                else:
                    if definition.constructor:
                        result = receiver
                    elif definition.type.name == "Void":
                        result = None
                    else:
                        raise RuntimeError("Checked function returned no value")
            finally:
                self.runtime_bindings.pop()
            if definition.constructor:
                if result is not receiver or set(receiver.fields) != set(definition.constructor.fields):
                    raise RuntimeError("Checker allowed incomplete or escaping constructor instance")
                receiver.constructing = False
                if definition.generator:
                    raise RuntimeError("Proposition generators are checked static constructions, not runtime function invocations")
                if self.proof_type(module, node, receiver.type):
                    receiver.derivation = definition, module, node, tuple(consumed)
            if trailing:
                if not isinstance(result, FunctionValue):
                    raise RuntimeError("Checked application did not return a function")
                return self.invoke(module, node, result, trailing)
            return result
        finally:
            self.depth -= 1

    def evaluate(self, module, node, scopes):
        p = module.program
        _, node = p.expression_layers(node)
        self.tick(module, node)
        args, kind = p.description(node).children, p.description(node).kind
        result_type = module.types[node]
        if (module.package, node) in self.type_values:
            result = self.runtime_type(module, node, self.type_values[module.package, node])
        elif (module.package, node) in self.function_values:
            result = FunctionValue(self.function_values[module.package, node])
        elif kind == "integer":
            result = int(p.text(args[0]))
            if result_type.name == "Float":
                try:
                    result = float(result)
                except OverflowError as error:
                    raise self.runtime_error(module, node, "Float literal overflow") from error
        elif kind == "decimal":
            result = float(p.text(args[0]))
        elif kind == "boolean":
            result = p.text(args[0]) == "true"
        elif kind == "string":
            result = p.string(args[0])
        elif kind == "nil_literal":
            result = self.nil_object(result_type)
        elif kind == "variable":
            result = self.path_value(module, p.path(args[0]), scopes, node)
        elif kind == "member":
            result = self.instance(module, node, self.evaluate(module, args[0], scopes)).fields[p.name(args[1])]
        elif kind == "class_literal":
            class_spec = self.literals[module.package, node]
            fields = {
                name: self.default_value(kind)
                for name, kind in self.literal_defaults[module.package, node].items()
            }
            for init in p.description(args[1]).children:
                name, value = p.description(init).children
                fields[p.name(name)] = self.evaluate(module, value, scopes)
            result = Instance(class_spec.type, {name: fields[name] for name in class_spec.fields})
        elif kind == "annotation":
            result = self.evaluate(module, args[0], scopes)
        elif kind == "call":
            function = self.calls[module.package, node]
            callable_value = self.evaluate(module, args[0], scopes) if function == "function-value" else None
            receiver_value = None
            if function == "implicit-copy" or isinstance(function, Function) and function.receiver:
                receiver = self.receivers[module.package, node]
                receiver_value = (self.path_value(module, receiver, scopes, node) if isinstance(receiver, str)
                                  else self.evaluate(module, receiver, scopes))
                receiver_value = self.instance(module, node, receiver_value)
            values = [self.path_value(module, arg, scopes, node) if isinstance(arg, str)
                      else self.evaluate(module, arg, scopes) for arg in self.call_arguments(module, node)]
            if isinstance(function, str):
                if function == "function-value":
                    if not isinstance(callable_value, FunctionValue):
                        raise RuntimeError("Checked function value was not callable")
                    result = self.invoke(module, node, callable_value, values)
                elif function == "typed-nil":
                    result = self.nil_object(result_type)
                elif function == "implicit-copy":
                    result = self.copy_value(module, node, receiver_value)
                elif function == "Float":
                    try:
                        result = float(values[0])
                    except OverflowError as error:
                        raise self.runtime_error(module, node, "Float conversion overflow") from error
                else:
                    result = int(values[0])
            else:
                if function.required:
                    actual_layout = receiver_value.layout or self.classes.get(receiver_value.type)
                    function = self.methods[actual_layout.type, function.name]
                result = self.invoke(module, node, FunctionValue(function, receiver_value), values)
        elif kind == "unary":
            operator, value = p.text(args[0]), self.evaluate(module, args[1], scopes)
            result = not value if operator == "!" else -value if operator == "-" else value
        elif kind == "binary":
            operator = p.text(args[1])
            left = self.evaluate(module, args[0], scopes)
            if operator == "&&" and not left:
                return False
            if operator == "||" and left:
                return True
            right = self.evaluate(module, args[2], scopes)
            if operator in ("&&", "&"):
                result = bool(left and right)
            elif operator in ("||", "|"):
                result = bool(left or right)
            elif operator == "==":
                result = (left is right if isinstance(left, Instance)
                          else self.same_type(module, node, left, right) if isinstance(left, DataType)
                          else left == right)
            elif operator == "!=":
                result = (left is not right if isinstance(left, Instance)
                          else not self.same_type(module, node, left, right) if isinstance(left, DataType)
                          else left != right)
            elif operator == "+":
                result = left + right
            elif operator == "-":
                result = left - right
            elif operator == "*":
                result = left * right
            elif operator in ("/", "%"):
                if right == 0:
                    raise self.runtime_error(module, node, "Division by zero")
                if result_type.name == "Float":
                    result = left / right if operator == "/" else math.fmod(left, right)
                else:
                    quotient = abs(left) // abs(right)
                    if (left < 0) != (right < 0):
                        quotient = -quotient
                    result = quotient if operator == "/" else left - quotient * right
            elif operator == "<":
                result = left < right
            elif operator == ">":
                result = left > right
            elif operator == "<=":
                result = left <= right
            elif operator == ">=":
                result = left >= right
            else:
                raise RuntimeError("Unknown checked operator")
        else:
            raise RuntimeError(f"Unknown checked expression {kind}")
        if isinstance(result, float) and not math.isfinite(result):
            raise self.runtime_error(module, node, "Nonfinite Float result")
        if isinstance(result, int) and result.bit_length() > 100_000:
            raise self.runtime_error(module, node, "Integer result exceeds playground resource budget")
        if isinstance(result, str) and len(result) > MAX_STRING:
            raise self.runtime_error(module, node, f"String exceeds {MAX_STRING} characters")
        return result

    def assign(self, module, target, value, scopes):
        p = module.program
        _, target = p.expression_layers(target)
        info = p.description(target)
        if info.kind == "member":
            instance = self.instance(module, target, self.evaluate(module, info.children[0], scopes))
            self.set_field(module, target, instance, p.name(info.children[1]), value)
            return
        access = self.access[module.package, target]
        if access.fields:
            base = self.path_value(module, p.path(info.children[0]).rsplit(".", 1)[0], scopes, target)
            self.set_field(module, target, self.instance(module, target, base), access.fields[-1], value)
        elif access.declaration:
            self.globals[access.declaration.module.package, access.name] = value
        else:
            for scope in reversed(scopes):
                if access.name in scope:
                    scope[access.name] = value
                    return

    def execute(self, module, node, scopes, *, top=False):
        p = module.program
        info = p.description(node)
        if info.kind == "statement":
            return self.execute(module, info.children[0], scopes, top=top)
        if info.kind == "const_declaration":
            return self.execute(module, self.declaration_node(module, node)[0], scopes, top=top)
        self.tick(module, node)
        args, kind = info.children, info.kind
        if kind in ("type_alias", "define_decl"):
            return
        if kind == "declaration":
            name = p.name(args[1])
            value = self.evaluate(module, args[2], scopes) if len(args) == 3 else self.default_declaration(module.types[node])
            if top:
                self.globals[module.package, name] = value
            else:
                scopes[-1][name] = value
            self.runtime_bindings[-1][self.symbol(module, node, name)] = value
        elif kind == "assignment":
            self.assign(module, args[0], self.evaluate(module, args[1], scopes), scopes)
        elif kind == "print_stmt":
            value = self.evaluate(module, args[0], scopes)
            if len(self.output) >= 2000:
                raise self.runtime_error(module, node, "Print output exceeds playground budget")
            self.output.append(self.display(value))
        elif kind == "expression_statement":
            self.evaluate(module, args[0], scopes)
        elif kind == "require_stmt":
            if not self.evaluate(module, args[0], scopes):
                raise self.runtime_error(module, node, "Requirement failed")
        elif kind == "match_stmt":
            subject = self.instance(module, node, self.evaluate(module, args[0], scopes))
            actual = subject.layout or self.classes[subject.type]
            for case in args[1:]:
                if actual is self.cases[module.package, case]:
                    _, binding, block = p.description(case).children
                    name = p.name(binding)
                    scopes.append({name: subject})
                    self.runtime_bindings[-1][self.symbol(module, case, name)] = subject
                    try:
                        self.execute_block(module, block, scopes)
                    finally:
                        scopes.pop()
                    break
            else:
                raise self.runtime_error(module, node, "Checked match encountered an unregistered runtime layout")
        elif kind == "return_stmt":
            raise Return(self.evaluate(module, args[0], scopes))
        elif kind == "if_stmt":
            branch = 1 if self.evaluate(module, args[0], scopes) else 2
            if branch < len(args):
                self.execute_block(module, args[branch], scopes)
        elif kind == "while_stmt":
            while self.evaluate(module, args[0], scopes):
                self.execute_block(module, args[1], scopes)
        else:
            raise RuntimeError("Unexpected checked statement")

    def execute_block(self, module, block, scopes):
        scopes.append({})
        try:
            for node in module.program.description(block).children:
                self.execute(module, node, scopes)
        finally:
            scopes.pop()

    def display(self, value, seen=None):
        if value is None:
            return "void"
        if isinstance(value, DataType):
            return str(value)
        if isinstance(value, FunctionValue):
            return "<function>"
        if isinstance(value, Instance) and self.classes[value.type].level == 0:
            return f"<proof {value.type}>"
        if isinstance(value, Instance) and value.nil:
            return f"{value.type}(nil)"
        if isinstance(value, bool):
            return str(value).lower()
        if not isinstance(value, Instance):
            if isinstance(value, int) and value.bit_length() > 12000:
                return f"<integer: {value.bit_length()} bits>"
            return str(value)
        if seen is None:
            seen = set()
        if id(value) in seen:
            return f"{value.type}{{...}}"
        seen.add(id(value))
        fields = ", ".join(
            f"{name}: {json.dumps(child, ensure_ascii=False) if isinstance(child, str) else self.display(child, seen)}"
            for name, child in value.fields.items()
        )
        seen.remove(id(value))
        return f"{value.type}{{{fields}}}"

    def serialize_values(self):
        ids, objects = {}, []
        def convert(value):
            if not isinstance(value, Instance):
                if value is None:
                    return None
                if isinstance(value, DataType):
                    return {"typeValue": str(value)}
                if isinstance(value, FunctionValue):
                    return {"function": value.function.name}
                if isinstance(value, int) and not isinstance(value, bool) and abs(value) > 2**53 - 1:
                    return self.display(value)
                return value
            identity = id(value)
            if identity not in ids:
                ids[identity] = len(ids) + 1
                item = {"id": ids[identity], "type": str(value.type), "nil": value.nil, "fields": {}}
                objects.append(item)
                class_spec = value.layout or self.classes[value.type]
                item["semanticType"] = str(value.type)
                item["layout"] = str(class_spec.type)
                item["constFields"] = sorted(class_spec.const_fields)
                item["prop"] = self.classes[value.type].level == 0
                if not item["prop"]:
                    item["fields"] = {name: convert(child) for name, child in value.fields.items()}
            return {"object": ids[identity], "type": str(value.type), "nil": value.nil}
        variables = {
            (f"{package}.{name}" if package and package != self.entry.package else name): convert(value)
            for (package, name), value in self.globals.items()
        }
        return variables, objects

    def proof_descriptions(self):
        """Read-only descriptions of completed checked constructions, not eliminators."""
        from .rules import RuleGraph

        graph = RuleGraph()
        evidence, terms, reports = {}, {}, []

        def source(module, node):
            info = module.program.description(node)
            return {"node": node.number, "file": info.file, "line": info.line,
                    "column": info.column, "package": module.package}

        def expression_text(module, node):
            p = module.program
            node = p.type_node(node)
            info = p.description(node)
            if info.kind in ("variable", "named_type"):
                return p.path(info.children[0])
            if info.kind == "call":
                target, arguments = info.children
                return f"{expression_text(module, target)}({', '.join(expression_text(module, arg) for arg in p.description(arguments).children)})"
            if info.kind in ("integer", "string", "boolean"):
                return p.text(info.children[0])
            return info.kind

        def numeral(term):
            # Presentation only: certificates and equality use constructor trees.
            count = 0
            while term.kind == "value-record" and term.value.layout is not None:
                layout = term.value.layout
                if layout.package != "sys.numbers":
                    return None
                if layout.name == "NatZero" and not term.children:
                    return count
                if (layout.name != "NatSuccessor" or len(term.children) != 1
                        or term.children[0].value != "previous"):
                    return None
                count += 1
                term = term.children[0].children[0]
            return None

        def proof_term(value, expanded=False):
            function, module, call, arguments = value.derivation
            rendered = []
            for argument in arguments:
                if isinstance(argument, Instance) and argument.derivation is not None:
                    rendered.append(proof_term(argument, expanded))
                    continue
                aliases = [name if package == self.entry.package else f"{package}.{name}"
                           for (package, name), item in self.globals.items() if item is argument]
                if aliases and not expanded:
                    rendered.append(aliases[0])
                elif isinstance(argument, Instance) and self.value_semantics(argument.type):
                    rendered.append(format_static(self.freeze_value(argument)))
                else:
                    rendered.append(self.display(argument))
            return f"{function.call_name()}({', '.join(rendered)})"

        def term_node(term):
            if term in terms:
                return terms[term]
            children = tuple(term_node(child) for child in term.children)
            label = (str(term.value.layout or term.value) if term.kind == "value-record"
                     else str(term.value) if term.kind == "fieldvalue" else format_static(term))
            result = graph.node("ConstructorTerm" if term.kind == "value-record" else "StaticTerm",
                                label, children, value=label)
            terms[term] = result
            return result

        def describe(value):
            if id(value) in evidence:
                return evidence[id(value)]
            if value.derivation is None:
                return None
            function, module, call, arguments = value.derivation
            dependencies, premises = [], []
            for (name, kind, _), argument in zip(function.parameters, arguments):
                if isinstance(argument, Instance) and self.proof_type(module, call, argument.type):
                    premise = describe(argument)
                    if premise is not None:
                        dependencies.append(premise)
                        premises.append(premise.number)
                elif isinstance(argument, Instance) and self.value_semantics(argument.type):
                    dependencies.append(term_node(self.freeze_value(argument)))
                elif isinstance(argument, (int, bool, float, str, DataType)):
                    dependencies.append(term_node(Static("type", argument) if isinstance(argument, DataType)
                                                  else Static("literal", argument)))
            proposition = term_node(value.type.term) if value.type.name == "$generated" else graph.node(
                "Proposition", str(value.type), value=str(value.type))
            rule = graph.node("IntroductionRule", function.call_name(), value=function.call_name())
            graph.rows[rule]["source"] = source(function.module, function.node)
            result = graph.node("CheckedEvidence", function.call_name(),
                                (proposition, rule, *dependencies), value=str(value.type))
            graph.rows[result].update(
                source=source(module, call), ruleSource=source(function.module, function.node),
                proposition=str(value.type), premises=premises,
            )
            evidence[id(value)] = result
            return result

        for (package, name), value in self.globals.items():
            if not isinstance(value, Instance) or not self.proof_type(self.modules[package],
                                                                    self.modules[package].program.final, value.type):
                continue
            node = describe(value)
            if node is None:
                continue
            qualified = f"{package}.{name}" if package != self.entry.package else name
            existing = next((report for report in reports if report["node"] == node.number), None)
            if existing is not None:
                existing["names"].append(qualified)
                continue
            fields = {}
            if value.type.name == "$generated":
                fields = {child.value: {"term": format_static(child.children[0]),
                                         "node": term_node(child.children[0]).number,
                                         "numeral": numeral(child.children[0])}
                          for child in value.type.term.children}
            aliases = [
                (m, declaration)
                for m in self.modules.values() for declaration in m.declarations.values()
                if declaration.kind == "alias" and self.same_type(
                    m, declaration.node, self.static_values[
                        self.symbol(m, declaration.node, declaration.name)].value, value.type)
            ]
            reports.append({
                "names": [qualified], "node": node.number, "proposition": str(value.type),
                "rule": value.derivation[0].call_name(), "fields": fields,
                "proofTerm": proof_term(value), "expandedProofTerm": proof_term(value, True),
                "source": graph.rows[node]["source"],
                "ruleSource": graph.rows[node]["ruleSource"],
                "premises": graph.rows[node]["premises"],
                "typeAliases": [f"{m.package}.{decl.name}" if m is not self.entry else decl.name
                                for m, decl in aliases],
                "definitionallyEqual": [
                    {"alias": decl.name, "expression": expression_text(
                        m, m.program.description(decl.node).children[1]),
                     "source": source(m, decl.node), "normal": str(value.type)}
                    for m, decl in aliases
                ],
            })
        final = graph.node("CheckedDerivations", "checked proof descriptions",
                           tuple(evidence.values()))
        return reports, graph.export(final)

    def formal_graph(self, reports):
        """Encode established judgments, without inventing nominal alias types."""
        from .language import Composer, Description

        composer = Composer()

        def leaf(kind, text):
            node = composer.graph.create_node(value=text.encode())
            composer.graph.edit_link(node, 0, composer.graph.root)
            composer.descriptions[node] = Description(kind, (), (), 1, 1)
            return node

        annotations = []
        for report in reports:
            term = leaf("CheckedName", report["term"])
            level = report.pop("typeLevel")
            inferred = leaf("Sort", str(level)) if level is not None else leaf("CheckedType", report["type"])
            normal = term if report["normal"] == report["term"] else leaf("CheckedType", report["normal"])
            annotation = composer.compose("Annotation", (term, inferred))
            annotations.append(annotation)
            report.update(node=term.number, typeNode=inferred.number, normalNode=normal.number,
                          normalTypeNode=inferred.number, annotation=annotation.number)
        final = composer.compose("Judgments", tuple(annotations))
        program = Program(composer.graph.commit(), final, composer.descriptions, ())
        graph = export_program(program)
        by_id = {node["id"]: node for node in graph["nodes"]}
        for report in reports:
            by_id[report["node"]]["type"] = report["type"]
            by_id[report["annotation"]]["type"] = report["type"]
            for key in ("node", "annotation", "normalNode"):
                by_id[report[key]].update(semanticType=report["semanticType"], layout=report["layout"])
            if report["normalNode"] != report["node"]:
                by_id[report["normalNode"]].update(
                    type=report["type"], alias=True, definition=report["normal"],
                )
        return {**graph, "reports": reports}

    def run(self, *, check_only=False):
        if not check_only:
            if len(self.main_blocks) != 1:
                if self.main_blocks:
                    error = self.modules["main"].program.fail(
                        "package", self.main_blocks[-1][1], "Execution requires exactly one package main block")
                else:
                    error = LanguageError("package", "Execution requires exactly one package main block")
                    error.file = "main.nod"
                raise error
            if self.main_blocks[0][0] != "main.nod":
                raise self.modules["main"].program.fail(
                    "package", self.main_blocks[0][1], "The sole package main block must be in the entry source (main.nod)")
        elif len(self.main_blocks) > 1:
            raise self.modules["main"].program.fail("package", self.main_blocks[-1][1], "More than one package main block")
        order = self.check()
        check_only = check_only or any(
            module.program.description(node).kind == "check_command"
            for module in order for node, _ in self.records(module)
        )
        reports = []
        for module in order:
            for node, _ in self.records(module):
                if module.program.description(node).kind != "check_command":
                    continue
                expression = module.program.description(node).children[0]
                target = module.program.type_node(expression)
                if module.program.description(target).kind == "annotation":
                    target = module.program.type_node(module.program.description(target).children[0])
                spelling = self.path_expression(module, target)
                if spelling is None:
                    raise self.fail(module, node, "Checks require a named declaration or class TypeAlias")
                alias = self.alias_type(module, spelling, target)
                if alias is not None:
                    self.type_values[module.package, target] = alias
                    level = self.universe_of(module, target, alias)
                    inferred = DataType("Sort", level=level) if level is not None else DataType("SortU")
                    outer = module.program.type_node(expression)
                    if module.program.description(outer).kind == "annotation":
                        expected = self.elaborate_type(module, module.program.description(outer).children[1], [])
                        if not self.fits(module, node, inferred, expected):
                            raise self.fail(module, node, f"Expected {expected}, got {inferred}")
                else:
                    inferred = self.expression(module, expression, [])
                module.types[node] = inferred
                module.annotations[node] = {"formalCheck": True}
                reports.append({"source": node.number, "node": target.number, "typeNode": node.number,
                                "annotation": node.number, "term": spelling, "type": str(inferred),
                                "semanticType": str(self.semantic(inferred)),
                                "layout": str(spec.type) if (spec := self.layout_class(inferred)) is not None else None,
                                "typeLevel": inferred.level if inferred.name == "Sort" else None,
                                "normal": str(alias) if alias is not None else spelling,
                                "normalType": str(inferred), "normalNode": target.number,
                                "normalTypeNode": node.number})
        closure = set()
        def include(module):
            if module.package in closure:
                return
            closure.add(module.package)
            for package in module.imports | (set(self.parents(module)) & self.modules.keys()):
                include(self.modules[package])
        include(self.entry)
        for module in order:
            if check_only or module.package not in closure:
                continue
            for owner, declaration in self.initialization_order:
                if owner is module:
                    self.execute(module, declaration.node, [{}], top=True)
                    self.execution_order.append(self.order_entry(module, declaration.node, "initialize", declaration.name))
            for node, _ in self.records(module):
                inner, _ = self.declaration_node(module, node)
                if module.program.description(inner).kind not in (
                    "function", "contract_function", "static_function", "procedure", "constructor", "class_decl",
                    "abstract_class", "check_command", "define_decl", "type_alias", "declaration",
                ):
                    self.execute(module, node, [{}], top=True)
                    self.execution_order.append(self.order_entry(module, node, "execute"))
        variables, objects = self.serialize_values()
        for module in order:
            for package, node in self.const_nodes:
                if (package == module.package and node in module.program.graph.nodes
                        and (package, node) not in self.alias_nodes):
                    module.annotations.setdefault(node, {})["const"] = True
        for class_spec in self.classes.values():
            if class_spec.synthetic:
                continue
            class_spec.module.annotations[class_spec.node] = {
                "sort": class_spec.level, "dependent": class_spec.dependent, "public": class_spec.public,
                "abstract": class_spec.abstract,
                "familySchema": class_spec.family_schema,
                "familyInstanceLayout": class_spec.family_evidence,
                "familyCase": class_spec.family_case,
                "familyCases": dict(class_spec.family_cases),
                "evidenceTarget": str(class_spec.target) if class_spec.target is not None else None,
            }
            if class_spec.target is None:
                class_spec.module.types[class_spec.node] = DataType("Sort", level=class_spec.level)
            for name, (kind, public, node) in class_spec.fields.items():
                class_spec.module.types[node] = kind
                class_spec.module.annotations[node] = {"const": name in class_spec.const_fields, "public": public}
            for name, (kind, public, node) in class_spec.aliases.items():
                level = self.universe_of(class_spec.module, node, kind)
                class_spec.module.types[node] = DataType("Sort", level=level) if level is not None else DataType("SortU")
                class_spec.module.annotations[node] = {"alias": True, "name": name, "definition": str(kind), "public": public}
        for function in self.functions:
            function.module.annotations[function.node] = {
                "constructor": function.constructor is not None, "public": function.public,
                "generator": function.generator, "unnamed": function.constructor is not None
                    and function.constructor.family_case is None and not function.name,
                "static": function.static,
                "contract": function.contract,
                "required": function.required,
                "procedure": function.type.name == "Void",
            }
            function.module.types[function.node] = function.signature()
            for _, kind, node in function.parameters:
                if node is not function.node:
                    function.module.types[node] = kind
        for module in order:
            for node, _ in self.records(module):
                if module.program.description(node).kind == "static_function":
                    function_node = module.program.description(node).children[0]
                    module.types[node] = module.types[function_node]
                    module.annotations[node] = dict(module.annotations[function_node])
            for declaration in module.declarations.values():
                if declaration.kind == "semantic type":
                    module.types[declaration.node] = DataType("Sort", level=declaration.level)
                    module.annotations[declaration.node] = {
                        "semanticDefinition": str(declaration.type), "public": declaration.public,
                    }
                elif declaration.kind == "alias":
                    module.types[declaration.node] = declaration.type
                    module.annotations[declaration.node] = {
                        "alias": True, "name": declaration.name, "public": declaration.public,
                        "definition": str(self.static_values[self.symbol(module, declaration.node, declaration.name)].value),
                    }
            for node, kind in module.types.items():
                spec = self.layout_class(kind)
                module.annotations.setdefault(node, {}).update(
                    semanticType=str(self.semantic(kind)),
                    layout=str(spec.type) if spec is not None else None,
                    typeOnly=kind.erased or spec is None,
                )
        graphs = {module.package: {**export_program(module.program, module), "package": module.package,
                                  "files": module.files} for module in order}
        file_checker = Module("", self.entry.program, set())
        for module in order:
            file_checker.types.update(module.types)
            file_checker.bindings.update(module.bindings)
            file_checker.annotations.update(module.annotations)
        variable_views = {
            (f"{module.package}.{name}" if module.package and module is not self.entry else name): {
                "type": str(declaration.type), "semanticType": str(self.semantic(declaration.type)),
                "layout": str(spec.type) if (spec := self.layout_class(declaration.type)) is not None else None,
                "typeOnly": declaration.type.erased or spec is None,
            }
            for module in order for name, declaration in module.declarations.items()
            if declaration.kind == "variable"
        }
        proof_reports, proof_graph = self.proof_descriptions()
        result = {
            **graphs[self.entry.package], "package": self.entry.package, "packageGraphs": graphs,
            "output": self.output, "variables": variables, "objects": objects, "steps": self.steps,
            "proofReports": proof_reports, "proofGraph": proof_graph,
            "variableViews": variable_views,
            "initializationOrder": [self.order_entry(module, declaration.node, "initialize", declaration.name)
                                    for module, declaration in self.initialization_order],
            "executionOrder": self.execution_order,
            "fileGraphs": {
                filename: export_program(program, file_checker) for filename, program in self.file_programs.items()
            },
            "sourceGraph": export_program(self.program, file_checker),
            "semanticTypes": [
                {"name": str(spec.type), "sort": spec.level, "public": spec.public,
                 "builders": [fn.call_name() for fn in self.functions
                              if fn.constructor is not None and not fn.generator
                              and self.same_type(fn.module, fn.node, self.semantic(fn.type), spec.type)]}
                for spec in self.classes.values() if spec.kind == "semantic type"
            ],
            "families": [
                {"name": str(spec.type), "parameterized": not spec.synthetic,
                 "formation": next((fn.call_name() for fn in spec.constructors if fn.generator), None),
                 "cases": [
                     {"name": case, "layout": str(layout.type),
                      "fields": [{"name": name, "type": str(kind),
                                  "const": name in layout.const_fields, "public": public}
                                 for name, (kind, public, _) in layout.fields.items()
                                 if name != layout.family_receiver],
                      "constructor": layout.constructors[0].call_name(),
                      "public": layout.constructors[0].public}
                     for case, declaration in spec.family_cases.items()
                     for layout in (spec.module.declarations[declaration],)]}
                for spec in self.classes.values() if spec.family_cases
            ],
            "functions": [
                {"name": fn.call_name(),
                 "parameters": [(name, str(kind)) for name, kind, _ in fn.parameters],
                 "returns": None if fn.type.name == "Void" else str(fn.type),
                 "semanticReturns": None if fn.type.name == "Void" else str(self.semantic(fn.type)),
                 "layout": str(fn.constructor.type) if fn.constructor is not None else None,
                 "procedure": fn.type.name == "Void", "public": fn.public, "constructor": fn.constructor is not None,
                 "generator": fn.generator, "unnamed": fn.constructor is not None
                    and fn.constructor.family_case is None and not fn.name,
                 "static": fn.static, "contract": fn.contract,
                 "required": fn.required,
                 "owner": str((fn.constructor or fn.receiver or fn.owner).type)}
                for fn in self.functions
            ] + [
                {"name": f"{class_spec.type}.Copy", "parameters": [], "returns": str(class_spec.type),
                 "public": class_spec.public, "implicit": True, "owner": str(class_spec.type),
                 "static": False, "constructor": False, "generator": False, "unnamed": False}
                for class_spec in self.classes.values()
                if not class_spec.synthetic and not class_spec.abstract and (class_spec.type, "Copy") not in self.methods and not class_spec.constructors and class_spec.level != 0
            ],
            "classes": [
                {
                    "name": str(class_spec.type), "sort": class_spec.level, "public": class_spec.public,
                    "abstract": class_spec.abstract,
                    "familySchema": class_spec.family_schema,
                    "familyInstanceLayout": class_spec.family_evidence,
                    "familyCase": class_spec.family_case,
                    "familyCases": dict(class_spec.family_cases),
                    "requiredMethods": [
                        {"name": name, "parameters": [(name, str(kind)) for name, kind, _ in fn.parameters],
                         "returns": None if fn.type.name == "Void" else str(fn.type), "public": fn.public}
                        for name, fn in class_spec.requirements.items()
                    ],
                    "fields": [
                        {"name": name, "type": str(kind), "const": name in class_spec.const_fields, "public": public}
                        for name, (kind, public, _) in class_spec.fields.items()
                    ],
                    "constructors": [function.name or class_spec.family_case or "(unnamed)"
                                     for function in class_spec.constructors],
                    "semanticResults": [str(class_spec.result_contract)] if class_spec.result_contract is not None else [],
                    "resultContract": str(class_spec.result_contract) if class_spec.result_contract is not None else None,
                    "aliases": [
                        {"name": name, "type": str(kind), "public": public}
                        for name, (kind, public, _) in class_spec.aliases.items()
                    ],
                    "evidenceTarget": str(class_spec.target) if class_spec.target is not None else None,
                }
                for class_spec in self.classes.values() if not class_spec.synthetic
            ],
            "generatedPropositions": [
                {
                    "type": str(kind), "semanticType": f"Sort({kind.level})", "layout": str(proposition.schema.type),
                    "sort": kind.level, "schema": str(proposition.schema.type),
                    "source": proposition.source.number, "package": proposition.module.package,
                    "fields": {name: (
                                   format_static(self.normalize_static(proposition.module, proposition.source, value))
                                   if check_only or references(value)
                                   else self.display(self.materialize_static(proposition.module, proposition.source, value))
                               )
                               for name, value in proposition.fields},
                    "aliases": [
                        {"name": name, "type": str(self.normalize_type(
                            proposition.module, proposition.source, replace_type(
                                alias_type, {proposition.schema.symbols[field]: value
                                             for field, value in proposition.fields},
                            ),
                        )), "public": public}
                        for name, (alias_type, public, _) in proposition.schema.aliases.items()
                    ],
                    "evidenceSpecifications": [
                        str(class_spec.type) for class_spec in self.classes.values()
                        if any(not fn.generator and (
                            self.same_type(fn.module, fn.node, self.semantic(fn.type), kind)
                            or fn.type.name == "$type" and fn.type.term in self.symbol_types
                            and self.symbol_types[fn.type.term].layout == proposition.schema.type
                        ) for fn in class_spec.constructors)
                    ],
                }
                for kind, proposition in self.propositions.items()
            ],
        }
        if check_only:
            result["theory"] = self.formal_graph(reports)
            result["execution"] = "class specification checking"
            result["output"] = [f"{report['term']} : {report['type']}" for report in reports]
        return result
