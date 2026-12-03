"""Language X owns these static semantics. No Nod or backend compiler imports."""

import math
import re
from dataclasses import replace

from .semantic_model import SCHEMAS, identifier
from .x_engine import Context, RULES, rule
from .x_values import View
from .x_type_terms import Universe, TypeVariable, Pi, TypeValue, FunctionValue, alpha_key, substitute, depends_on
from .composition import COMPOSITION
from .composition_constraints import check_constraint, validate_topology, validate_ownership
from .frozen_graph import FrozenGraph, freeze

SCALARS = frozenset(("Int", "Bool", "Float", "String"))
RESERVED = SCALARS | {"Type", "Prop", "SortU", "this", "true", "false", "nil", "class",
                      "func", "return", "print", "if", "else", "while", "package", "import"}


@rule("Req_CheckProgram", "5 / Program", "All X interfaces, bodies and top-level statements must check.")
def check_program(c, node):
    c.require("Req_GraphWellFormed", node)
    c.require("Req_Program", node)
    c.require("Req_PackageSet", node)
    c.require("Req_CheckInterfaces", node)
    c.require("Req_CheckBodies", node)
    c.require("Req_CheckTopLevel", node)
    c.require("Req_CheckProofs", node)
    c.require("Req_InitializationOrder", node)
    return True


@rule("Req_GraphWellFormed", "1 / Graph", "Every relation has a valid shape, role and placement.")
def graph_well_formed(c, node):
    if c.m.structure_validated:
        if not isinstance(c.m, FrozenGraph):
            c.m = freeze(c.m)
        return c.m.structure_report
    result = COMPOSITION.validate_graph(c.m, c.require)
    c.m = freeze(c.m)
    return result


@rule("Req_RecordShape", "0 / Primitives", "Validate this exact written X relation.",
      "Compatibility entry point; all graph syntax is validated by the unified schema phase.")
def record_shape(c, index):
    return c.require("Req_CompositionTemplate", index)


@rule("Req_CompositionConstraint", "0 / Graph composition", "Apply one declared graph-wide constraint to a selected entity.",
      "Generic interpretation of composition.lark directives; no language-specific semantic branching.")
def composition_constraint(c, index, node):
    return check_constraint(COMPOSITION.constraints[index], node, c.m, COMPOSITION)


@rule("Req_CompositionTopology", "0 / Graph composition", "Validate graph ownership, ordering, placement and reachability once.",
      "Generic graph traversal and declared ordered/owned/placed constraints.")
def composition_topology(c, node):
    return validate_topology(c.m, COMPOSITION)


@rule("Req_CompositionOwnership", "0 / Graph composition", "Reject cyclic or excessively deep ownership before interpreting constraints.",
      "One bounded walk of the explicit lexical ownership graph; semantic rules reuse the result.")
def composition_ownership(c, node):
    return validate_ownership(c.m)


@rule("Req_CompositionTemplate", "0 / Graph composition", "Match one whole relation template from composition.lark.",
      "Generic declared-alternative matching; no type compatibility or runtime computation.")
def composition_template(c, index):
    row = c.m.records[index]
    if row.name in COMPOSITION.groups:
        return c.require(row.name, row.arguments[0].name)
    return COMPOSITION.validate(row, c.m)


@rule(" ".join(COMPOSITION.groups), "1 / Explicit composition assertions",
      "The same entity must already have a fact matching a declared alternative.",
      "Match explicit earlier facts using the alternatives in composition.lark; does not construct an entity.")
def composition_assertion(c, node):
    name = c.stack[-1]["rule"]
    row = next(row for row in c.m.by_subject[node] if row.name == name)
    result = COMPOSITION.validate(row, c.m)
    c.require("Req_CompositionSupport", result["support"])
    return result


@rule("Req_CompositionSupport", "0 / Graph composition", "Identify the actual prior fact supporting a composition assertion.",
      "Returns a validated fact's identity, not a proof of semantic correctness.")
def composition_support(c, index):
    row = c.m.records[index]
    return {"record": index, "predicate": row.name, "entity": row.arguments[0].name, "line": row.line}


@rule("Req_InContext", "1 / Graph", "Read the owner established by the grammar phase.",
      "Indexed fact lookup; ownership validity is not rechecked here.")
def in_context(c, child):
    return c.owner(child)


@rule("Req_Context", "1 / Graph", "An opaque lexical graph container declared during grammar/build.",
      "Container identity and physical membership are frozen; this does not create a runtime frame.")
def graph_context(c, node):
    return {"context": node, "parent": c.m.containers[node]}


@rule("Req_Program", "1 / Graph", "A program groups explicit compilation units.")
def program(c, node):
    units = tuple(arg.name for arg in c.args(node))
    c.ensure(len(units) <= 33, "Compilation unit limit exceeded")
    filenames = [c.require("Req_Unit", unit, node) for unit in units]
    c.ensure(len(filenames) == len(set(filenames)) and "main.nod" in filenames,
             "Exactly one explicit main.nod user unit is required")
    return units


