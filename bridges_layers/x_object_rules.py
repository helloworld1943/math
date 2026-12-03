"""X-owned record, view, receiver and construction obligations."""

from dataclasses import replace

from .x_engine import Context, rule
from .x_values import Access, Call, View
from .x_type_terms import Universe, Pi, TypeVariable


@rule("Req_TypeTarget", "2 / Types", "Resolve a type name, including aliases in the owning class.")
def type_target(c, spelling, context):
    local = c.require("Req_LocalLookup", spelling, context, True)
    if local is not None:
        return local
    owner = c.require("Req_CurrentClass", context.scope)
    if owner and spelling in c.class_aliases[owner]:
        return c.class_aliases[owner][spelling]
    if owner and any(c.name(field) == spelling for field in c.class_fields[owner]):
        c.unsupported("Dependent record-field type projection is not yet independently implemented")
    if "." in spelling:
        prefix, name = spelling.rsplit(".", 1)
        candidates = c.require("Req_PackageLookup", prefix, context, True)
        if len(candidates) == 1 and c.m.role(candidates[0]) == "class":
            owner = candidates[0]
            c.require("Req_IsClass", owner)
            if name in c.class_aliases[owner]:
                target = c.class_aliases[owner][name]
                c.require("Req_Accessible", target, context)
                return target
    return c.resolve(spelling, context, types=True)


@rule("Req_CurrentClass", "2 / Types", "Find the class supplying field aliases and receiver metadata.",
      "Walk lexical owners; function ownership is established by its own rule.")
def current_class(c, scope):
    while scope in c.m.definitions:
        role = c.m.role(scope)
        if role == "class":
            c.require("Req_IsClass", scope)
            return scope
        if role == "function":
            return c.require("Req_FunctionOwner", scope)
        if scope not in c.m.owners:
            break
        scope = c.m.owners[scope]
    return None


@rule("Req_ClassFields", "3 / Records", "Every ordered stored field and storage-free alias has a formed type.")
def class_fields(c, node):
    c.require("Req_IsClass", node)
    context = Context(node)
    for member in c.class_fields[node]:
        kind = c.require("Req_IsVar", member, context)
        level = c.require("Req_SortOf", node)
        c.ensure(level == 0 or c.require("Req_UniverseOf", kind) <= level,
                 "Field universe exceeds its class universe")
    for alias in c.class_aliases[node].values():
        c.require("Req_TypeAlias", alias, context)
    for member in c.ordered(node):
        if c.m.role(member) == "function":
            c.require("Req_Required", member)
    return c.class_fields[node]


@rule("Req_Abstract", "3 / Structural contracts", "An abstract class contains aliases and required methods, never stored fields.")
def abstract(c, node):
    return True


@rule("Req_Required", "3 / Structural contracts", "A required instance method supplies a signature, not an implementation.")
def required(c, node):
    return c.require("Req_FunctionSignature", node)


@rule("Req_StructuralFits", "4 / Structural contracts", "An object satisfies an abstract view through accessible checked instance signatures.")
def structural_fits(c, actual, expected, context):
    c.ensure(isinstance(actual, View) and isinstance(expected, View) and c.has(expected.semantic, "Req_Abstract"),
             "Structural compatibility requires an ordinary object and an abstract target")
    c.ensure(c.require("Req_UniverseOf", actual) != 0, "Opaque proof values cannot become structural data objects")
    c.require("Req_ClassFields", expected.semantic)
    for (owner, selector), contract in c.required_index.items():
        if owner != expected.semantic:
            continue
        method = (c.required_index if c.has(actual.semantic, "Req_Abstract") else c.method_index).get((actual.semantic, selector))
        c.ensure(method is not None and not c.has(method, "Req_Static"), f"Missing instance method {selector}")
        c.require("Req_Accessible", method, context)
        c.ensure(not c.has(contract, "Req_Public") or c.has(method, "Req_Public"), f"Missing public method {selector}")
        inputs, result = c.require("Req_FunctionSignature", method)
        expected_inputs, expected_result = c.require("Req_FunctionSignature", contract)
        c.require("Req_SameArity", len(inputs), len(expected_inputs))
        for (_, supplied), (_, required_type) in zip(inputs, expected_inputs):
            c.require("Req_StructuralSignatureType", required_type, supplied, context)
        c.require("Req_StructuralSignatureType", result, expected_result, context)
    return True


