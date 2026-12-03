"""X-owned universes, function formation, dependent binders and formal checks."""

from .x_engine import Context, rule
from .x_type_terms import Universe, TypeVariable, Symbol, TypeValue, Pi, FunctionValue, substitute, alpha_key
from .x_values import View, Call
from dataclasses import replace


@rule("Req_Define", "2 / Type formation", "Introduce a fresh nominal semantic type, not an inhabitant or construction layout.")
def define(c, node):
    c.require("Req_Name", node)
    sort_node = c.args(node)[0].name
    universe = c.require("Req_TypeFormed", sort_node, Context(c.owner(node)))
    c.ensure(isinstance(universe, Universe) and universe.level is not None, "Define requires a concrete Sort level")
    c.definition_levels[node] = universe.level
    return View(node, None)


@rule("Req_UniverseOf", "1 / Universes", "Establish the universe inhabited by a formed type.",
      "Explicit universe successor, nominal sort lookup and checked Pi levels; SortU is not self-typed.")
def universe_of(c, kind):
    if kind in ("Int", "Bool", "Float", "String", "Void"):
        return 1
    if isinstance(kind, Universe):
        c.ensure(kind.level is not None, "SortU is a classifier, not a self-typed universe")
        return kind.level + 1
    if isinstance(kind, View):
        if c.m.role(kind.semantic) == "define":
            c.require("Req_Define", kind.semantic)
            return c.definition_levels[kind.semantic]
        return c.require("Req_SortOf", kind.semantic)
    if isinstance(kind, TypeVariable):
        if kind.level is None:
            c.unsupported("Unknown-universe symbolic type formation is not yet implemented")
        return kind.level
    if isinstance(kind, Pi):
        return kind.level
    c.ensure(False, "Not a formed X type")


@rule("Req_PiLevel", "1 / Universes", "Form the function universe, with Prop-valued codomains impredicative.",
      "Sort maximum for data functions; a proposition-valued Pi remains in Sort(0).")
def pi_level(c, domain, codomain):
    left = c.require("Req_UniverseOf", domain)
    right = c.require("Req_UniverseOf", codomain)
    return 0 if right == 0 else max(left, right)


@rule("Req_PiCompatible", "2 / Function types", "Function inputs are contravariant; results are covariant under aligned binders.")
def pi_compatible(c, actual, expected, context):
    if alpha_key(actual) == alpha_key(expected):
        return True
    c.require("Req_TypeCompatible", expected.domain, actual.domain, context)
    codomain = actual.codomain
    if actual.binder and expected.binder and isinstance(expected.domain, Universe):
        replacement = TypeValue(TypeVariable(expected.binder, expected.domain.level))
        codomain = substitute(codomain, {actual.binder: replacement})
    return c.require("Req_TypeCompatible", codomain, expected.codomain, context)


@rule("Req_FunctionType", "2 / Function types", "Form an ordinary function type from formed domain and codomain.")
def function_type(c, node, context):
    domain, codomain = (c.require("Req_TypeFormed", arg.name, context) for arg in c.args(node))
    return Pi("", domain, codomain, c.require("Req_PiLevel", domain, codomain))


@rule("Req_BinderAssumption", "2 / Dependent types", "Introduce a typed symbolic input, without constructing its value.")
def binder_assumption(c, node, domain):
    return TypeValue(TypeVariable(node, domain.level)) if isinstance(domain, Universe) else Symbol(node, domain)


@rule("Req_DependentFunctionType", "2 / Dependent types", "Check the codomain under one explicit typed binder.")
def dependent_function_type(c, node, context):
    c.ensure(c.owner(node) == context.scope, "Dependent type expression moved outside its lexical context")
    binder, codomain = c.args(node)
    name = c.require("Req_Name", binder.name)
    domain = c.require("Req_DeclaredType", binder.name, context)
    c.types[binder.name] = domain
    inner = context.enter(node).bind(name, binder.name, "var", domain)
    inner = inner.assume(binder.name, c.require("Req_BinderAssumption", binder.name, domain))
    result = c.require("Req_TypeFormed", codomain.name, inner)
    return Pi(binder.name, domain, result, c.require("Req_PiLevel", domain, result))