@rule("Req_Unit", "1 / Graph", "A unit owns package fragments; it cannot grant hidden library authority.",
      "Safe filename validation. Library units explicitly reject until independently ported.")
def unit(c, node, owner):
    filename, authority, *packages = c.args(node)
    c.ensure(filename and len(filename) <= 255 and "\\" not in filename and ":" not in filename
             and all(part not in ("", ".", "..") for part in filename.split("/"))
             and all(ord(ch) >= 32 for ch in filename), "Unsafe unit filename")
    if authority != "user":
        c.unsupported("Standard/library units are not yet independently implemented; no Nod fallback")
    for fragment in packages:
        c.require("Req_IsPackage", fragment.name)
    return filename


@rule("Req_IsPackage", "1 / Graph", "Classify a package fragment with a valid semantic path.",
      "Classification and identifier-path validation.")
def is_package(c, node):
    return identifier(c.args(node)[0], path=True)


@rule("Req_Item", "1 / Graph", "Items are ordered uniquely and belong to their container.")
def items(c, node):
    return c.ordered(node)


@rule("Req_IsBlock", "1 / Graph", "A block is an explicit ordered lexical scope.")
def is_block(c, node):
    return c.ordered(node)


@rule("Req_Name", "0 / Primitives", "A binding name is an identifier, not source code.",
      "Identifier syntax and reserved-name rejection.")
def name(c, node):
    if node in c.parameter_names:
        return c.parameter_names[node]
    spelling = identifier(c.name(node))
    c.ensure(spelling not in RESERVED, f"Reserved binding name {spelling}")
    return spelling


@rule("Req_Const Req_Public Req_Static", "1 / Policies", "Read an explicit fixed-binding, export or static policy.",
      "Boolean fact lookup; consuming a flag does not by itself establish program validity.")
def policy(c, node, predicate):
    return c.has(node, predicate)


@rule("Req_PackageSet", "2 / Names and imports", "Index declarations and validate exact package dependencies.",
      "Finite declaration indexing and topological sorting; no expression or type checking is hidden here.")
def package_set(c, node):
    for fragment in c.m.definitions:
        if c.m.role(fragment) == "package":
            path = c.require("Req_IsPackage", fragment)
            c.packages.setdefault(path, []).append(fragment)
    c.ensure("main" in c.packages and len(c.packages["main"]) == 1, "Exactly one main package block is required")
    main_unit = c.owner(c.packages["main"][0])
    c.ensure(c.args(main_unit)[0] == "main.nod", "The main block must belong to main.nod")
    for package, fragments in c.packages.items():
        for fragment in fragments:
            for child in c.require("Req_Item", fragment):
                kind = c.m.role(child)
                if kind in ("var", "class", "alias", "define"):
                    key = (package, c.require("Req_Name", child))
                    c.ensure(key not in c.globals, f"Duplicate declaration {key[1]}")
                    c.globals[key] = child
                elif kind == "function":
                    path = c.require("Req_FunctionPath", child)
                    if path.startswith(package + "."):
                        path = path[len(package) + 1:]
                    c.ensure((package, path) not in c.functions, f"Duplicate function {path}")
                    c.functions[package, path] = child
    visiting, done = set(), set()
    def visit(package):
        c.ensure(package not in visiting, "Cyclic package imports")
        if package in done:
            return
        visiting.add(package)
        for imported in sorted(c.require("Req_Import", package)):
            visit(imported)
        visiting.remove(package)
        done.add(package)
        c.package_order.append(package)
    for package in sorted(c.packages):
        visit(package)
    def reach(package):
        if package not in c.reachable:
            c.reachable.add(package)
            for imported in c.imports(package):
                reach(imported)
    reach("main")
    return tuple(c.package_order)


@rule("Req_Import", "2 / Names and imports", "Every exact import exists and is not duplicated or self-imported.",
      "Set membership and duplicate detection.")
def imports(c, package):
    values = []
    for fragment in c.packages[package]:
        current = [row.arguments[1] for row in c.m.properties.get((fragment, "Req_Import"), ())]
        c.ensure(len(current) == len(set(current)), "Duplicate import in a package fragment")
        values.extend(current)
    c.ensure(all(value in c.packages and value != package for value in values), "Missing or self package import")
    return tuple(sorted(set(values)))


@rule("Req_Resolve", "2 / Names and imports", "Resolve exactly one local or package declaration.")
def resolve(c, spelling, context, types=False):
    identifier(spelling, path=True)
    local = c.require("Req_LocalLookup", spelling, context, types)
    if local is not None:
        return local
    candidates = c.require("Req_PackageLookup", spelling, context, types)
    c.ensure(len(set(candidates)) == 1,
             f"Unresolved or ambiguous {'type' if types else 'value'} {spelling}")
    return candidates[0]


