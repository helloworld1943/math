"""Ordinary signatures, receiver binding, calls, recursion and constructor contracts."""

from . import register
from ..req_services import Type, VOID, SORT1, CallableValue, Frame, Cell, Object, Returned
from .bindings import fits, value_for


def prepare(e):
    for p in ("Req_Method", "Req_StaticFunction", "Req_Constructor", "Req_RequiredMethod"):
        for f in e.db.all(p):
            e.functions[f.args[0]] = f
    for name in e.functions:
        params = e.db.ordered("Req_Parameter", name)
        if e.db.all("Req_SchemaParameter", name) or e.db.all("Req_ContractParameter", name) or e.db.has("Req_Implements", name):
            e.fail(e.functions[name], "Inferred schema and named contract parameters need dependent rules", "unsupported")
        e.parameters[name] = [f.args[1] for f in params]
    for name, f in e.functions.items():
        result, void = e.db.one("Req_Result", name), e.db.one("Req_NoResult", name)
        if (result is None) == (void is None):
            e.fail(f, "A function needs exactly one result contract or NoResult", "validation")
        codomain = e.type_value(result.args[1]) if result else VOID
        domains = tuple(e.type_value(param.args[3]) for param in e.db.ordered("Req_Parameter", name))
        if any(contains_universe(kind) for kind in (*domains, codomain)):
            e.fail(f, "Universe-valued functions need static dependent rules", "unsupported")
        signature = Type("Function", (*domains, codomain))
        e.signatures[name] = signature
        e.types[name] = signature
        for parameter, domain in zip(e.parameters[name], domains):
            e.types[parameter] = domain


def contains_universe(kind):
    return kind.name in ("Sort", "SortU") or any(contains_universe(child) for child in kind.arguments)


@register("Req_Method Req_StaticFunction Req_Constructor", concepts=("ordinary signatures", "recursive calls",
          "constructor contracts", "complete ordered field initialization"),
          depends_on=("Req_Parameter", "Req_Result", "Req_Body", "Req_Receiver", "Req_FunctionName"),
          services=("Frame", "CallableValue", "Returned", "Engine.check_block"))
class Function:
    @staticmethod
    def validate(e, f):
        node, owner = f.args
        if not e.db.has("Req_IsClass", owner):
            e.fail(f, "Function declarations require a class owner")
        if e.package(node) != e.package(owner):
            e.fail(f, "Functions and constructors must be declared in their owner's package")
        receiver = e.db.one("Req_Receiver", node)
        needs_receiver = f.predicate == "Req_Constructor" or f.predicate == "Req_Method" and e.db.has("Req_IsClass", owner)
        if needs_receiver != (receiver is not None):
            e.fail(f, "Missing or extraneous function receiver", "validation")
        body = e.db.one("Req_Body", node, True)
        if not e.db.has("Req_Block", body.args[1]):
            e.fail(f, "Function body must be an explicit block", "validation")
        if e.contexts.get(body.args[1]) != node:
            e.fail(f, "Function body must have the function as its lexical owner", "validation")
        old = e.current_function
        e.current_function = node
        try:
            e.check_block(body.args[1])
        finally:
            e.current_function = old
        if e.signatures[node].arguments[-1] != VOID and not e.block_returns(body.args[1]) and f.predicate != "Req_Constructor":
            e.fail(f, "A value function must return on every path")
        if f.predicate == "Req_Constructor":
            expected = Type(owner)
            if e.signatures[node].arguments[-1] != expected:
                e.fail(f, "Nontrivial semantic constructor results need dependent rules", "unsupported")
            initialized = []
            receiver_node = receiver.args[1]
            for row in e.db.ordered("Req_Statement", body.args[1]):
                stmt = e.definition(row.args[2])
                if stmt.predicate != "Req_Assign":
                    e.fail(stmt, "Constructors currently require a straight-line complete field initialization", "unsupported")
                target = e.definition(stmt.args[1])
                if target.predicate != "Req_Member" or target.args[1] != receiver_node:
                    e.fail(stmt, "Constructors must initialize direct this fields only")
                field = next((field for field in e.fields[owner] if e.names[field] == target.args[2]), None)
                expected_field = e.fields[owner][len(initialized)] if len(initialized) < len(e.fields[owner]) else None
                if field != expected_field:
                    e.fail(stmt, "Constructor fields must be initialized once in declaration order")
                # Reading this (including passing it to a function) before completion
                # is disallowed; initialized field reads are the only exception.
                check_no_escape(e, stmt.args[2], receiver_node, set(initialized), set())
                initialized.append(field)
            if initialized != e.fields[owner]:
                e.fail(f, "Constructor leaves fields uninitialized")

    @staticmethod
    def infer(e, f):
        return e.signatures[f.args[0]]

    @staticmethod
    def evaluate(e, f, frame):
        if e.db.has("Req_Receiver", f.args[0]) and f.predicate != "Req_Constructor":
            e.fail(f, "Instance method requires a receiver")
        return CallableValue(f.args[0])