@rule("Req_TypeReference", "2 / Type formation", "Read a type alias, nominal type or stable type-valued assumption.")
def type_reference(c, node, context):
    scope, spelling = c.args(node)
    c.ensure(scope.name == context.scope, "Type reference moved outside its context")
    target = c.require("Req_TypeTarget", spelling, context)
    c.type_targets.setdefault(node, set()).add(target)
    for _, bound, slot_kind, type_name in reversed(context.bindings):
        if bound == target:
            if slot_kind == "alias":
                return type_name
            c.ensure(isinstance(type_name, Universe), "A value binding is not a type")
            value = c.require("Req_StaticValue", node, context, ())
            c.ensure(isinstance(value, TypeValue), "The symbolic input does not denote a type")
            return value.type
    role = c.m.role(target)
    if role == "alias":
        return c.require("Req_TypeAlias", target, Context(c.owner(target)))
    if role == "define":
        return c.require("Req_Define", target)
    if role == "class":
        c.require("Req_IsClass", target)
        return View(target, None if c.has(target, "Req_Abstract") else target)
    c.ensure(role == "var" and c.has(target, "Req_Const"), "Type formation may not depend on mutable storage")
    value = c.require("Req_StaticValue", node, context, ())
    c.ensure(isinstance(value, TypeValue), "Binding does not contain a type")
    return value.type


@rule("Req_FunctionValueType", "3 / Function values", "Turn a checked ordinary signature into an explicit curried Pi type.")
def function_value_type(c, node):
    parameters, result = c.require("Req_FunctionSignature", node)
    if not parameters:
        c.unsupported("Zero-input function values require a unit-function contract not yet implemented")
    value = result
    for parameter, domain in reversed(parameters):
        value = Pi(parameter, domain, value, c.require("Req_PiLevel", domain, value))
    c.function_types[node] = value
    return value


@rule("Req_TypeValueExpression", "3 / Type values", "Classify a type-valued expression through universe formation.")
def type_value_expression(c, node, context):
    kind = c.require("Req_TypeFormed", node, context)
    c.type_expressions[node] = kind
    return Universe(c.require("Req_UniverseOf", kind))


@rule("Req_ValueReferenceType", "3 / Type values", "Distinguish type/function declarations from stored value paths.")
def value_reference_type(c, node, context):
    scope, spelling = c.args(node)
    c.ensure(scope.name == context.scope, "Value reference moved outside its context")
    root = c.require("Req_PathRoot", spelling, context)
    if root is not None:
        access = c.require("Req_ValuePath", spelling, context, False)
        c.require("Req_RecordAccess", node, access)
        return access.type
    target = c.require("Req_TypeOrValueTarget", node, context)
    if c.m.role(target) == "function":
        c.ensure(c.has(target, "Req_Static"), "Unbound instance methods are not function values")
        c.value_references[node] = target
        return c.require("Req_FunctionValueType", target)
    c.ensure(c.m.role(target) in ("class", "alias", "define"), "Not a value declaration")
    return c.require("Req_TypeValueExpression", node, context)


@rule("Req_ApplyPi", "3 / Function application", "Consume typed actuals and substitute type-valued inputs into dependent results.")
def apply_pi(c, node, signature, values, context, allow_partial=False):
    current, inputs = signature, []
    for index, value in enumerate(values):
        c.ensure(isinstance(current, Pi), "Too many arguments for the function contract")
        expected = current.domain
        c.require("Req_ArgumentFits", value, expected, context)
        actual = c.require("Req_StaticValue", value, context, ()) if isinstance(expected, Universe) else Symbol(
            f"{node}:{index}", expected)
        inputs.append((current.binder or f"{node}:arg{index}", expected))
        current = substitute(current.codomain, {current.binder: actual})
    c.ensure(allow_partial or not isinstance(current, Pi), "Too few arguments for the function contract")
    return (tuple(inputs), current)