@rule("Req_StructuralSignatureType", "3 / Structural contracts", "Check ordinary method variance without inventing recursive structural proofs.")
def structural_signature_type(c, actual, expected, context):
    if isinstance(expected, View) and c.has(expected.semantic, "Req_Abstract") and actual != expected:
        c.unsupported("Recursive/variant structural method signatures are not yet independently implemented")
    return c.require("Req_TypeCompatible", actual, expected, context)


@rule("Req_Anonymous", "3 / Function contracts", "Bind an unnamed ordinary input or infer a same-layout constructor field input.")
def anonymous(c, node, context):
    owner = c.owner(node)
    if c.m.role(owner) != "function":
        c.unsupported("Anonymous field/schema declarations are not yet implemented")
    parameters = c.ordered(owner, "Req_Parameter")
    index = parameters.index(node)
    declared = c.one(node, "Req_DeclaredType")[0].name
    type_node = c.args(declared)[0].name if c.m.role(declared) == "erased" else declared
    spelling = c.args(type_node)[1] if c.m.role(type_node) == "reference" else ""
    field = None
    if c.has(owner, "Req_Constructor"):
        layout = c.require("Req_FunctionOwner", owner)
        field = next((field for field in c.class_fields[layout] if c.name(field) == spelling), None)
    c.parameter_names[node] = spelling if field else f"$arg{index}"
    if field:
        kind = c.types[field]
        c.inferred_types[node] = View(kind.semantic, None) if c.m.role(declared) == "erased" and isinstance(kind, View) else kind
    return c.parameter_names[node]


@rule("Req_TypeOnly", "2 / Types", "Erase layout knowledge without changing semantic type.")
def type_only(c, node, context):
    kind = c.require("Req_TypeFormed", c.args(node)[0].name, context)
    return View(kind.semantic, None) if isinstance(kind, View) else kind


@rule("Req_LayoutType", "2 / Types", "Compose an ordinary nominal layout with the same nominal semantic type.")
def layout_type(c, node, context):
    layout, semantic = (c.require("Req_TypeFormed", arg.name, context) for arg in c.args(node))
    if not isinstance(layout, View) or not isinstance(semantic, View):
        c.unsupported("Nontrivial semantic refinements and generated layout contracts are not yet ported")
    c.ensure(layout.layout == layout.semantic, "The selected layout is not known")
    c.ensure(layout.semantic == semantic.semantic or c.m.role(semantic.semantic) == "define",
             "A refined layout needs an explicit nominal semantic type")
    return View(semantic.semantic, layout.semantic)


@rule("Req_TypeComparable", "2 / Types", "Equality may compare two views of the same semantic class.")
def type_comparable(c, left, right, operator, context):
    if operator in ("==", "!=") and isinstance(left, View) and isinstance(right, View):
        if left.semantic != right.semantic:
            if c.has(left.semantic, "Req_Abstract"):
                c.require("Req_StructuralFits", right, left, context)
            else:
                c.require("Req_StructuralFits", left, right, context)
        return True
    return c.require("Req_TypeCompatible", right, left)


@rule("Req_Receiver", "3 / Function contracts", "Bind this only for an instance method or constructor.")
def receiver(c, node):
    owner = c.require("Req_FunctionOwner", node)
    return None if c.has(node, "Req_Static") else View(owner, owner)


@rule("Req_ExportPolicy", "2 / Visibility", "Determine whether a declaration's contract is externally exposed.")
def export_policy(c, declaration):
    owner = c.m.owners.get(declaration)
    exposed = c.has(declaration, "Req_Public")
    if owner and c.m.role(owner) == "class":
        exposed = exposed and c.has(owner, "Req_Public")
    if c.m.role(declaration) == "function" and declaration in c.function_owners:
        exposed = exposed and c.has(c.function_owners[declaration], "Req_Public")
    return exposed


