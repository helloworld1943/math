"""Nod syntax adapter to explicit semantic X facts and composition assertions."""

import json
import re

from node import Node
from nod import standard
from nod.language import Program, parse

from .x_language import MAX_X, Ref, fail


class Lower:
    def __init__(self):
        self.symbols: list[str] = []
        self.facts: list[tuple[str, tuple, dict]] = []
        self.used: set[str] = set()
        self.shared: dict[tuple, str] = {}
        self.containers: dict[str, str | None] = {}
        self.program = self.fresh("program")
        self.p: Program
        self.filename = ""

    def fresh(self, hint: str, context: str | None = None) -> str:
        base = re.sub(r"[^A-Za-z_0-9]", "_", hint)
        if not base or base[0].isdigit():
            base = "n_" + base
        symbol, suffix = base, 1
        while symbol in self.used:
            suffix += 1
            symbol = f"{base}_{suffix}"
        self.used.add(symbol)
        self.symbols.append(symbol)
        self.containers[symbol] = context
        return symbol

    def req(self, name: str, *args, source: Node | None = None):
        origin = {"file": self.filename}
        if source is not None:
            info = self.p.description(source)
            origin.update(sourceLine=info.line, sourceColumn=info.column)
        self.facts.append((name, args, origin))

    def item_assertions(self):
        """Expose container-item classifications; no entity or return handle is created."""
        from .composition import COMPOSITION
        definitions = {args[0].name: name for name, args, _ in self.facts
                       if COMPOSITION.schemas[name].role}
        emitted, facts = set(), []
        for name, args, origin in self.facts:
            if name == "Req_Item":
                owner, _, child = args
                template = next(template for template in COMPOSITION.templates[name]
                                if template[0] == definitions[owner.name])
                group = template[2]
                if (group, child.name) not in emitted:
                    emitted.add((group, child.name))
                    facts.append((group, (child,), origin))
            facts.append((name, args, origin))
        self.facts = facts

    def own(self, owner: str, child: str, source: Node):
        self.req("Req_InContext", Ref(owner), Ref(child), source=source)

    def constant(self, predicate: str, value) -> str:
        key = (predicate, value)
        if key not in self.shared:
            self.shared[key] = self.fresh(str(value) if predicate == "Req_BuiltinType" else "sort")
            self.req(predicate, Ref(self.shared[key]), value)
        return self.shared[key]

    def expr(self, node: Node, scope: str) -> str:
        node = self.p.type_node(node)
        info = self.p.description(node)
        args, kind = info.children, info.kind
        if kind in ("variable", "named_type"):
            spelling = self.p.path(args[0])
            if spelling in ("Int", "Bool", "Float", "String", "SortU"):
                return self.constant("Req_BuiltinType", spelling)
            if spelling in ("Type", "Prop"):
                return self.constant("Req_Sort", 1 if spelling == "Type" else 0)
            result = self.fresh("ref_" + spelling, scope)
            self.req("Req_Reference", Ref(result), Ref(scope), spelling, source=node)
            return result
        if kind in ("sort", "sort_type"):
            return self.constant("Req_Sort", int(self.p.text(args[0])))
        result = self.fresh({"integer": "integer", "decimal": "float", "call": "call",
                             "binary": "operation", "unary": "operation", "erased_type": "type_view",
                             "layout_type": "view", "arrow_type": "function_type",
                             "class_literal": "record"}.get(kind, kind), scope)
        if kind in ("integer", "decimal", "string", "boolean", "nil_literal"):
            predicates = {"integer": "Req_IntegerLiteral", "decimal": "Req_FloatLiteral",
                          "string": "Req_StringLiteral", "boolean": "Req_BooleanLiteral",
                          "nil_literal": "Req_Nil"}
            values = () if kind == "nil_literal" else (
                int(self.p.text(args[0])) if kind == "integer" else self.p.string(args[0])
                if kind == "string" else self.p.text(args[0]),)
            self.req(predicates[kind], Ref(result), *values, source=node)
        elif kind == "arrow_type":
            domain, _, codomain = args
            domain = self.p.type_node(domain)
            if self.p.description(domain).kind == "annotation":
                self.own(scope, result, node)
                binder, domain_type = self.p.description(domain).children
                binder = self.p.type_node(binder)
                if self.p.description(binder).kind != "variable":
                    raise self.p.fail("translation", binder, "Dependent binders require a name")
                name = self.p.path(self.p.description(binder).children[0])
                parameter = self.fresh(name, result)
                self.req("Req_IsVar", Ref(parameter), source=binder)
                self.req("Req_Name", Ref(parameter), name, source=binder)
                self.own(result, parameter, binder)
                declared = self.expr(domain_type, scope)
                self.req("Req_DeclaredType", Ref(parameter), Ref(declared), source=domain)
                target = self.expr(codomain, result)
                self.req("Req_DependentFunctionType", Ref(result), Ref(parameter), Ref(target), source=node)
            else:
                left, right = self.expr(domain, scope), self.expr(codomain, scope)
                self.req("Req_FunctionType", Ref(result), Ref(left), Ref(right), source=node)
        elif kind in ("layout_type", "erased_type", "annotation"):
            operands = [self.expr(arg, scope) for arg in args]
            name = {"layout_type": "Req_LayoutType", "erased_type": "Req_TypeOnly",
                    "annotation": "Req_Annotation"}[kind]
            self.req(name, Ref(result), *(Ref(value) for value in operands), source=node)
        elif kind == "call":
            target = self.expr(args[0], scope)
            values = [self.expr(arg, scope) for arg in self.p.description(args[1]).children]
            self.req("Req_Apply", Ref(result), Ref(target), *(Ref(value) for value in values), source=node)
        elif kind == "member":
            target = self.expr(args[0], scope)
            self.req("Req_Member", Ref(result), Ref(target), self.p.name(args[1]), source=node)
        elif kind in ("binary", "unary"):
            operator = self.p.text(args[0] if kind == "unary" else args[1])
            operands = args[1:] if kind == "unary" else (args[0], args[2])
            values = [self.expr(arg, scope) for arg in operands]
            self.req("Req_Operation", Ref(result), operator, *(Ref(value) for value in values), source=node)
        elif kind == "class_literal":
            layout = self.expr(args[0], scope)
            self.req("Req_ClassValue", Ref(result), Ref(layout), source=node)
            for index, initializer in enumerate(self.p.description(args[1]).children):
                name, value = self.p.description(initializer).children
                expression = self.expr(value, scope)
                self.req("Req_InitializerField", Ref(result), index, self.p.name(name), Ref(expression), source=initializer)
        else:
            raise self.p.fail("translation", node, f"No semantic lowering for expression {kind}")
        return result

    def binding(self, node: Node, owner: str) -> str:
        domain, name, constant, public = self.p.binding(node)
        result = self.fresh(name or "input", owner)
        self.req("Req_IsVar", Ref(result), source=node)
        self.own(owner, result, node)
        if name is not None:
            self.req("Req_Name", Ref(result), name, source=node)
        else:
            self.req("Req_Anonymous", Ref(result), source=node)
        declared = self.expr(domain, owner)
        self.req("Req_DeclaredType", Ref(result), Ref(declared), source=node)
        for enabled, predicate in ((constant, "Req_Const"), (public, "Req_Public")):
            if enabled:
                self.req(predicate, Ref(result), source=node)
        return result

    def block(self, node: Node, owner: str) -> str:
        result = self.fresh("body", owner)
        self.req("Req_IsBlock", Ref(result), source=node)
        self.own(owner, result, node)
        for index, child in enumerate(self.p.description(node).children):
            statement = self.statement(child, result)
            self.req("Req_Item", Ref(result), index, Ref(statement), source=child)
        return result

    def statement(self, node: Node, scope: str) -> str:
        public = static = constant = False
        while self.p.description(node).kind in (
            "item", "statement", "public_item", "static_function", "abstract_member",
            "public_abstract_alias", "public_required_method", "const_field", "public_const_field",
        ):
            info = self.p.description(node)
            public |= info.kind.startswith("public")
            static |= info.kind == "static_function"
            constant |= info.kind in ("const_field", "public_const_field")
            node = info.children[0]
        info = self.p.description(node)
        args, kind = info.children, info.kind
        if kind in ("field", "public_field", "parameter", "const_parameter", "declaration", "const_declaration"):
            result = self.binding(node, scope)
            actual = args[0] if kind == "const_declaration" else node
            children = self.p.description(actual).children
            if self.p.description(actual).kind == "declaration" and len(children) > 2:
                value = self.expr(children[2], scope)
                self.req("Req_Initialize", Ref(result), Ref(value), source=node)
        elif kind in ("class_decl", "abstract_class"):
            result = self.fresh(self.p.name(args[0]), scope)
            self.req("Req_IsClass", Ref(result), source=node)
            self.req("Req_Name", Ref(result), self.p.name(args[0]), source=node)
            self.own(scope, result, node)
            target, fields = None, []
            for child in args[1:]:
                item = self.p.description(child)
                if item.kind == "class_sort_name":
                    spelling = self.p.path(item.children[0])
                    if spelling in ("Type", "Prop"):
                        target = self.constant("Req_Sort", 1 if spelling == "Type" else 0)
                    else:
                        target = self.fresh("class_target", scope)
                        self.req("Req_Reference", Ref(target), Ref(scope), spelling, source=child)
                elif item.kind == "class_sort_level":
                    target = self.constant("Req_Sort", int(self.p.text(item.children[0])))
                else:
                    fields.append(child)
            self.req("Req_SortOf", Ref(result), Ref(target or self.constant("Req_Sort", 1)), source=node)
            if kind == "abstract_class":
                self.req("Req_Abstract", Ref(result), source=node)
            for index, child in enumerate(fields):
                field = self.statement(child, result)
                self.req("Req_Item", Ref(result), index, Ref(field), source=child)
        elif kind in ("function", "procedure", "constructor", "contract_function",
                      "required_method", "required_procedure"):
            result = self.fresh("function", scope)
            self.req("Req_IsFunction", Ref(result), source=node)
            self.own(scope, result, node)
            required = kind.startswith("required")
            path = self.p.name(args[0]) if required else self.p.path(args[1] if kind == "contract_function" else args[0])
            self.req("Req_FunctionPath", Ref(result), path, source=node)
            if required:
                self.req("Req_Required", Ref(result), source=node)
            if kind == "constructor":
                self.req("Req_Constructor", Ref(result), source=node)
            if kind == "contract_function":
                contract = self.expr(args[0], result)
                self.req("Req_Contract", Ref(result), Ref(contract), source=node)
            else:
                for index, parameter in enumerate(self.p.description(args[1]).children):
                    value = self.binding(parameter, result)
                    self.req("Req_Parameter", Ref(result), index, Ref(value), source=parameter)
                if kind in ("procedure", "required_procedure"):
                    self.req("Req_NoResult", Ref(result), source=node)
                else:
                    target = self.expr(args[2], result)
                    self.req("Req_Result", Ref(result), Ref(target), source=node)
            if not required:
                body = self.block(args[-1], result)
                self.req("Req_Body", Ref(result), Ref(body), source=node)
        elif kind in ("type_alias", "public_type_alias", "define_decl"):
            result = self.fresh(self.p.name(args[0]), scope)
            target = self.expr(args[1], scope)
            self.req("Req_Define" if kind == "define_decl" else "Req_TypeAlias", Ref(result), Ref(target), source=node)
            self.req("Req_Name", Ref(result), self.p.name(args[0]), source=node)
            self.own(scope, result, node)
            public |= kind == "public_type_alias"
        else:
            result = self.fresh(kind.removesuffix("_stmt"), scope)
            self.own(scope, result, node)
            simple = {"assignment": "Req_Assign", "print_stmt": "Req_Print", "return_stmt": "Req_Return",
                      "require_stmt": "Req_Require", "expression_statement": "Req_Evaluate", "check_command": "Req_Check"}
            if kind in simple:
                values = [self.expr(arg, scope) for arg in args]
                self.req(simple[kind], Ref(result), *(Ref(value) for value in values), source=node)
            elif kind in ("if_stmt", "while_stmt"):
                condition = self.expr(args[0], scope)
                bodies = [self.block(child, result) for child in args[1:]]
                self.req("Req_If" if kind == "if_stmt" else "Req_While",
                         Ref(result), Ref(condition), *(Ref(value) for value in bodies), source=node)
            elif kind == "match_stmt":
                subject = self.expr(args[0], scope)
                cases = []
                for clause in args[1:]:
                    layout_node, binder_node, body_node = self.p.description(clause).children
                    case = self.fresh("case", result)
                    binder = self.fresh(self.p.name(binder_node), case)
                    self.req("Req_IsVar", Ref(binder), source=binder_node)
                    self.req("Req_Name", Ref(binder), self.p.name(binder_node), source=binder_node)
                    self.own(case, binder, binder_node)
                    layout = self.fresh("case_layout", scope)
                    self.req("Req_Reference", Ref(layout), Ref(scope), self.p.path(layout_node), source=layout_node)
                    body = self.block(body_node, case)
                    self.req("Req_Case", Ref(case), Ref(layout), Ref(binder), Ref(body), source=clause)
                    self.own(result, case, clause)
                    cases.append(case)
                self.req("Req_Match", Ref(result), Ref(subject), *(Ref(value) for value in cases), source=node)
            else:
                raise self.p.fail("translation", node, f"No semantic lowering for statement {kind}")
        for enabled, predicate in ((public, "Req_Public"), (static, "Req_Static"), (constant, "Req_Const")):
            if enabled and not any(name == predicate and values == (Ref(result),) for name, values, _ in self.facts):
                self.req(predicate, Ref(result), source=node)
        return result

    def unit(self, filename: str, role: str, program: Program) -> str:
        self.p, self.filename = program, filename
        unit = self.fresh("unit_" + filename.removesuffix(".nod"), self.program)
        packages = []
        for block in program.top():
            path, *children = program.description(block).children
            package = self.fresh("package_" + program.path(path), unit)
            self.req("Req_IsPackage", Ref(package), program.path(path), source=block)
            self.own(unit, package, block)
            index = 0
            for child in children:
                item = program.description(child)
                if item.kind == "import_decl":
                    self.req("Req_Import", Ref(package), program.path(item.children[0]), source=child)
                else:
                    value = self.statement(child, package)
                    self.req("Req_Item", Ref(package), index, Ref(value), source=child)
                    index += 1
            packages.append(package)
        self.req("Req_Unit", Ref(unit), filename, role, *(Ref(value) for value in packages))
        self.req("Req_InContext", Ref(self.program), Ref(unit))
        return unit

    def grouped(self):
        from .composition import COMPOSITION
        scope_kinds = COMPOSITION.expand("Req_ScopeNode")
        origins = {args[0].name: origin for name, args, origin in self.facts if name in scope_kinds}
        contexts = set(origins)
        children, facts = {}, {}
        for symbol in self.symbols:
            owner = self.containers[symbol]
            if owner is not None and owner not in contexts:
                raise fail(f"Translation assigned {symbol} to non-context {owner}")
            children.setdefault(owner, []).append(symbol)

        def ancestors(scope):
            chain = [scope]
            while scope is not None:
                scope = self.containers[scope]
                chain.append(scope)
            return chain

        for fact in self.facts:
            _, args, _ = fact
            owners = [self.containers[arg.name] for arg in args if isinstance(arg, Ref)]
            scope = max(owners, key=lambda value: len(ancestors(value)))
            if any(owner not in ancestors(scope) for owner in owners):
                raise fail(f"Translation would reach into a private context in {fact[0]}")
            facts.setdefault(scope, []).append(fact)
        lines, rows = [], []

        def emit(scope, depth):
            indent = "    " * depth
            members = children.get(scope, [])
            for symbol in members:
                if symbol not in contexts:
                    lines.append(f"{indent}node {symbol};")
            for symbol in members:
                if symbol in contexts:
                    text = f"context {symbol} {{"
                    lines.append(indent + text)
                    rows.append({"line": len(lines), "symbol": symbol, "predicate": COMPOSITION.context,
                                 "text": text, **origins[symbol]})
                    emit(symbol, depth + 1)
                    lines.append(indent + "}")
            for name, arguments, origin in facts.get(scope, []):
                text = f"{name}(" + ", ".join(
                    arg.name if isinstance(arg, Ref) else json.dumps(arg, ensure_ascii=False)
                    for arg in arguments) + ");"
                lines.append(indent + text)
                rows.append({"line": len(lines), "symbol": arguments[0].name, "predicate": name,
                             "text": text, **origin})

        emit(None, 0)
        return "\n".join(lines) + "\n", sorted(rows, key=lambda row: row["line"])


