"""External adapter: Nod source descriptions to explicit Bridges requirements.

Only this adapter imports Nod. The integer subsystem and evaluator stay independent.
Translation preserves descriptions; it neither runs programs nor proves Req facts.
"""

from __future__ import annotations

from dataclasses import replace

from node import Node
from nod.language import Composer, LanguageError, Program, parse, run_source
from nod import standard

from .language import BridgesError
from .relations import RelationGraph


class _Scope:
    def __init__(self, name: str, parent: _Scope | None = None) -> None:
        self.name, self.parent = name, parent
        self.bindings: dict[str, str] = {}

    def find(self, name: str) -> str | None:
        if name in self.bindings:
            return self.bindings[name]
        return self.parent.find(name) if self.parent else None


class _Lower:
    def __init__(self, program: Program) -> None:
        self.p, self.out = program, RelationGraph()
        self.global_scope = _Scope("")
        self.packages: dict[str, _Scope] = {}
        self.classes: dict[str, _Scope] = {}
        self.declarations: dict[Node, str] = {}
        self.alias_sources: dict[str, Node] = {}
        self.spans: dict[Node, tuple[int, int]] = {}
        self.generated = 0
        self.files: dict[Node, str] = {
            node: info.file or "main.nod" for node, info in program.descriptions.items()
        }
        offsets = {entry["node"]: (entry["start"], entry["end"]) for entry in program.occurrences}
        for node in program.graph.node_order:
            info = program.description(node)
            if node.number in offsets:
                self.spans[node] = offsets[node.number]
            elif info.children:
                spans = [self.spans[child] for child in info.children if child in self.spans]
                if spans:
                    self.spans[node] = min(start for start, _ in spans), max(end for _, end in spans)

    def origin(self, node: Node) -> dict[str, object]:
        info = self.p.description(node)
        start, end = self.spans.get(node, (0, 0))
        return {"node": node.number, "kind": info.kind, "line": info.line,
                "column": info.column, "start": start, "end": end,
                "file": self.files[node]}

    def req(self, node: Node, name: str, *args: str | int) -> None:
        self.out.require(name, *args, source=self.origin(node))

    def fresh(self, scope: _Scope, role: str, source: Node) -> str:
        self.generated += 1
        name = f"{scope.name + '.' if scope.name else ''}_{role}_{self.generated}"
        symbol = self.out.symbol(name, self.origin(source))
        if scope.name:
            self.req(source, "Req_InContext", scope.name, symbol)
        return symbol

    def declare(self, scope: _Scope, name: str, source: Node) -> str:
        symbol = f"{scope.name + '.' if scope.name else ''}{name}"
        if name in scope.bindings:
            self.generated += 1
            symbol += f"._duplicate_{self.generated}"
        else:
            scope.bindings[name] = symbol
        self.out.symbol(symbol, self.origin(source))
        self.declarations[source] = symbol
        self.req(source, "Req_Name", symbol, name)
        self.req(source, "Req_DeclarationFile", symbol, self.files[source])
        if scope.name:
            self.req(source, "Req_InContext", scope.name, symbol)
        return symbol

    def builtin(self, source: Node, name: str, level: str = "") -> str:
        symbol = self.out.symbol(f"builtin.{name}" + (f"_{level}" if level else ""))
        self.req(source, "Req_Builtin", symbol, name, level)
        return symbol

    def resolve(self, scope: _Scope, name: str, source: Node) -> str:
        if name in ("Type", "Prop"):
            return self.builtin(source, "Sort", "1" if name == "Type" else "0")
        if name in ("Int", "Bool", "Float", "String", "SortU"):
            return self.builtin(source, name)
        exact = scope.find(name) or self.global_scope.find(name)
        if exact:
            return exact
        head, *tail = name.split(".")
        base = scope.find(head)
        if base:
            for member in tail:
                class_scope = self.classes.get(base)
                if class_scope is not None and member in class_scope.bindings:
                    base = class_scope.bindings[member]
                else:
                    result = self.fresh(scope, "member", source)
                    self.req(source, "Req_Member", result, base, member)
                    base = result
            return base
        # An external symbol is explicit, never silently treated as a checked binding.
        package = scope
        while package.parent is not None and package.parent is not self.global_scope:
            package = package.parent
        qualifier = "" if package.name == "main" else package.name + "."
        symbol = self.out.symbol(f"external.{qualifier}{name}", self.origin(source))
        self.req(source, "Req_ExternalReference", symbol, package.name, name)
        self.req(source, "Req_InContext", package.name, symbol)
        return symbol

    def unwrap(self, node: Node) -> tuple[Node, bool, bool]:
        public = static = False
        while self.p.description(node).kind in ("public_item", "static_function", "item", "statement"):
            info = self.p.description(node)
            public |= info.kind == "public_item"
            static |= info.kind == "static_function"
            node = info.children[0]
        return node, public, static

    def register(self, node: Node, scope: _Scope) -> None:
        node, _, _ = self.unwrap(node)
        info = self.p.description(node)
        args, kind = info.children, info.kind
        if kind in ("class_decl", "abstract_class", "define_decl", "type_alias"):
            name = self.p.name(args[0])
            symbol = self.declare(scope, name, node)
            if kind in ("class_decl", "abstract_class"):
                child = self.classes[symbol] = _Scope(symbol, scope)
                for field in args[1:]:
                    if self.p.description(field).kind == "abstract_member":
                        field = self.p.description(field).children[0]
                    field_info = self.p.description(field)
                    if field_info.kind.startswith("class_sort"):
                        continue
                    if field_info.kind in ("required_method", "required_procedure", "public_required_method"):
                        actual = field_info.children[0] if field_info.kind == "public_required_method" else field
                        method = self.p.description(actual)
                        self.declare(child, self.p.name(method.children[0]), actual)
                    elif field_info.kind == "public_abstract_alias":
                        self.register_field(field_info.children[0], child)
                    else:
                        self.register_field(field, child)
        elif kind in ("declaration", "const_declaration"):
            actual = args[0] if kind == "const_declaration" else node
            self.declare(scope, self.p.name(self.p.description(actual).children[1]), actual)
        elif kind in ("function", "procedure", "constructor", "contract_function"):
            path = self.p.path(args[1] if kind == "contract_function" else args[0])
            if kind == "constructor":
                owner = self.resolve(scope, path, node)
                if owner in self.classes:
                    path += ".constructor"
                elif "." in path:
                    parent, name = path.rsplit(".", 1)
                    path = parent + ".constructor_" + name
                else:
                    path += ".constructor"
            self.declare(scope, path, node)

    def register_field(self, node: Node, scope: _Scope) -> None:
        info = self.p.description(node)
        if info.kind in ("type_alias", "public_type_alias"):
            symbol = self.declare(scope, self.p.name(info.children[0]), node)
            self.alias_sources[symbol] = info.children[1]
        else:
            _, name, _, _ = self.p.binding(node)
            if name is None:
                raise self.p.fail("translation", node, "Stored fields require a name")
            self.declare(scope, name, node)

    def expr(self, node: Node, scope: _Scope) -> str:
        node = self.p.type_node(node)
        info = self.p.description(node)
        args, kind = info.children, info.kind
        if kind in ("variable", "named_type"):
            return self.resolve(scope, self.p.path(args[0]), node)
        if kind in ("sort", "sort_type"):
            return self.builtin(node, "Sort", self.p.text(args[0]))
        if kind in ("integer", "decimal", "string", "boolean", "nil_literal"):
            result = self.fresh(scope, kind, node)
            self.req(node, "Req_Literal", result, kind, self.p.text(args[0]))
            return result
        if kind == "arrow_type":
            domain, _, codomain = args
            left = self.p.type_node(domain)
            result = self.fresh(scope, "function_type", node)
            if self.p.description(left).kind == "annotation":
                binder_node, domain = self.p.description(left).children
                binder_node = self.p.type_node(binder_node)
                binder_info = self.p.description(binder_node)
                if binder_info.kind != "variable":
                    raise self.p.fail("translation", left, "Function binder must be named")
                name = self.p.path(binder_info.children[0])
                child = _Scope(result, scope)
                binder = self.declare(child, name, left)
                domain_value = self.expr(domain, scope)
                codomain_value = self.expr(codomain, child)
                self.req(node, "Req_DependentFunctionType", result, binder, domain_value, codomain_value)
            else:
                self.req(node, "Req_FunctionType", result, self.expr(domain, scope), self.expr(codomain, scope))
            return result
        if kind in ("layout_type", "erased_type"):
            result = self.fresh(scope, "view", node)
            self.req(node, "Req_LayoutType" if kind == "layout_type" else "Req_TypeOnly",
                     result, *(self.expr(arg, scope) for arg in args))
            return result
        if kind in ("call", "result_application"):
            target = self.resolve(scope, self.p.path(args[0]), node) if kind == "result_application" else self.expr(args[0], scope)
            values = [self.expr(arg, scope) for arg in self.p.description(args[1]).children]
            result = self.fresh(scope, "call", node)
            self.req(node, "Req_Apply", result, target, *values)
            return result
        if kind == "member":
            result = self.fresh(scope, "member", node)
            self.req(node, "Req_Member", result, self.expr(args[0], scope), self.p.name(args[1]))
            return result
        if kind in ("unary", "binary"):
            result = self.fresh(scope, "operation", node)
            operator = self.p.text(args[0 if kind == "unary" else 1])
            operands = args[1:] if kind == "unary" else (args[0], args[2])
            self.req(node, "Req_Operation", result, operator, *(self.expr(arg, scope) for arg in operands))
            return result
        if kind == "annotation":
            result = self.fresh(scope, "annotation", node)
            self.req(node, "Req_Annotation", result, self.expr(args[0], scope), self.expr(args[1], scope))
            return result
        if kind == "class_literal":
            result = self.fresh(scope, "class_value", node)
            self.req(node, "Req_ClassValue", result, self.expr(args[0], scope))
            for index, initializer in enumerate(self.p.description(args[1]).children):
                name, expression = self.p.description(initializer).children
                self.req(initializer, "Req_InitializerField", result, index, self.p.name(name), self.expr(expression, scope))
            return result
        raise self.p.fail("translation", node, f"Unsupported expression category '{kind}'; no partial translation returned")

    def field(self, node: Node, scope: _Scope, owner: str, index: int) -> None:
        info = self.p.description(node)
        symbol = self.declarations[node]
        if info.kind in ("type_alias", "public_type_alias"):
            self.req(node, "Req_InContext", scope.name, symbol)
            self.req(node, "Req_TypeAlias", symbol, self.expr(info.children[1], scope))
            if info.kind == "public_type_alias":
                self.req(node, "Req_Public", symbol)
            return
        domain, _, constant, public = self.p.binding(node)
        self.req(node, "Req_ClassField", owner, symbol, index)
        self.req(node, "Req_HasType", symbol, self.expr(domain, scope))
        if constant:
            self.req(node, "Req_Const", symbol)
        if public:
            self.req(node, "Req_Public", symbol)

    def function(self, node: Node, scope: _Scope, public: bool, static: bool, required: bool = False) -> str:
        info = self.p.description(node)
        args, kind = info.children, info.kind
        symbol = self.declarations[node]
        if required:
            owner = scope.name
        else:
            path = self.p.path(args[1] if kind == "contract_function" else args[0])
            owner_name = path if kind == "constructor" and self.resolve(scope, path, node) in self.classes else path.rpartition(".")[0]
            owner = self.resolve(scope, owner_name, node) if owner_name else scope.name
        child = _Scope(symbol, self.classes.get(owner, scope))
        self.req(node, "Req_RequiredMethod" if required else "Req_Constructor" if kind == "constructor"
                 else "Req_StaticFunction" if static else "Req_Method", symbol, owner)
        selector = path.rsplit(".", 1)[-1] if not required else self.p.name(args[0])
        if kind == "constructor" and self.resolve(scope, path, node) in self.classes:
            selector = ""
        self.req(node, "Req_FunctionName", symbol, selector)
        if public:
            self.req(node, "Req_Public", symbol)
        if kind == "constructor" or not static and not required and owner in self.classes:
            receiver = self.out.symbol(f"{symbol}.this", self.origin(node))
            child.bindings["this"] = receiver
            self.req(node, "Req_Receiver", symbol, receiver, owner)
            self.req(node, "Req_InContext", symbol, receiver)
        if kind == "contract_function":
            contract = self.expr(args[0], child)
            self.req(node, "Req_Implements", symbol, contract)
            expression = self.alias_sources.get(contract)
            index = 0
            while expression is not None:
                expression = self.p.type_node(expression)
                contract_info = self.p.description(expression)
                if contract_info.kind != "arrow_type":
                    break
                left = self.p.type_node(contract_info.children[0])
                if self.p.description(left).kind == "annotation":
                    binder = self.p.type_node(self.p.description(left).children[0])
                    name = self.p.path(self.p.description(binder).children[0])
                    parameter = self.declare(child, name, left)
                    self.req(left, "Req_ContractParameter", symbol, parameter, index)
                index += 1
                expression = contract_info.children[2]
        else:
            params = args[1]
            for index, parameter in enumerate(self.p.description(params).children):
                domain, name, constant, _ = self.p.binding(parameter)
                type_name = self.p.type_node(domain)
                type_info = self.p.description(type_name)
                unwrapped = self.p.type_node(type_info.children[0]) if type_info.kind == "erased_type" else type_name
                domain_info = self.p.description(unwrapped)
                candidate = self.p.path(domain_info.children[0]) if domain_info.kind == "variable" else None
                input_name = name or (candidate if kind == "constructor" and candidate and "." not in candidate else f"arg{index}")
                schema = self.classes.get(owner)
                schema_member = schema.bindings[candidate] if kind == "constructor" and schema and candidate in schema.bindings else None
                domain_value = self.expr(domain, child) if schema_member is None else schema_member
                param = self.declare(child, input_name, parameter)
                if schema_member is not None:
                    self.req(parameter, "Req_SchemaParameter", symbol, param, index, schema_member)
                else:
                    self.req(parameter, "Req_Parameter", symbol, param, index, domain_value)
                if constant:
                    self.req(parameter, "Req_Const", param)
            no_result = kind in ("procedure", "required_procedure")
            if no_result:
                self.req(node, "Req_NoResult", symbol)
            else:
                self.req(node, "Req_Result", symbol, self.expr(args[2], child))
        if not required:
            self.req(node, "Req_Body", symbol, self.block(args[-1], child))
        return symbol

    def block(self, node: Node, parent: _Scope) -> str:
        result = self.fresh(parent, "block", node)
        self.req(node, "Req_Block", result)
        scope = _Scope(result, parent)
        for index, child in enumerate(self.p.description(node).children):
            statement = self.statement(child, scope)
            self.req(child, "Req_Statement", result, index, statement)
        return result

    def statement(self, node: Node, scope: _Scope) -> str:
        node, public, static = self.unwrap(node)
        info = self.p.description(node)
        args, kind = info.children, info.kind
        if kind in ("class_decl", "abstract_class"):
            symbol = self.declarations[node]
            self.req(node, "Req_InContext", scope.name, symbol)
            domain = None
            if len(args) > 1:
                annotation = self.p.description(args[1])
                if annotation.kind == "class_sort_level":
                    domain = self.builtin(args[1], "Sort", self.p.text(annotation.children[0]))
                elif annotation.kind == "class_sort_name":
                    domain = self.resolve(scope, self.p.path(annotation.children[0]), args[1])
            if domain is None:
                domain = self.builtin(node, "Sort", "1")
            self.req(node, "Req_IsClass", symbol, domain)
            if kind == "abstract_class":
                self.req(node, "Req_Abstract", symbol)
            if public:
                self.req(node, "Req_Public", symbol)
            index = 0
            for field in args[1:]:
                if self.p.description(field).kind == "abstract_member":
                    field = self.p.description(field).children[0]
                field_info = self.p.description(field)
                if field_info.kind.startswith("class_sort"):
                    continue
                if field_info.kind in ("required_method", "required_procedure", "public_required_method"):
                    actual = field_info.children[0] if field_info.kind == "public_required_method" else field
                    self.function(actual, self.classes[symbol], field_info.kind == "public_required_method", False, True)
                elif field_info.kind == "public_abstract_alias":
                    actual = field_info.children[0]
                    self.field(actual, self.classes[symbol], symbol, index)
                    self.req(field, "Req_Public", self.declarations[actual])
                    self.req(field, "Req_MemberOrder", symbol, len([
                        key for key in self.out._facts if key[0] == "Req_MemberOrder" and key[1] == symbol
                    ]), self.declarations[actual])
                else:
                    self.field(field, self.classes[symbol], symbol, index)
                    self.req(field, "Req_MemberOrder", symbol, len([
                        key for key in self.out._facts if key[0] == "Req_MemberOrder" and key[1] == symbol
                    ]), self.declarations[field])
                    if field_info.kind not in ("type_alias", "public_type_alias"):
                        index += 1
            return symbol
        if kind in ("function", "constructor", "procedure", "contract_function"):
            return self.function(node, scope, public, static)
        if kind in ("define_decl", "type_alias"):
            symbol = self.declarations.get(node) or self.declare(scope, self.p.name(args[0]), node)
            self.req(node, "Req_InContext", scope.name, symbol)
            self.req(node, "Req_Define" if kind == "define_decl" else "Req_TypeAlias", symbol, self.expr(args[1], scope))
            if public:
                self.req(node, "Req_Public", symbol)
            return symbol
        if kind == "const_declaration":
            symbol = self.statement(args[0], scope)
            self.req(node, "Req_Const", symbol)
            if public:
                self.req(node, "Req_Public", symbol)
            return symbol
        if kind == "declaration":
            symbol = self.declarations.get(node) or self.declare(scope, self.p.name(args[1]), node)
            self.req(node, "Req_InContext", scope.name, symbol)
            self.req(node, "Req_HasType", symbol, self.expr(args[0], scope))
            if len(args) == 3:
                self.req(node, "Req_Initialize", symbol, self.expr(args[2], scope))
            if public:
                self.req(node, "Req_Public", symbol)
            return symbol
        result = self.fresh(scope, kind, node)
        if kind in ("assignment", "annotation"):
            self.req(node, "Req_Assign" if kind == "assignment" else "Req_Annotation",
                     result, self.expr(args[0], scope), self.expr(args[1], scope))
        elif kind in ("return_stmt", "print_stmt", "require_stmt", "check_command", "expression_statement"):
            predicate = {"return_stmt": "Req_Return", "print_stmt": "Req_Print", "require_stmt": "Req_Require",
                         "check_command": "Req_Check", "expression_statement": "Req_Evaluate"}[kind]
            self.req(node, predicate, result, self.expr(args[0], scope))
        elif kind in ("if_stmt", "while_stmt"):
            self.req(node, "Req_If" if kind == "if_stmt" else "Req_While", result,
                     self.expr(args[0], scope), *(self.block(arg, scope) for arg in args[1:]))
        elif kind == "match_stmt":
            cases = []
            for clause in args[1:]:
                layout, name, body = self.p.description(clause).children
                case = self.fresh(scope, "case", clause)
                child = _Scope(case, scope)
                binding = self.declare(child, self.p.name(name), clause)
                self.req(clause, "Req_Case", case, self.resolve(scope, self.p.path(layout), clause),
                         binding, self.block(body, child))
                cases.append(case)
            self.req(node, "Req_Match", result, self.expr(args[0], scope), *cases)
        else:
            raise self.p.fail("translation", node, f"Unsupported statement '{kind}'; no partial output returned")
        return result

    def run(self) -> dict[str, object]:
        for block in self.p.top():
            path = self.p.path(self.p.description(block).children[0])
            symbol = self.out.symbol(path, self.origin(block))
            if path not in self.packages:
                self.packages[path] = _Scope(path, self.global_scope)
                self.global_scope.bindings[path] = symbol
            self.req(block, "Req_Package", symbol, path)
            fragment = len([key for key in self.out._facts if key[0] == "Req_PackageFragment" and key[1] == symbol])
            role = "entry" if self.files[block] == "main.nod" else "standard" if standard.protected(path) else "additional"
            self.req(block, "Req_PackageFragment", symbol, fragment, role)
        if "main" in self.packages:
            self.req(self.p.top()[0], "Req_Entry", "main")
        for path in self.packages:
            if standard.protected(path):
                self.req(self.p.top()[0], "Req_Protected", path)
        for block in self.p.top():
            path, *items = self.p.description(block).children
            scope = self.packages[self.p.path(path)]
            for item in items:
                actual, _, _ = self.unwrap(item)
                if self.p.description(item).kind != "import_decl" and self.p.description(actual).kind not in (
                    "function", "procedure", "constructor", "contract_function",
                ):
                    self.register(item, scope)
            for name, symbol in scope.bindings.items():
                self.global_scope.bindings[f"{scope.name}.{name}"] = symbol
        for block in self.p.top():
            path, *items = self.p.description(block).children
            scope = self.packages[self.p.path(path)]
            for item in items:
                actual, _, _ = self.unwrap(item)
                if self.p.description(actual).kind in ("function", "procedure", "constructor", "contract_function"):
                    self.register(item, scope)
            for name, symbol in scope.bindings.items():
                self.global_scope.bindings[f"{scope.name}.{name}"] = symbol
        for block in self.p.top():
            path, *items = self.p.description(block).children
            scope = self.packages[self.p.path(path)]
            # Package context is a declaration, not a fictional given-parameter context.
            scope_symbol = self.global_scope.bindings[scope.name]
            for item in items:
                if self.p.description(item).kind == "import_decl":
                    target = self.p.path(self.p.description(item).children[0])
                    symbol = self.out.symbol(target, self.origin(item))
                    self.req(item, "Req_Import", scope_symbol, symbol)
                else:
                    # Scope identity used in relations is explicit even for the implicit root package.
                    self.out.symbol(scope.name, self.origin(block))
                    statement = self.statement(item, scope)
                    index = len([key for key in self.out._facts if key[0] == "Req_TopLevel" and key[1] == scope.name])
                    self.req(item, "Req_TopLevel", scope.name, index, statement)
        return self.out.export()