def check_no_escape(e, node, receiver, initialized, seen):
    if node == receiver:
        e.fail(None, "Partially initialized this cannot escape")
    if node in seen:
        return
    seen.add(node)
    fact = e.definition(node)
    if fact.predicate == "Req_Member" and fact.args[1] == receiver:
        field = next((field for field in initialized if e.names[field] == fact.args[2]), None)
        if field is None:
            e.fail(fact, "Constructor reads an uninitialized field")
        return
    for value in fact.args[1:]:
        if isinstance(value, str) and value in e.definitions:
            check_no_escape(e, value, receiver, initialized, seen)


@register("Req_Parameter Req_Result Req_NoResult Req_Receiver Req_Body", concepts=("ordered inputs",
          "explicit receivers", "result obligations"), depends_on=("Req_Builtin",), services=("Database",))
class Signature:
    @staticmethod
    def validate(e, f):
        p, a = f.predicate, f.args
        if a[0] not in e.functions:
            e.fail(f, f"{p} requires a function owner", "validation")
        if p == "Req_Parameter":
            e.db.ordered(p, a[0])
            if e.contexts.get(a[1]) != a[0] or a[1] not in e.names:
                e.fail(f, "Every input requires its function context and binding name", "validation")
            from .types import check_type_access
            check_type_access(e, a[3], a[0])
            e.type_value(a[3])
        else:
            e.db.one(p, a[0], True)
        if p == "Req_Receiver":
            if a[2] != e.functions[a[0]].args[1] or not e.db.has("Req_IsClass", a[2]):
                e.fail(f, "Receiver layout must match its function owner", "validation")
            if e.contexts.get(a[1]) != a[0]:
                e.fail(f, "Receiver requires its function context", "validation")
            e.types[a[1]] = Type(a[2])
        elif p == "Req_Result":
            from .types import check_type_access
            check_type_access(e, a[1], a[0])

    @staticmethod
    def infer(e, f):
        return Type(f.args[2]) if f.predicate == "Req_Receiver" else e.type_value(f.args[3])

    @staticmethod
    def evaluate(e, f, frame):
        e.fail(f, "Unbound function input", "runtime")


@register("Req_Apply", concepts=("arity", "argument checking", "stack bound", "call frames"),
          depends_on=("Req_Method", "Req_StaticFunction", "Req_Constructor", "Req_Member"),
          services=("Engine.infer", "Engine.evaluate", "Frame"))
class Apply:
    @staticmethod
    def validate(e, f):
        Apply.infer(e, f)

    @staticmethod
    def infer(e, f):
        _, target, *arguments = f.args
        e.access(target, f.args[0])
        signature = e.infer(target)
        target_definition = e.definition(target)
        if target_definition.predicate == "Req_Method" and e.db.has("Req_Receiver", e.resolve(target)):
            e.fail(f, "An instance method cannot be called through its class")
        if e.definition(target).predicate == "Req_IsClass":
            constructors = [name for name, info in e.functions.items()
                            if info.predicate == "Req_Constructor" and info.args[1] == e.resolve(target)
                            and e.db.one("Req_FunctionName", name, True).args[1] == ""]
            if len(constructors) != 1:
                e.fail(f, "Class calls require exactly one unnamed constructor")
            e.access(constructors[0], f.args[0])
            signature = e.signatures[constructors[0]]
        if signature.name != "Function":
            e.fail(f, f"Cannot call {signature}")
        if len(arguments) != len(signature.arguments) - 1:
            e.fail(f, "Incorrect call arity")
        for argument, expected in zip(arguments, signature.arguments[:-1]):
            fits(e, argument, expected, f)
        return signature.arguments[-1]

    @staticmethod
    def evaluate(e, f, frame):
        _, target, *arguments = f.args
        callable_value = e.evaluate(target, frame)
        if isinstance(callable_value, Type):
            constructors = [name for name, info in e.functions.items()
                            if info.predicate == "Req_Constructor" and info.args[1] == callable_value.name
                            and e.db.one("Req_FunctionName", name, True).args[1] == ""]
            callable_value = CallableValue(constructors[0])
        if not isinstance(callable_value, CallableValue):
            e.fail(f, "Target is not callable", "runtime")
        if callable_value.copy:
            receiver = callable_value.receiver
            return Object(receiver.layout, dict(receiver.fields))
        name = callable_value.function
        function = e.functions[name]
        if e.depth >= 100:
            e.fail(f, "Call depth exceeds 100", "limit")
        local = Frame(e.globals)
        for parameter, argument, expected in zip(e.parameters[name], arguments, e.signatures[name].arguments[:-1]):
            local.cells[parameter] = Cell(value_for(e, argument, expected, f, frame))
        receiver = callable_value.receiver
        if function.predicate == "Req_Constructor":
            receiver = Object(function.args[1])
        receiver_fact = e.db.one("Req_Receiver", name)
        if receiver_fact:
            local.cells[receiver_fact.args[1]] = Cell(receiver)
        e.depth += 1
        try:
            try:
                e.run_block(e.db.one("Req_Body", name, True).args[1], local)
            except Returned as returned:
                return returned.value
            return receiver if function.predicate == "Req_Constructor" else None
        finally:
            e.depth -= 1