@rule("Req_TypeExportable", "2 / Visibility", "Exported contracts must not expose a private nominal type.")
def type_exportable(c, kind, declaration):
    if isinstance(kind, Pi):
        c.require("Req_TypeExportable", kind.domain, declaration)
        c.require("Req_TypeExportable", kind.codomain, declaration)
    if c.require("Req_ExportPolicy", declaration) and isinstance(kind, View):
        c.ensure(c.has(kind.semantic, "Req_Public"), "An exported contract exposes a private nominal type")
        if kind.layout is not None:
            c.ensure(c.has(kind.layout, "Req_Public"), "An exported contract exposes a private construction layout")
    return True


@rule("Req_TypeSyntaxExportable", "2 / Visibility", "Transparent alias conversion must not erase a private signature dependency.")
def type_syntax_exportable(c, node, declaration):
    if not c.require("Req_ExportPolicy", declaration):
        return True
    seen, pending = set(), [node]
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        if c.m.role(current) == "reference":
            for target in c.type_targets.get(current, ()):
                if c.m.role(target) == "alias":
                    c.ensure(c.has(target, "Req_Public"), "Exported signature exposes a private type alias")
        elif c.m.role(current) == "var":
            declared = c.one(current, "Req_DeclaredType")
            if declared:
                pending.append(declared[0].name)
        else:
            pending.extend(arg.name for arg in c.args(current) if hasattr(arg, "name"))
    return True


@rule("Req_FieldInView", "3 / Records", "Field access requires a known layout, correct name and visibility.")
def field_in_view(c, kind, name, context):
    if not isinstance(kind, View):
        c.unsupported("Scalar member lookup is invalid and cannot bypass lexical shadowing")
    c.ensure(kind.layout is not None, "A type-only view does not expose stored fields")
    fields = c.require("Req_ClassFields", kind.layout)
    target = next((field for field in fields if c.name(field) == name), None)
    c.ensure(target is not None, f"Unknown field {name}")
    c.require("Req_Accessible", target, context)
    return (target, c.types[target])


@rule("Req_RecordAccess", "2 / Bindings", "One access description keeps a stable resolved identity.",
      "Equality of immutable access plans; no silent change of binding across uses.")
def record_access(c, node, access):
    c.ensure(node not in c.accesses or c.accesses[node] == access,
             "A shared access node changes binding across contexts; use separate reference nodes")
    c.accesses[node] = access
    if access.kind == "variable":
        c.ref_targets.setdefault(node, set()).add(access.base)
    return True


@rule("Req_PathRoot", "2 / Names and imports", "Resolve the root binding of an explicit field path.")
def path_root(c, spelling, context):
    parts = spelling.split(".")
    if parts[0] == "this":
        c.ensure(isinstance(context.receiver, View), "this is unavailable outside an instance body")
        return (Access("", "this", (), context.receiver), tuple(parts[1:]))
    local = c.require("Req_LocalLookup", parts[0], context, False)
    if local is not None:
        kind = next(slot[3] for slot in reversed(context.bindings) if slot[1] == local)
        return (Access(local, "variable", (), kind), tuple(parts[1:]))
    for length in range(len(parts), 0, -1):
        candidates = c.require("Req_PackageLookup", ".".join(parts[:length]), context, False)
        if len(candidates) == 1 and c.m.role(candidates[0]) == "var":
            root = candidates[0]
            kind = c.require("Req_IsVar", root, Context(c.owner(root)))
            return (Access(root, "variable", (), kind), tuple(parts[length:]))
    return None