@rule("Req_LocalLookup", "2 / Names and imports", "Search explicit lexical assumptions from innermost to outermost.",
      "Reverse ordered binding lookup; local declarations shadow package declarations.")
def local_lookup(c, spelling, context, types):
    head = spelling.split(".", 1)[0]
    for name, node, kind, type_name in reversed(context.bindings):
        if name == head:
            if "." in spelling:
                c.unsupported("Member lookup through a local binding is not ported; it cannot bypass lexical shadowing")
            c.ensure(kind == ("alias" if types else "var") or types and kind == "var" and isinstance(type_name, Universe),
                     f"{spelling} is not the expected binding kind")
            return node
    return None


@rule("Req_PackageLookup", "2 / Names and imports", "Find local-package or explicitly qualified imported candidates.",
      "Exact package/name dictionary lookup, followed by the shared accessibility judgment.")
def package_lookup(c, spelling, context, types):
    package = c.package(context.scope)
    direct = c.globals.get((package, spelling)) or (None if types else c.functions.get((package, spelling)))
    if direct:
        return (direct,)
    candidates = []
    for owner in sorted({package, *c.imports(package)}):
        prefix = owner + "."
        if spelling.startswith(prefix):
            name = spelling[len(prefix):]
            target = c.globals.get((owner, name)) or (None if types else c.functions.get((owner, name)))
            if target:
                c.require("Req_Accessible", target, context)
                candidates.append(target)
    return tuple(candidates)


@rule("Req_IsVar", "2 / Bindings", "Classify a binding and establish its declared storage type.")
def is_var(c, node, context):
    if c.m.role(c.owner(node)) == "case":
        return c.require("Req_CaseBinderType", node, context)
    if c.has(node, "Req_Anonymous"):
        c.require("Req_Anonymous", node, context)
    c.require("Req_Name", node)
    return c.require("Req_DeclaredType", node, context)


@rule("Req_DeclaredType", "2 / Types", "A declared type must be formed; it is not proof about an initializer.")
def declared_type(c, node, context):
    value = c.one(node, "Req_DeclaredType")[0].name
    kind = c.inferred_types[node] if node in c.inferred_types else c.require("Req_TypeFormed", value, context)
    c.types[node] = kind
    c.require("Req_TypeExportable", kind, node)
    c.require("Req_TypeSyntaxExportable", value, node)
    return kind


@rule("Req_TypeFormed", "2 / Types", "Form scalar and nominal types, transparent aliases and checked views.")
def type_formed(c, node, context):
    kind, args = c.m.role(node), c.args(node)
    if kind == "builtin":
        return c.require("Req_BuiltinType", node)
    if kind == "reference":
        return c.require("Req_TypeReference", node, context)
    if kind in ("layout", "erased", "arrow", "dependent"):
        return c.require(c.m.definitions[node].name, node, context)
    if kind == "sort":
        return Universe(c.require("Req_Sort", node))
    if kind == "call":
        value = c.require("Req_StaticValue", node, context, ())
        c.ensure(isinstance(value, TypeValue), "Type formation requires a type-valued computation")
        return value.type
    c.unsupported(f"Independent type formation does not yet support {kind}")


@rule("Req_BuiltinType", "0 / Primitives", "Recognize the four native scalar types.",
      "Membership in the explicit scalar type vocabulary.")
def builtin_type(c, node):
    value = c.args(node)[0]
    c.ensure(value in SCALARS or value == "SortU", "Unknown builtin type")
    return Universe(None) if value == "SortU" else value


@rule("Req_TypeAlias", "2 / Types", "A transparent alias delegates to the common type-formation and export checks.")
def type_alias(c, node, context):
    value = c.require("Req_TypeFormed", c.args(node)[0].name, context)
    c.aliases[node] = value
    c.require("Req_TypeExportable", value, node)
    c.require("Req_TypeSyntaxExportable", c.args(node)[0].name, node)
    return value


@rule("Req_TypeCompatible", "1 / Shared relationships", "Check scalar equality, safe layout erasure or explicit structural compatibility.",
      "Exact scalar/nominal identity and layout comparison; structural contracts expand into their own judgments.")
def compatible(c, actual, expected, context=None):
    if isinstance(expected, Universe):
        c.ensure(isinstance(actual, Universe) and (expected.level is None or actual.level == expected.level),
                 f"Universe mismatch: expected {expected}, got {actual}")
        return True
    if isinstance(actual, Pi) or isinstance(expected, Pi):
        c.ensure(isinstance(actual, Pi) and isinstance(expected, Pi), "Function contract mismatch")
        return c.require("Req_PiCompatible", actual, expected, context)
    if isinstance(expected, View) and c.has(expected.semantic, "Req_Abstract") and actual != expected:
        c.ensure(context is not None, "Structural compatibility requires an explicit access context")
        return c.require("Req_StructuralFits", actual, expected, context)
    agrees = actual == expected or (
        isinstance(actual, View) and isinstance(expected, View) and actual.semantic == expected.semantic
        and (expected.layout is None or actual.layout == expected.layout))
    c.ensure(agrees, f"Type mismatch: expected {expected}, got {actual}")
    return True