@rule("Req_Contract", "3 / Whole-function contracts", "A named complete contract supplies binders, input types and result.")
def contract(c, node):
    type_node = c.one(node, "Req_Contract")[0].name
    kind = c.require("Req_TypeFormed", type_node, Context(node))
    c.ensure(isinstance(kind, Pi), "A whole-function contract must be a function type")
    target = c.require("Req_TypeTarget", c.args(type_node)[1], Context(node))
    c.ensure(c.m.role(target) == "alias" and c.m.role(c.owner(target)) == "class",
             "A whole contract must name a class-owned TypeAlias")
    c.ensure(not c.has(node, "Req_Public") or c.has(target, "Req_Public"),
             "A public whole-contract function cannot expose a private alias")
    c.contracts[node] = kind
    parameters, current, index = [], kind, 0
    context = Context(node)
    while isinstance(current, Pi):
        c.ensure(current.binder, "Whole-function contracts require named binders")
        parameter = current.binder
        c.types[parameter] = current.domain
        parameters.append((parameter, current.domain))
        context = context.bind(c.name(parameter), parameter, "var", current.domain)
        context = context.assume(parameter, c.require("Req_BinderAssumption", parameter, current.domain))
        current, index = current.codomain, index + 1
    c.ensure(len({c.name(parameter) for parameter, _ in parameters}) == len(parameters),
             "Whole-function contract binders must have distinct names")
    c.signature_contexts[node] = context
    return (tuple(parameters), current)


@rule("Req_SignatureContext", "3 / Function contracts", "Earlier typed parameters become explicit symbolic assumptions for later types.")
def signature_context(c, node, count):
    context = Context(node)
    for index, parameter in enumerate(c.ordered(node, "Req_Parameter")[:count]):
        domain = c.require("Req_IsVar", parameter, context)
        context = context.bind(c.require("Req_Name", parameter), parameter, "var", domain)
        context = context.assume(parameter, c.require("Req_BinderAssumption", parameter, domain))
    return context


@rule("Req_StaticValue", "3 / Static computation", "Evaluate a stable type-level term through an explicit, effect-free evaluator.")
def static_value(c, node, context, active):
    return c.require("Req_StaticEvaluate", node, context, active)


@rule("Req_StaticEvaluate", "2 / Static computation", "Reduce type constants, symbolic assumptions and pure static type-producing functions.",
      "Bounded substitution/evaluation. Mutable storage, effects, recursion and unknown symbolic branches reject.")
def static_evaluate(c, node, context, active):
    c.ensure(len(active) < 64, "Static evaluation nesting exceeds 64", stage="limit")
    role, args = c.m.role(node), c.args(node)
    if role in ("builtin", "sort", "arrow", "dependent", "layout", "erased"):
        return TypeValue(c.require("Req_TypeFormed", node, context))
    if role in ("integer", "float", "string", "boolean"):
        c.require("Req_TypeOf", node, context)
        return float(args[0]) if role == "float" else args[0] == "true" if role == "boolean" else args[0]
    if role == "annotation":
        c.require("Req_Annotation", node, context)
        return c.require("Req_StaticValue", args[0].name, context, active)
    if role == "reference":
        target = c.require("Req_TypeOrValueTarget", node, context)
        for binder, value in reversed(context.static):
            if binder == target:
                return value
        target_role = c.m.role(target)
        if target_role in ("class", "alias", "define"):
            return TypeValue(c.require("Req_TypeFormed", node, context))
        if target_role == "function":
            c.ensure(c.has(target, "Req_Static"), "An unbound method is not a static function value")
            return FunctionValue(target)
        c.ensure(target_role == "var" and c.has(target, "Req_Const"), "Static types cannot read mutable storage")
        c.ensure(target not in active, "Cyclic static value")
        initializer = c.one(target, "Req_Initialize", True)[0].name
        return c.require("Req_StaticValue", initializer, Context(c.owner(target)), (*active, target))
    if role == "call":
        target, *values = args
        function = c.require("Req_StaticValue", target.name, context, active)
        c.ensure(isinstance(function, FunctionValue), "A static call requires a named pure function")
        c.ensure(function.target not in active, "Recursive static evaluation is not allowed")
        signature = c.require("Req_FunctionSignature", function.target)
        output = c.require("Req_Apply", node, context)
        c.ensure(isinstance(output, Universe), "Only type-producing static calls are reduced during type formation")
        c.require("Req_FunctionValid", function.target)
        actuals = tuple(c.require("Req_StaticValue", value.name, context, active) for value in values)
        c.ensure(len(actuals) == len(signature[0]), "Static call argument count mismatch")
        inner = c.signature_contexts[function.target]
        for (parameter, _), value in zip(signature[0], actuals):
            inner = inner.assume(parameter, value)
        body = c.one(function.target, "Req_Body")[0].name
        return c.require("Req_StaticBody", body, inner, (*active, function.target))
    c.unsupported("General symbolic term indices and dependent record projections are not yet independently implemented")