@rule("Req_FollowFields", "3 / Records", "Follow a field path, retaining its checked field identities.")
def follow_fields(c, access, names, context, write=False):
    fields, kind = list(access.fields), access.type
    for index, name in enumerate(names):
        if isinstance(kind, View) and c.require("Req_UniverseOf", kind) == 0:
            c.ensure(access.kind == "this" and not fields and context.constructor
                     and c.function_owners[context.constructor] == kind.layout,
                     "Proof fields are opaque outside their construction")
        target, kind = c.require("Req_FieldInView", kind, name, context)
        if access.kind == "this" and not fields and context.constructor and not (write and index == len(names) - 1):
            c.ensure(target in context.initialized, "Constructor reads an uninitialized field")
        fields.append(target)
    return Access(access.base, access.kind, tuple(fields), kind)


@rule("Req_ValuePath", "3 / Records", "Resolve a variable/receiver path and check every field step.")
def value_path(c, spelling, context, write=False):
    resolved = c.require("Req_PathRoot", spelling, context)
    c.ensure(resolved is not None, f"Unresolved value path {spelling}")
    access, suffix = resolved
    result = c.require("Req_FollowFields", access, suffix, context, write)
    if access.kind == "variable":
        c.require("Req_Accessible", access.base, context)
    if result.kind == "this" and not result.fields:
        c.require("Req_CompleteReceiver", context)
    return result


@rule("Req_CompleteReceiver", "3 / Construction", "A partially initialized receiver cannot escape.")
def complete_receiver(c, context):
    if context.constructor:
        owner = c.function_owners[context.constructor]
        c.ensure(tuple(context.initialized) == c.class_fields[owner], "Partially initialized this cannot escape")
    return True


@rule("Req_MemberAccess", "3 / Records", "Resolve a member expression without losing receiver identity.")
def member_access(c, node, context, write=False):
    base, name = c.args(node)
    if c.m.role(base.name) == "reference" and c.args(base.name)[1] == "this":
        c.ensure(context.receiver is not None, "Missing instance receiver")
        root = Access("", "this", (), context.receiver)
    else:
        kind = c.require("Req_TypeOf", base.name, context)
        root = Access(base.name, "expression", (), kind)
    access = c.require("Req_FollowFields", root, (name,), context, write)
    c.require("Req_RecordAccess", node, access)
    return access


@rule("Req_Member", "3 / Records", "Read a checked stored field through its explicit receiver.")
def member(c, node, context, expected=""):
    return c.require("Req_MemberAccess", node, context, False).type


@rule("Req_WritableAccess", "3 / Bindings", "Only the final storage location's const policy controls field assignment.")
def writable_access(c, node, context):
    if c.m.role(node) == "reference":
        scope, spelling = c.args(node)
        c.ensure(scope.name == context.scope, "Assignment target moved outside its context")
        access = c.require("Req_ValuePath", spelling, context, True)
        c.require("Req_RecordAccess", node, access)
    else:
        access = c.require("Req_MemberAccess", node, context, True)
    if access.fields:
        field = access.fields[-1]
        introducing = (context.constructor and access.kind == "this" and len(access.fields) == 1
                       and field not in context.initialized)
        c.ensure(introducing or not c.has(field, "Req_Const"), "Cannot reassign a const field")
    else:
        c.ensure(access.kind == "variable" and not c.has(access.base, "Req_Const"),
                 "Cannot reassign this or a const binding")
        if isinstance(access.type, Universe):
            c.unsupported("Mutable type-valued bindings require dependency invalidation not yet implemented; use const")
    return access.type


@rule("Req_ConstructionAllowed", "3 / Construction", "Direct records/defaults/nil require an ordinary accessible data class.")
def construction_allowed(c, kind, context, mode):
    c.ensure(isinstance(kind, View), "Object construction needs a nominal type")
    c.ensure(c.m.role(kind.semantic) == "class", f"{mode} needs an explicit constructor for a defined semantic type")
    c.ensure(c.require("Req_UniverseOf", kind) != 0, "Propositions require explicit evidence constructors")
    c.require("Req_IsClass", kind.semantic)
    c.ensure(not c.has(kind.semantic, "Req_Abstract"), "Abstract contracts cannot be constructed, defaulted or nil-initialized")
    c.require("Req_Accessible", kind.semantic, context)
    c.ensure(not any(owner == kind.semantic for owner, _ in c.constructor_index),
             f"{mode} cannot bypass declared constructors")
    return True