def _programs(source: str, sources: dict[str, str] | None) -> Program:
    if sources is not None and (not isinstance(sources, dict) or any(
        not isinstance(key, str) or not isinstance(value, str) for key, value in sources.items()
    )):
        raise BridgesError("input", "sources must map filenames to source strings")
    supplied = sources or {}
    if len(supplied) > 32 or sum(map(len, supplied.values())) > 128000:
        raise BridgesError("limit", "Too many additional sources")
    if any(not name or name == "main.nod" or "\\" in name or ":" in name or
           any(part in ("", ".", "..") for part in name.split("/")) for name in supplied):
        raise BridgesError("input", "Source filenames must be safe relative paths other than main.nod")
    programs = [(name, parse(text)) for name, text in [("main.nod", source), *sorted(supplied.items())]]
    for filename, program in programs:
        if any(standard.protected(program.path(program.description(block).children[0])) for block in program.top()):
            raise BridgesError("ownership", f"User file {filename} cannot define a protected standard package")
    loaded: set[str] = set()
    for _, program in programs:
        for block in program.top():
            for item in program.description(block).children[1:]:
                if program.description(item).kind != "import_decl":
                    continue
                package = program.path(program.description(item).children[0])
                if package not in loaded and (text := standard.source(package)) is not None:
                    loaded.add(package)
                    programs.append((package.replace(".", "/") + ".nod", parse(text)))
    composer = Composer(400000)
    top = []
    for filename, program in programs:
        mapping = {program.graph.root: composer.graph.root}
        nodes_by_number = {node.number: node for node in program.graph.node_order}
        for node in program.graph.node_order[1:]:
            info = program.description(node)
            if info.token:
                copied = composer.graph.create_node(value=node.value)
                composer.graph.edit_link(copied, 0, composer.graph.root)
                composer.descriptions[copied] = replace(info, file=filename)
                composer.tokens.append(copied)
            else:
                copied = composer.compose(info.kind, tuple(mapping[child] for child in info.children))
                composer.descriptions[copied] = replace(composer.descriptions[copied], file=filename)
            mapping[node] = copied
        for occurrence in program.occurrences:
            original = nodes_by_number[occurrence["node"]]
            composer.occurrences.append({**occurrence, "node": mapping[original].number})
        top.extend(mapping[block] for block in program.top())
    start = composer.compose("start", tuple(top))
    final = composer.compose("program", (start,))
    return Program(composer.graph.commit(), final, composer.descriptions, tuple(composer.tokens),
                   tuple(composer.occurrences), tuple(top))


def translate(source: str, *, check: bool = True, sources: dict[str, str] | None = None) -> dict[str, object]:
    if not isinstance(check, bool):
        raise BridgesError("input", "check must be true or false")
    program = _programs(source, sources)
    if not program.top():
        raise LanguageError("translation", "Supply at least one package block")
    checked = run_source(source, sources=sources, check_only=True) if check else None
    result = _Lower(program).run()
    result.update(
        checked=check,
        oracleCheck=check,
        independentCheck=False,
        validation="Nod specifications checked; execution disabled." if check else
                   "Descriptions translated only; typing and unresolved references are not validated.",
        sourceNodes=len(program.descriptions),
        packages=sorted(checked["packageGraphs"]) if checked else sorted({
            program.path(program.description(block).children[0]) for block in program.top()
        }),
        externalSymbols=[name for name in result["graph"]["nodes"]
                         if name["kind"] == "Symbol" and name["label"].startswith("external.")],
    )
    return result