@rule("Req_TypeOrValueTarget", "2 / Names and imports", "Resolve a static reference without changing its declared lexical context.")
def type_or_value_target(c, node, context):
    scope, spelling = c.args(node)
    c.ensure(scope.name == context.scope, "Static reference moved outside its context")
    for name, target, _, _ in reversed(context.bindings):
        if name == spelling:
            return target
    candidates = c.require("Req_PackageLookup", spelling, context, False)
    if len(candidates) == 1:
        return candidates[0]
    return c.require("Req_TypeTarget", spelling, context)


@rule("Req_StaticBody", "3 / Static computation", "Reduce a checked return-only type computation.",
      "No runtime execution or effectful statements. More general dependent normalization remains unsupported.")
def static_body(c, node, context, active):
    statements = c.require("Req_IsBlock", node)
    c.ensure(len(statements) == 1 and c.m.role(statements[0]) == "return",
             "Static type computation currently requires a single effect-free return")
    value = c.args(statements[0])[0].name
    return c.require("Req_StaticValue", value, context.enter(node), active)


@rule("Req_Check", "5 / Formal checks", "Establish an expression's type and report its actual judgment without running the program.")
def formal_check(c, node, context):
    expression = c.args(node)[0].name
    target = c.args(expression)[0].name if c.m.role(expression) == "annotation" else expression
    c.ensure(c.m.role(target) in ("reference", "member", "var"), "Formal checks require a named term or alias")
    kind = c.require("Req_TypeOf", expression, context)
    c.formal_reports[node] = {"node": expression, "type": kind}
    return False


@rule("Req_ProofSafe", "4 / Proof obligations", "A proof-producing body must not rely on recursion, loops, mutation or runtime requirements.")
def proof_safe(c, node, active=()):
    c.ensure(node not in active, "Recursive definitions cannot manufacture proof evidence")
    body = c.one(node, "Req_Body")[0].name
    c.require("Req_ProofDependencies", body, (*active, node), c.has(node, "Req_Constructor"))
    return True


@rule("Req_IsProofType", "1 / Universes", "Distinguish a proposition's evidence from a type-valued proposition description.")
def is_proof_type(c, kind):
    return False if isinstance(kind, Universe) else c.require("Req_UniverseOf", kind) == 0


@rule("Req_ProofDependencies", "4 / Proof obligations", "Audit every computation needed to produce evidence, including data arguments.",
      "Conservative totality/effect audit. Partial data computations cannot be smuggled into proof constructors.")