@rule("Req_Defaultable", "3 / Construction", "Defaults are checked recursively, including nested constructor authority.")
def defaultable(c, kind, context, seen):
    if not isinstance(kind, View):
        c.ensure(kind in ("Int", "Bool", "Float", "String"), "No default exists for this type")
        return True
    if kind.semantic in seen:
        return True
    c.require("Req_ConstructionAllowed", kind, context, "Default/nil construction")
    for field in c.require("Req_ClassFields", kind.semantic):
        c.require("Req_Defaultable", c.types[field], context, (*seen, kind.semantic))
    return True


@rule("Req_Nil", "3 / Construction", "Nil is a contextual, mutable nominal object, never an untyped universal value.")
def nil(c, node, context, expected=""):
    c.ensure(isinstance(expected, View), "Nil needs an expected nominal type")
    c.require("Req_Defaultable", expected, context, ())
    return View(expected.semantic, expected.semantic)


@rule("Req_InitializerField", "3 / Construction", "Check one explicit named field initializer.")
def initializer_field(c, node, index, context):
    rows = c.m.ordered_records.get((node, "Req_InitializerField"), ())
    _, _, name, value = rows[index].arguments
    owner = c.record_classes[node]
    field, kind = c.require("Req_FieldInView", View(owner, owner), name, context)
    c.require("Req_ExpressionFits", value.name, kind, context)
    return field


@rule("Req_ClassValue", "4 / Construction", "A record literal checks named fields and defaults without bypassing constructors.")
def class_value(c, node, context, expected=""):
    owner_type = c.require("Req_TypeFormed", c.args(node)[0].name, context)
    c.ensure(isinstance(owner_type, View), "Record literals need a nominal type")
    c.require("Req_ConstructionAllowed", owner_type, context, "Direct record construction")
    c.ensure(owner_type.layout is not None, "Record literals need a known layout")
    owner = owner_type.semantic
    c.ensure(node not in c.record_classes or c.record_classes[node] == owner,
             "A shared record literal changes layout across contexts; use separate record nodes")
    c.record_classes[node] = owner
    rows = c.m.properties.get((node, "Req_InitializerField"), ())
    supplied = [c.require("Req_InitializerField", node, index, context) for index in range(len(rows))]
    c.ensure(len(supplied) == len(set(supplied)), "Duplicate field initializer")
    for field in c.require("Req_ClassFields", owner):
        if field not in supplied:
            c.require("Req_Defaultable", c.types[field], context, ())
    return View(owner, owner)


@rule("Req_MethodTarget", "3 / Function contracts", "Select a checked instance method or an explicit implicit-Copy policy.")
def method_target(c, access, selector, context):
    kind = access.type
    c.ensure(isinstance(kind, View), "Method selection needs an instance type")
    c.ensure(c.require("Req_UniverseOf", kind) != 0, "Proof values cannot expose instance eliminators")
    if kind.layout is not None and kind.layout != kind.semantic:
        c.unsupported("Methods on refined semantic/layout pairs need independent semantic receiver contracts")
    if c.has(kind.semantic, "Req_Abstract"):
        function = c.required_index.get((kind.semantic, selector))
        c.ensure(function is not None, "An abstract view exposes only its required methods")
        c.require("Req_Accessible", function, context)
        inputs, output = c.require("Req_FunctionSignature", function)
        return Call("abstract-method", function, inputs, output, access)
    c.ensure(kind.layout is not None, "Method selection needs a known instance layout")
    if access.kind == "this" and not access.fields:
        c.require("Req_CompleteReceiver", context)
    function = c.method_index.get((kind.layout, selector))
    if function:
        c.ensure(not c.has(function, "Req_Static"), "Static methods must be called through their declaration")
        c.require("Req_Accessible", function, context)
        inputs, output = c.require("Req_FunctionSignature", function)
        return Call("method", function, inputs, output, access)
    field = next((field for field in c.class_fields[kind.layout] if c.name(field) == selector), None)
    if field and isinstance(c.types[field], Pi):
        selected = c.require("Req_FollowFields", access, (selector,), context, False)
        return Call("value-call", field, (), selected.type, selected, selected.type)
    c.ensure(selector == "Copy", f"Unknown method {selector}")
    c.require("Req_ConstructionAllowed", kind, context, "Implicit Copy")
    return Call("copy", kind.layout, (), kind, access)