@rule("Req_ExpressionFits", "3 / Expressions", "Synthesize an expression in context, then check the common compatibility rule.")
def expression_fits(c, node, expected, context):
    actual = c.require("Req_TypeOf", node, context, expected)
    if isinstance(expected, Pi) or isinstance(expected, View) and c.has(expected.semantic, "Req_Abstract"):
        c.require("Req_TypeCompatible", actual, expected, context)
    else:
        c.require("Req_TypeCompatible", actual, expected)
    if c.require("Req_IsProofType", expected):
        c.proof_expressions.add((node, context))
    return True


@rule("Req_TypeOf", "3 / Expressions", "Dispatch expression checking to its actual written X relation.")
def type_of(c, node, context, expected=""):
    kind = c.m.role(node)
    if kind in ("builtin", "sort", "arrow", "dependent", "layout", "erased"):
        return c.require("Req_TypeValueExpression", node, context)
    if kind == "var":
        c.ensure(node in {slot[1] for slot in context.bindings}
                 or node in c.globals.values(), "A direct variable identity is not in scope")
        if node in c.globals.values():
            c.require("Req_Accessible", node, context)
            return c.require("Req_IsVar", node, Context(c.owner(node)))
        return next(slot[3] for slot in reversed(context.bindings) if slot[1] == node)
    if kind not in ("integer", "float", "string", "boolean", "reference", "operation", "annotation", "call",
                    "member", "record", "nil"):
        c.unsupported(f"{kind} values have no independently implemented expression semantics")
    return c.require(c.m.definitions[node].name, node, context, expected)


@rule("Req_IntegerLiteral Req_FloatLiteral Req_StringLiteral Req_BooleanLiteral",
      "0 / Primitives", "Classify and validate the literal's semantic value.",
      "Integer/finite-Float/String bounds; exact Boolean representation; contextual integer literals.")
def literal(c, node, context, expected=""):
    kind, value = c.m.role(node), c.args(node)[0]
    if kind == "integer":
        c.ensure(value.bit_length() <= 4096, "Integer exceeds 4096 bits", stage="limit")
        if expected == "Float":
            try:
                finite = math.isfinite(float(value))
            except OverflowError:
                finite = False
            c.ensure(finite, "Contextual Float literal is not finite")
        return "Float" if expected == "Float" else "Int"
    if kind == "float":
        c.ensure(re.fullmatch(r"[0-9]+\.[0-9]+(?:[eE][+-]?[0-9]+)?|[0-9]+[eE][+-]?[0-9]+", value),
                 "Invalid Float constant")
        c.ensure(math.isfinite(float(value)), "Float must be finite")
        return "Float"
    if kind == "string":
        c.ensure(len(value) <= 32000, "String exceeds 32000 characters", stage="limit")
        return "String"
    c.ensure(value in ("true", "false"), "Invalid Boolean constant")
    return "Bool"


@rule("Req_Reference", "2 / Names and imports", "Resolve a value in its explicit lexical context.")
def reference(c, node, context, expected=""):
    return c.require("Req_ValueReferenceType", node, context)


@rule("Req_Operation", "3 / Expressions", "Check operands through shared typing rules and the operator's scalar contract.",
      "Operator signature table; arithmetic, comparison, equality and Boolean families.")
def operation(c, node, context, expected=""):
    operator, *operands = c.args(node)
    if len(operands) == 1:
        actual = c.require("Req_TypeOf", operands[0].name, context, expected if expected in ("Int", "Float") else "")
        c.ensure((operator == "!" and actual == "Bool")
                 or (operator in ("+", "-") and actual in ("Int", "Float")), "Invalid unary operand")
        return actual
    logical = operator in ("&&", "&", "||", "|")
    comparison = operator in ("==", "!=", "<", ">", "<=", ">=")
    hint = "Bool" if logical else expected if not comparison and expected in ("Int", "Float") else ""
    if c.m.role(operands[0].name) == "nil" and c.m.role(operands[1].name) != "nil":
        right = c.require("Req_TypeOf", operands[1].name, context)
        left = c.require("Req_TypeOf", operands[0].name, context, right)
    else:
        left = c.require("Req_TypeOf", operands[0].name, context, hint)
        right = c.require("Req_TypeOf", operands[1].name, context,
                          left if left in ("Int", "Float") or isinstance(left, View) else "")
    c.require("Req_TypeComparable", left, right, operator, context)
    c.operation_types[node] = (left, right)
    if logical:
        c.require("Req_TypeCompatible", left, "Bool")
    elif operator in ("==", "!="):
        c.ensure(left in SCALARS or isinstance(left, View), "Equality requires values")
        if isinstance(left, View):
            c.ensure(c.require("Req_UniverseOf", left) != 0, "Opaque proof values cannot be compared")
    elif operator in ("<", ">", "<=", ">="):
        c.ensure(left in ("Int", "Float"), "Ordering requires numbers")
    else:
        c.ensure(operator in ("+", "-", "*", "/", "%")
                 and (left in ("Int", "Float") or operator == "+" and left == "String"), "Invalid arithmetic operands")
    return "Bool" if logical or comparison else left