def proof_dependencies(c, body, active, constructing=False):
    seen, pending = set(), [body]
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        role = c.m.role(current)
        if role in ("while", "require", "match"):
            c.ensure(False, "Proof production cannot depend on runtime control or requirements")
        if role == "assign":
            c.ensure(constructing, "Proof functions cannot mutate storage")
        if role == "print":
            c.ensure(False, "Proof production cannot depend on runtime output effects")
        if role == "operation":
            operator, *operands = c.args(current)
            if operator in ("/", "%"):
                divisor = operands[-1].name
                if c.m.role(divisor) not in ("integer", "float"):
                    c.unsupported("Evidence division needs a statically nonzero literal divisor")
                value = c.args(divisor)[0]
                c.ensure((value if type(value) is int else float(value)) != 0,
                         "Evidence cannot depend on division by zero")
            if "Float" in c.operation_types.get(current, ()):
                c.unsupported("Totality of floating-point evidence computations is not yet independently checked")
        if role == "call" and current in c.call_targets:
            call = c.call_targets[current]
            if call.kind in ("function", "constructor"):
                c.require("Req_ProofSafe", call.target, active)
            else:
                c.unsupported("Totality of higher-order/dynamic proof calls is not yet independently implemented")
        if role == "reference":
            for target in c.ref_targets.get(current, ()):
                proof = target in c.types and c.require("Req_IsProofType", c.types[target])
                c.ensure(proof or target not in c.globals.values() or c.has(target, "Req_Const"),
                         "Proof production cannot read mutable global storage")
                initializer = c.one(target, "Req_Initialize")
                if initializer:
                    pending.append(initializer[0].name)
        if role == "block":
            pending.extend(c.ordered(current))
        elif role == "var":
            initializer = c.one(current, "Req_Initialize")
            if initializer:
                pending.append(initializer[0].name)
        elif role == "record":
            pending.extend(row.arguments[3].name for row in
                           c.m.properties.get((current, "Req_InitializerField"), ()))
        elif role != "reference":
            pending.extend(arg.name for arg in c.args(current) if hasattr(arg, "name"))
    return True


@rule("Req_CheckProofs", "5 / Formal checks", "Audit evidence only after every body and initializer has been type-checked.")
def check_proofs(c, node):
    for function in c.functions.values():
        if c.require("Req_IsProofType", c.signatures[function][1]):
            c.require("Req_ProofSafe", function, ())
    for expression, context in sorted(c.proof_expressions, key=lambda value: (value[0], repr(value[1]))):
        c.require("Req_ProofDependencies", expression, (), bool(context.constructor))
    return True


@rule("Req_InstantiateCall", "3 / Dependent application", "Check actuals sequentially and substitute earlier type-valued inputs.")
def instantiate_call(c, node, binding, values, context):
    if binding.kind == "value-call":
        inputs, output = c.require("Req_ApplyPi", node, binding.contract, values, context, True)
        return replace(binding, inputs=inputs, result=output)
    if not any(isinstance(kind, Universe) for _, kind in binding.inputs) and not c.has(binding.target, "Req_Contract"):
        return binding
    allow_partial = c.has(binding.target, "Req_Contract")
    if not allow_partial:
        c.require("Req_SameArity", len(values), len(binding.inputs))
    c.ensure(len(values) <= len(binding.inputs), "Too many arguments for the declared contract")
    replacements, inputs = {}, []
    for value, (parameter, formal) in zip(values, binding.inputs):
        kind = substitute(formal, replacements)
        c.require("Req_ArgumentFits", value, kind, context)
        inputs.append((parameter, kind))
        replacements[parameter] = c.require("Req_StaticValue", value, context, ()) if isinstance(kind, Universe) else Symbol(parameter, kind)
    output = substitute(binding.result, replacements)
    if len(values) < len(binding.inputs):
        for parameter, formal in reversed(binding.inputs[len(values):]):
            domain = substitute(formal, replacements)
            output = Pi(parameter, domain, output, c.require("Req_PiLevel", domain, output))
        return replace(binding, kind="partial", inputs=tuple(inputs), result=output)
    return replace(binding, inputs=tuple(inputs), result=output)