@rule("Req_CallTarget", "3 / Function contracts", "Distinguish functions, methods, constructors, typed nil and native conversions.")
def call_target(c, node, context):
    kind, args = c.m.role(node), c.args(node)
    if kind == "builtin":
        value = c.require("Req_BuiltinType", node)
        c.ensure(value in ("Int", "Float"), "Only numeric native conversions exist")
        return Call("conversion", value, (), value)
    if kind == "member":
        base, selector = args
        if c.m.role(base.name) == "reference" and c.args(base.name)[1] == "this":
            access = Access("", "this", (), context.receiver)
        else:
            access = Access(base.name, "expression", (), c.require("Req_TypeOf", base.name, context))
        return c.require("Req_MethodTarget", access, selector, context)
    if kind == "reference":
        scope, spelling = args
        c.ensure(scope.name == context.scope, "Callee moved outside its context")
        if "." in spelling:
            prefix, selector = spelling.rsplit(".", 1)
            root = c.require("Req_PathRoot", prefix, context)
            if root:
                access = c.require("Req_FollowFields", root[0], root[1], context, False)
                return c.require("Req_MethodTarget", access, selector, context)
        root = c.require("Req_PathRoot", spelling, context)
        if root and not root[1] and isinstance(root[0].type, Pi):
            return Call("value-call", node, (), root[0].type, root[0], root[0].type)
        target = c.resolve(spelling, context)
    elif kind not in ("function",):
        formed = c.require("Req_TypeOf", node, context)
        c.ensure(isinstance(formed, Pi), "Expression does not contain a function")
        access = Access(node, "expression", (), formed)
        return Call("value-call", node, (), formed, access, formed)
    else:
        c.ensure(kind == "function", "Call target is not callable")
        target = node
    if c.m.role(target) == "class":
        c.require("Req_Accessible", target, context)
        constructor = c.constructor_index.get((target, ""))
        if constructor:
            target = constructor
        else:
            kind = View(target, target)
            c.require("Req_ConstructionAllowed", kind, context, "Typed nil")
            return Call("typed-nil", target, (("nil", kind),), kind)
    c.ensure(c.m.role(target) == "function", "Target is not callable")
    c.require("Req_Accessible", target, context)
    inputs, result = c.require("Req_FunctionSignature", target)
    constructor = c.has(target, "Req_Constructor")
    c.ensure(constructor or c.has(target, "Req_Static"), "Instance methods require an explicit receiver")
    return Call("constructor" if constructor else "function", target, inputs, result)


@rule("Req_Constructor", "4 / Construction", "Initialize each direct field exactly once in order before returning this.")
def constructor(c, node):
    parameters, result = c.require("Req_FunctionSignature", node)
    owner = c.function_owners[node]
    c.require("Req_ConstructorResult", node, result)
    context = Context(node, result="Void", receiver=c.require("Req_Receiver", node), constructor=node)
    for parameter, kind in parameters:
        context = context.bind(c.require("Req_Name", parameter), parameter, "var", kind)
    body = c.one(node, "Req_Body")[0].name
    statements = c.ordered(body)
    fields = c.require("Req_ClassFields", owner)
    for index, statement in enumerate(statements):
        if c.m.role(statement) != "assign":
            c.unsupported("General constructor control flow is not yet ported; use straight-line field initialization")
        c.ensure(index < len(fields), "Constructor contains extraneous field assignments")
        target, _ = c.args(statement)
        access = c.require("Req_ConstructorTarget", target.name, context.enter(body))
        c.ensure(access.fields == (fields[index],), "Initialize constructor fields once in declaration order")
        c.require("Req_Assign", statement, context.enter(body))
        context = replace(context, initialized=(*context.initialized, fields[index]))
    c.ensure(len(context.initialized) == len(fields), "Constructor leaves fields uninitialized")
    return True