@rule("Req_Annotation", "3 / Expressions", "An annotation creates a checking obligation, not an assumed type.")
def annotation(c, node, context, expected=""):
    expression, type_node = c.args(node)
    kind = c.require("Req_TypeFormed", type_node.name, context)
    c.require("Req_ExpressionFits", expression.name, kind, context)
    c.ensure(node not in c.annotation_types or c.annotation_types[node] == kind,
             "A shared annotation changes type across contexts; use separate annotation nodes")
    c.annotation_types[node] = kind
    return kind


@rule("Req_Sort", "0 / Primitives", "Recognize the ordinary class sort only in class metadata.",
      "Exact universe-level check; no universe-valued storage or dependent computation.")
def sort(c, node):
    level = c.args(node)[0]
    return level


@rule("Req_SortOf", "2 / Types", "An ordinary owner class has the independently supported Type sort.")
def sort_of(c, node):
    target = c.one(node, "Req_SortOf")[0].name
    if c.m.role(target) != "sort":
        c.unsupported("Refined or proposition-valued class sorts are not ported")
    level = c.require("Req_Sort", target)
    c.class_levels[node] = level
    return level


@rule("Req_IsClass", "2 / Declarations", "Validate the nominal class header and index its ordered fields and aliases.")
def is_class(c, node):
    c.require("Req_Name", node)
    c.require("Req_SortOf", node)
    fields, aliases, names = [], {}, set()
    for member in c.require("Req_Item", node):
        name = c.require("Req_FunctionPath", member) if c.m.role(member) == "function" else c.require("Req_Name", member)
        c.ensure(name not in names, f"Duplicate class member {name}")
        names.add(name)
        if c.m.role(member) == "var":
            fields.append(member)
        elif c.m.role(member) == "alias":
            aliases[name] = member
    c.class_fields[node], c.class_aliases[node] = tuple(fields), aliases
    if c.has(node, "Req_Abstract"):
        c.require("Req_Abstract", node)
    return True


@rule("Req_FunctionPath", "1 / Graph", "A function selector path is semantic name data, never code.",
      "Identifier-path validation.")
def function_path(c, node):
    return identifier(c.one(node, "Req_FunctionPath")[0], path=True)


@rule("Req_IsFunction", "2 / Declarations", "Classify a function with an explicit lexical owner and callable path.")
def is_function(c, node):
    c.require("Req_FunctionPath", node)
    return True


@rule("Req_FunctionOwner", "2 / Declarations", "A function, constructor or required method belongs to an explicit class.",
      "Lookup the class portion of the explicit function path.")
def function_owner(c, node):
    path = c.require("Req_FunctionPath", node)
    package = c.package(node)
    required = c.has(node, "Req_Required")
    lexical_owner = c.owner(node)
    if required:
        c.ensure("." not in path, "Required methods have a simple selector")
        c.require("Req_IsClass", lexical_owner)
        c.function_owners[node] = lexical_owner
        c.required_index[lexical_owner, path] = node
        return lexical_owner
    if path.startswith(package + "."):
        path = path[len(package) + 1:]
    constructor = c.has(node, "Req_Constructor")
    exact = c.globals.get((package, path)) if constructor else None
    unnamed = exact is not None and c.m.role(exact) == "class"
    c.ensure(unnamed or "." in path, "A function needs a class-qualified path")
    owner = exact if unnamed else c.globals.get((package, path.rsplit(".", 1)[0]))
    c.ensure(owner is not None and c.m.role(owner) == "class", "Unknown function-owning class")
    c.require("Req_IsClass", owner)
    c.function_owners[node] = owner
    selector = "" if unnamed else path.rsplit(".", 1)[1]
    index = c.constructor_index if constructor else c.method_index
    c.ensure((owner, selector) not in index or index[owner, selector] == node, "Duplicate class callable selector")
    index[owner, selector] = node
    return owner


@rule("Req_Parameter", "3 / Function contracts", "Check one explicitly typed, ordered input.")
def parameter(c, node, index):
    inputs = c.ordered(node, "Req_Parameter")
    target = inputs[index]
    context = c.require("Req_SignatureContext", node, index)
    return (target, c.require("Req_IsVar", target, context))