def translate(source: str, sources: dict[str, str] | None = None) -> dict[str, object]:
    sources = {} if sources is None else sources
    if (not isinstance(sources, dict) or len(sources) > 32 or "main.nod" in sources
            or any(not isinstance(key, str) or not isinstance(value, str) for key, value in sources.items())):
        raise fail("Provide at most 32 filename-keyed additional Nod sources")
    if not isinstance(source, str) or len(source) + sum(map(len, sources.values())) > 128000:
        raise fail("At most 128000 aggregate source characters")
    programs = [(name, "user", parse(text)) for name, text in [("main.nod", source), *sorted(sources.items())]]
    for _, _, program in programs:
        family = next((node for node, info in program.descriptions.items()
                       if info.kind in ("family_schema_marker", "family_cases_marker")), None)
        if family is not None:
            raise program.fail("unsupported", family,
                               "Owned class/instance families run in original Nod; independent Language X family semantics are not yet implemented. No Nod fallback is used.")
    packages = {p.path(p.description(block).children[0]) for _, _, p in programs for block in p.top()}
    for _, _, program in programs:
        for block in program.top():
            for item in program.description(block).children[1:]:
                if program.description(item).kind == "import_decl":
                    package = program.path(program.description(item).children[0])
                    if package not in packages and (text := standard.source(package)) is not None:
                        packages.add(package)
                        programs.append((package + ".nod", "library:" + package, parse(text)))
    lower = Lower()
    units = [lower.unit(name, role, program) for name, role, program in programs]
    lower.req("Req_Program", Ref(lower.program), *(Ref(unit) for unit in units))
    lower.req("Req_CheckProgram", Ref(lower.program))
    lower.item_assertions()
    text, rows = lower.grouped()
    if len(text) > MAX_X:
        raise fail("Semantic X exceeds its transport limit")
    return {"text": text, "rows": rows, "units": len(units),
            "representation": "semantic graph, not grammar serialization",
            "semantics": "Translation only; composition, semantic checking and runtime are independent X programs"}