@rule("Req_ConstructorResult", "3 / Construction", "The owning package authorizes one normalized semantic result per layout.")
def constructor_result(c, node, result):
    owner = c.function_owners[node]
    c.ensure(not c.has(owner, "Req_Abstract"), "Abstract contracts cannot own construction rules")
    c.ensure(isinstance(result, View) and result.layout == owner,
             "A constructor result must retain its exact owning layout")
    c.ensure(c.package(result.semantic) == c.package(owner), "A constructor cannot introduce a foreign semantic type")
    c.ensure(owner not in c.constructor_semantics or c.constructor_semantics[owner] == result.semantic,
             "Constructors of one layout must agree on their semantic result")
    c.constructor_semantics[owner] = result.semantic
    return True


@rule("Req_ConstructorTarget", "3 / Construction", "A constructor introduces only direct this fields.")
def constructor_target(c, node, context):
    if c.m.role(node) == "reference":
        access = c.require("Req_ValuePath", c.args(node)[1], context, True)
        c.require("Req_RecordAccess", node, access)
    else:
        access = c.require("Req_MemberAccess", node, context, True)
    c.ensure(access.kind == "this" and len(access.fields) == 1, "Constructor may initialize only direct this fields")
    return access


@rule("Req_CaseBinderType", "3 / Data matching", "A case binder obtains its checked layout from the match assumption.")
def case_binder_type(c, node, context):
    slot = next((slot for slot in reversed(context.bindings) if slot[1] == node), None)
    c.ensure(slot is not None and node in c.types, "Case type has not been established by a match")
    return slot[3]


@rule("Req_Case", "4 / Data matching", "Check a data-layout case under a refined alias of the subject.")
def case(c, node, subject, context):
    layout, binder, body = c.args(node)
    target = c.require("Req_TypeFormed", layout.name, context)
    c.ensure(isinstance(target, View) and target.layout is not None, "A case requires a nominal layout")
    semantic = c.constructor_semantics.get(target.layout, target.semantic)
    c.ensure(semantic == subject.semantic, "Case layout does not belong to the subject type")
    target = View(subject.semantic, target.layout)
    c.require("Req_Name", binder.name)
    c.types[binder.name] = target
    c.case_layouts[node] = target.layout
    refined = context.enter(node).bind(c.name(binder.name), binder.name, "var", target)
    c.require("Req_IsVar", binder.name, refined)
    return (target.layout, c.require("Req_BlockValid", body.name, refined))


@rule("Req_Match", "4 / Data matching", "Check exhaustive nominal data matching; proof and semantic-family matching remain unsupported.")
def match(c, node, context):
    subject, *cases = c.args(node)
    kind = c.require("Req_TypeOf", subject.name, context)
    c.ensure(isinstance(kind, View), "Match requires a nominal data value")
    c.ensure(c.require("Req_UniverseOf", kind) != 0, "Proof matching cannot expose construction fields")
    if c.has(kind.semantic, "Req_Abstract"):
        c.unsupported("Abstract interface matching needs closed-layout semantics not yet implemented")
    checked = []
    for case in cases:
        checked.append(c.require("Req_Case", case.name, kind, context))
    layouts = [layout for layout, _ in checked]
    c.ensure(len(layouts) == len(set(layouts)), "Duplicate layout case")
    expected = {layout for layout, semantic in c.constructor_semantics.items() if semantic == kind.semantic}
    c.ensure(set(layouts) == (expected or {kind.semantic}), "Non-exhaustive match")
    return all(returns for _, returns in checked)