@rule("Req_Result", "3 / Function contracts", "The declared result must be a formed and exportable type.")
def result(c, node):
    context = c.require("Req_SignatureContext", node, len(c.ordered(node, "Req_Parameter")))
    kind = c.require("Req_TypeFormed", c.one(node, "Req_Result")[0].name, context)
    return kind


@rule("Req_NoResult", "3 / Function contracts", "A procedure explicitly has no result.",
      "Presence of the NoResult contract.")
def no_result(c, node):
    return "Void"


@rule("Req_FunctionSignature", "3 / Function contracts", "Establish a callable interface without assuming its body is valid.")
def function_signature(c, node):
    c.require("Req_IsFunction", node)
    c.require("Req_FunctionOwner", node)
    if c.has(node, "Req_Contract"):
        parameters, output = c.require("Req_Contract", node)
    else:
        parameters = tuple(c.require("Req_Parameter", node, index)
                           for index, _ in enumerate(c.ordered(node, "Req_Parameter")))
        output = c.require("Req_Result" if c.has(node, "Req_Result") else "Req_NoResult", node)
        parameter_ids = {parameter for parameter, _ in parameters}
        c.ensure(not any(depends_on(kind, parameter_ids) for _, kind in parameters)
                 and not depends_on(output, parameter_ids),
                 "Dependent interfaces require an explicit whole-function contract")
        c.signature_contexts[node] = c.require("Req_SignatureContext", node, len(parameters))
    names = [c.require("Req_Name", parameter) for parameter, _ in parameters]
    c.ensure(len(names) == len(set(names)), "Duplicate parameter names")
    signature = (parameters, output)
    for kind in (*[kind for _, kind in parameters], signature[1]):
        c.require("Req_TypeExportable", kind, node)
    if c.has(node, "Req_Contract"):
        c.require("Req_TypeSyntaxExportable", c.one(node, "Req_Contract")[0].name, node)
    else:
        for parameter, _ in parameters:
            c.require("Req_TypeSyntaxExportable", c.one(parameter, "Req_DeclaredType")[0].name, node)
    if c.has(node, "Req_Result"):
        c.require("Req_TypeSyntaxExportable", c.one(node, "Req_Result")[0].name, node)
    c.signatures[node] = signature
    if c.has(node, "Req_Constructor"):
        c.require("Req_ConstructorResult", node, signature[1])
    return signature


@rule("Req_Accessible", "2 / Names and imports", "A direct identity must respect the same package visibility as lookup.",
      "Exact imports and explicit public-policy checks.")
def accessible(c, node, context):
    if node in {slot[1] for slot in context.bindings}:
        return True
    owner, caller = c.package(node), c.package(context.scope)
    if owner != caller:
        c.ensure(owner in c.imports(caller) and c.has(node, "Req_Public"), "Private or unimported direct identity")
        if c.m.role(node) == "function":
            class_node = c.require("Req_FunctionOwner", node)
            c.ensure(c.has(class_node, "Req_Public"), "Function-owning class is private")
    return True


@rule("Req_Callable", "3 / Function contracts", "Resolve the callee and use its checked interface.",
      "Body validity is a separate program obligation, allowing ordinary recursion.")
def callable_contract(c, node, context):
    return c.require("Req_CallTarget", node, context)


@rule("Req_SameArity", "0 / Primitives", "Pairing must cover both complete ordered lists.", "Exact count equality.")
def same_arity(c, actual, expected):
    c.ensure(actual == expected, f"Argument count mismatch: expected {expected}, got {actual}")
    return True


@rule("Req_ArgumentFits", "4 / Call obligations", "Check one actual argument against its paired input contract.")
def argument_fits(c, node, expected, context):
    return c.require("Req_ExpressionFits", node, expected, context)


@rule("Req_ArgumentsFit", "4 / Call obligations", "Check arity first, then each paired argument.")
def arguments_fit(c, values, inputs, context):
    c.require("Req_SameArity", len(values), len(inputs))
    for value, (_, kind) in zip(values, inputs):
        c.require("Req_ArgumentFits", value, kind, context)
    return True


@rule("Req_Apply", "4 / Call obligations", "A call uses a checked interface and compatible actual arguments.")
def apply(c, node, context, expected=""):
    target, *values = c.args(node)
    binding = c.require("Req_Callable", target.name, context)
    if binding.kind == "conversion":
        c.require("Req_SameArity", len(values), 1)
        actual = c.require("Req_TypeOf", values[0].name, context)
        c.ensure(actual in ("Int", "Float"), "Native conversions require numeric scalars")
        from .x_values import Call
        binding = Call("conversion", binding.target, (("value", actual),), binding.result)
    if binding.kind == "typed-nil":
        c.ensure(len(values) == 1 and c.m.role(values[0].name) == "nil",
                 "A class without an unnamed constructor accepts only the typed nil form")
    binding = c.require("Req_InstantiateCall", node, binding, tuple(value.name for value in values), context)
    c.require("Req_ArgumentsFit", tuple(value.name for value in values), binding.inputs, context)
    previous = c.call_targets.get(node)
    c.ensure(previous is None or (previous.kind == binding.kind and previous.target == binding.target
                                 and previous.receiver == binding.receiver),
             "A shared call changes target across contexts; use separate call nodes")
    c.call_targets.setdefault(node, binding)
    return binding.result


@rule("Req_Initialize", "4 / Binding obligations", "A binding's initializer must fit its declared type.")
def initialize(c, node, context):
    kind = c.require("Req_IsVar", node, context)
    value = c.one(node, "Req_Initialize")[0].name
    c.require("Req_ExpressionFits", value, kind, context)
    return True


@rule("Req_BindingValid", "4 / Binding obligations", "Validate a declaration, initializer or authorized default.")
def binding_valid(c, node, context):
    kind = c.require("Req_IsVar", node, context)
    if c.has(node, "Req_Initialize"):
        c.require("Req_Initialize", node, context)
    else:
        c.require("Req_Defaultable", kind, context, ())
    return kind


@rule("Req_Body", "4 / Function obligations", "Check a body under explicit parameter assumptions and its result contract.")
def body(c, node):
    parameters, result = c.require("Req_FunctionSignature", node)
    receiver = c.require("Req_Receiver", node)
    context = replace(c.signature_contexts[node], result=result, receiver=receiver)
    target = c.one(node, "Req_Body")[0].name
    returns = c.require("Req_BlockValid", target, context)
    c.ensure(result == "Void" or returns, "A value function must return on every path")
    return True


@rule("Req_FunctionValid", "4 / Function obligations", "A valid function needs both its interface and checked body.")
def function_valid(c, node):
    c.require("Req_FunctionSignature", node)
    c.require("Req_Constructor" if c.has(node, "Req_Constructor") else "Req_Body", node)
    return True


@rule("Req_BlockValid", "4 / Statements", "Check ordered statements in a fresh lexical block.",
      "Sequential context extension and all-path return composition.")
def block_valid(c, node, outer):
    values = c.require("Req_IsBlock", node)
    context, names, returns = outer.enter(node), set(), False
    for statement in values:
        returns = c.require("Req_Statement", statement, context) or returns
        kind = c.m.role(statement)
        if kind in ("var", "alias"):
            name = c.require("Req_Name", statement)
            c.ensure(name not in names, f"Duplicate local binding {name}")
            names.add(name)
            type_name = c.require("Req_DeclaredType", statement, context) if kind == "var" else c.require("Req_TypeAlias", statement, context)
            context = context.bind(name, statement, kind, type_name)
    return returns


@rule("Req_Statement", "4 / Statements", "Dispatch a statement to its actual X relation.")
def statement(c, node, context):
    kind = c.m.role(node)
    if kind == "var":
        c.require("Req_BindingValid", node, context)
    elif kind == "alias":
        c.require("Req_TypeAlias", node, context)
    elif kind == "class":
        c.require("Req_IsClass", node)
    elif kind == "function":
        c.require("Req_FunctionValid", node)
    elif kind == "define":
        c.require("Req_Define", node)
    else:
        return c.require(c.m.definitions[node].name, node, context)
    return False


@rule("Req_Writable", "2 / Bindings", "Assignment needs an accessible writable binding or field location.")
def writable(c, node, context):
    if c.m.role(node) in ("reference", "member"):
        return c.require("Req_WritableAccess", node, context)
    if c.m.role(node) == "reference":
        c.require("Req_Reference", node, context)
        target = c.resolve(c.args(node)[1], context)
    else:
        c.require("Req_TypeOf", node, context)
        target = node
    c.ensure(not c.require("Req_Const", target, "Req_Const"), "Cannot assign to a const binding")
    kind = c.require("Req_TypeOf", node, context)
    if isinstance(kind, Universe):
        c.unsupported("Mutable type-valued bindings require dependency invalidation not yet implemented; use const")
    return kind


@rule("Req_Assign", "4 / Statements", "Check writability and expression compatibility.")
def assign(c, node, context):
    target, value = c.args(node)
    expected = c.require("Req_Writable", target.name, context)
    c.require("Req_ExpressionFits", value.name, expected, context)
    c.assignment_types[node] = expected
    return False


@rule("Req_Print Req_Evaluate", "4 / Statements", "Check the expression without executing it.")
def expression_statement(c, node, context):
    kind = c.require("Req_TypeOf", c.args(node)[0].name, context)
    c.ensure(kind in SCALARS or isinstance(kind, (View, Universe, Pi, TypeVariable))
             or c.m.role(node) == "evaluate" and kind == "Void", "Invalid expression statement")
    return False


@rule("Req_Return", "4 / Statements", "A returned expression must fit the current function result.")
def return_statement(c, node, context):
    c.ensure(context.result not in ("", "Void"), "Return value outside a value function")
    c.require("Req_ExpressionFits", c.args(node)[0].name, context.result, context)
    return True


@rule("Req_Require", "4 / Statements", "A runtime requirement needs a Boolean; it is not proof evidence.")
def require_statement(c, node, context):
    c.require("Req_ExpressionFits", c.args(node)[0].name, "Bool", context)
    return False


@rule("Req_If", "4 / Statements", "Check the Boolean condition and both branches.")
def if_statement(c, node, context):
    condition, *branches = c.args(node)
    c.require("Req_ExpressionFits", condition.name, "Bool", context)
    returns = []
    for branch in branches:
        returns.append(c.require("Req_BlockValid", branch.name, context))
    return len(returns) == 2 and all(returns)


@rule("Req_While", "4 / Statements", "Check a Boolean condition and the repeated body; do not infer termination.")
def while_statement(c, node, context):
    condition, block = c.args(node)
    c.require("Req_ExpressionFits", condition.name, "Bool", context)
    c.require("Req_BlockValid", block.name, context)
    return False


@rule("Req_CheckInterfaces", "5 / Program", "Check every declaration's interface before any body.")
def check_interfaces(c, node):
    for target in c.globals.values():
        if c.m.role(target) == "define":
            c.require("Req_Define", target)
    for target in c.globals.values():
        if c.m.role(target) == "class":
            c.require("Req_IsClass", target)
    for target in c.globals.values():
        if c.m.role(target) == "class":
            c.require("Req_ClassFields", target)
    for (package, _), target in c.globals.items():
        kind = c.m.role(target)
        if kind == "var":
            c.require("Req_IsVar", target, Context(c.owner(target)))
        elif kind == "alias":
            c.require("Req_TypeAlias", target, Context(c.owner(target)))
        elif kind == "class":
            c.require("Req_IsClass", target)
    for function in c.functions.values():
        c.require("Req_FunctionSignature", function)
    return True


@rule("Req_CheckBodies", "5 / Program", "Every declared body must check, including recursive callees.")
def check_bodies(c, node):
    for function in c.functions.values():
        c.require("Req_FunctionValid", function)
    return True


@rule("Req_CheckTopLevel", "5 / Program", "Check all package statements, without runtime effects.")
def check_top_level(c, node):
    for fragments in c.packages.values():
        for fragment in fragments:
            for statement in c.require("Req_Item", fragment):
                c.require("Req_Statement", statement, Context(fragment))
    return True


@rule("Req_InitializationOrder", "5 / Program", "Order global initializers by referenced global bindings, including called bodies.",
      "Dependency graph traversal and cycle rejection. Does not solve or execute expressions.")
def initialization_order(c, node):
    globals_ = {value for value in c.globals.values() if c.m.role(value) == "var"}
    def dependencies(expression, seen):
        if expression in globals_:
            return {expression}
        if expression in seen:
            return set()
        seen.add(expression)
        result = set(c.ref_targets.get(expression, ())) & globals_
        kind, args = c.m.role(expression), c.args(expression)
        children = []
        if kind == "call":
            children = [arg.name for arg in args[1:]]
            binding = c.call_targets[expression]
            if binding.kind in ("function", "method", "constructor", "partial"):
                children.append(c.one(binding.target, "Req_Body")[0].name)
            elif binding.kind in ("abstract-method", "value-call"):
                c.ensure(False, "Abstract dispatch or callback initialization needs a sequential assignment")
            elif binding.kind == "value-call":
                c.ensure(False, "Callback initializer dependencies require a sequential assignment")
            if binding.receiver and binding.receiver.kind in ("variable", "expression"):
                children.append(binding.receiver.base)
        elif kind == "block":
            children = list(c.ordered(expression))
        elif kind == "var":
            initializer = c.one(expression, "Req_Initialize")
            children = [initializer[0].name] if initializer else []
        elif kind == "record":
            children = [row.arguments[3].name for row in
                        c.m.properties.get((expression, "Req_InitializerField"), ())]
        elif kind not in ("reference", "builtin", "sort", "function", "class", "alias"):
            children = [arg.name for arg in args if hasattr(arg, "name")]
        for child in children:
            result.update(dependencies(child, seen))
        return result
    visiting, done = set(), set()
    def visit(variable):
        c.ensure(variable not in visiting, "Cyclic global initialization")
        if variable in done:
            return
        visiting.add(variable)
        initializer = c.one(variable, "Req_Initialize")
        needs = dependencies(initializer[0].name, set()) if initializer else set()
        for dependency in sorted(needs):
            visit(dependency)
        visiting.remove(variable)
        done.add(variable)
        c.initialization_order.append(variable)
    for variable in c.globals.values():
        if variable in globals_:
            visit(variable)
    return tuple(c.initialization_order)


from . import x_object_rules, x_type_rules


if not set(SCHEMAS) <= set(RULES):
    raise RuntimeError(f"Unregistered written X relations: {set(SCHEMAS) - set(RULES)}")
