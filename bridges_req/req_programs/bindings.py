"""Bindings, const references, default creation and variable initialization DAG."""

from . import register
from ..req_services import BOOL, INT, FLOAT, STRING, Type, Object, Cell, NIL


def has_constructors(e, layout):
    return any(f.predicate == "Req_Constructor" and f.args[1] == layout for f in e.functions.values())


def default_allowed(e, kind, fact, visited=None):
    visited = set() if visited is None else visited
    if kind in (BOOL, INT, FLOAT, STRING):
        return
    if kind.name in e.fields:
        if has_constructors(e, kind.name):
            e.fail(fact, "Constructor-controlled classes do not permit defaults or nil")
        if kind in visited:
            return
        visited.add(kind)
        for field in e.fields[kind.name]:
            default_allowed(e, e.infer(field), fact, visited)
        return
    e.fail(fact, f"{kind} has no automatic default")


def default(e, kind, nil=False, visited=None):
    if kind in (BOOL, INT, FLOAT, STRING):
        return {BOOL: False, INT: 0, FLOAT: 0.0, STRING: ""}[kind]
    if nil:
        if kind.name not in e.nil_objects:
            result = Object(kind.name, nil=True)
            e.nil_objects[kind.name] = result
            result.fields.update({field: default(e, e.infer(field), nil=True) for field in e.fields[kind.name]})
        return e.nil_objects[kind.name]
    return Object(kind.name, {field: default(e, e.infer(field), nil=True) for field in e.fields[kind.name]})


def fits(e, node, expected, fact):
    e.access(node, fact.args[0])
    actual = infer_expected(e, node, expected, fact)
    if actual == NIL:
        default_allowed(e, expected, fact)
        if expected.name not in e.fields:
            e.fail(fact, "nil requires a nominal class type")
        return
    e.require_type(actual, expected, fact)


def infer_expected(e, node, expected, fact):
    node = e.resolve(node)
    definition = e.definition(node)
    if definition.predicate == "Req_Literal" and definition.args[1] == "integer" and expected in (INT, FLOAT):
        previous = e.literal_expectations.get(node)
        if previous is not None and previous != expected:
            e.fail(fact, "A shared literal has inconsistent contextual types", "validation")
        e.literal_expectations[node] = expected
        e.types[node] = expected
        return expected
    if definition.predicate == "Req_Operation" and expected in (INT, FLOAT):
        if definition.args[1] in ("+", "-", "*", "/", "%"):
            from .values import Operation
            actual = Operation.infer(e, definition, expected)
            e.types[node] = actual
            return actual
    return e.infer(node)


def value_for(e, node, expected, fact, frame):
    value = e.evaluate(node, frame)
    return default(e, expected, nil=True) if value is None and expected.name in e.fields else value


def schedule(e):
    """Topologically initialize globals, including dependencies through function bodies."""
    variables = [item.args[2] for package in e.package_order for item in e.db.ordered("Req_TopLevel", package)
                 if e.db.has("Req_HasType", item.args[2])]
    e.global_variables = variables
    variable_set = set(variables)
    edges = {}
    def dependencies(node, seen):
        node = e.resolve(node)
        if node in variable_set:
            return {node}
        if node in seen:
            return set()
        seen = seen | {node}
        result = set()
        fact = e.definitions.get(node)
        if fact:
            for value in fact.args[1:]:
                if isinstance(value, str) and value in e.db.symbols:
                    result.update(dependencies(value, seen))
        if node in e.functions:
            body = e.db.one("Req_Body", node, True)
            result.update(dependencies(body.args[1], seen))
        for statement in e.db.all("Req_Statement", node):
            result.update(dependencies(statement.args[2], seen))
        initializer = e.db.one("Req_Initialize", node)
        if initializer:
            result.update(dependencies(initializer.args[1], seen))
        for field in e.db.all("Req_InitializerField", node):
            result.update(dependencies(field.args[3], seen))
        if e.db.has("Req_Member", node):
            # A member call can read package globals through its implementation.
            from .records import member
            kind, target, _ = member(e, e.db.one("Req_Member", node))
            if kind == "method":
                result.update(dependencies(target, seen))
        if fact and fact.predicate == "Req_Apply":
            target = e.resolve(fact.args[1])
            if e.db.has("Req_IsClass", target):
                for function, info in e.functions.items():
                    if info.predicate == "Req_Constructor" and info.args[1] == target:
                        if e.db.one("Req_FunctionName", function, True).args[1] == "":
                            result.update(dependencies(function, seen))
        return result
    for node in variables:
        initializer = e.db.one("Req_Initialize", node)
        edges[node] = dependencies(initializer.args[1], set()) if initializer else set()
    visiting, visited = set(), set()
    def visit(node):
        if node in visiting:
            e.fail(None, f"Cyclic variable initialization at {node}")
        if node in visited:
            return
        visiting.add(node)
        for dependency in variables:
            if dependency in edges[node]:
                visit(dependency)
        visiting.remove(node)
        visited.add(node)
        e.initialization.append(node)
    for node in variables:
        visit(node)


@register("Req_HasType Req_Initialize Req_Const", concepts=("typed bindings", "const references",
          "topological initialization", "default values", "nil identity"),
          depends_on=("Req_TypeAlias", "Req_IsClass"), services=("Frame", "Cell", "Engine.infer"))
class Binding:
    @staticmethod
    def validate(e, f):
        p, a = f.predicate, f.args
        e.db.one(p, a[0], True)
        if p == "Req_HasType":
            from .types import check_type_access
            check_type_access(e, a[1], a[0])
            kind = e.type_value(a[1])
            if kind.name in ("Void", "Sort", "SortU", "Function"):
                e.fail(f, "Type-valued and function-valued storage requires static dependent rules", "unsupported")
            e.types[a[0]] = kind
            initializer = e.db.one("Req_Initialize", a[0])
            if initializer:
                fits(e, initializer.args[1], kind, initializer)
            elif not any(field.args[1] == a[0] for field in e.db.all("Req_ClassField")):
                default_allowed(e, kind, f)
        elif p == "Req_Initialize":
            if not e.db.has("Req_HasType", a[0]):
                e.fail(f, "Initialize requires a typed variable binding", "validation")
            fits(e, a[1], e.infer(a[0]), f)
        elif p == "Req_Const":
            definition = e.definition(a[0])
            if definition.predicate not in ("Req_HasType", "Req_Parameter", "Req_SchemaParameter"):
                e.fail(f, "Const requires a variable, field or input", "validation")

    @staticmethod
    def infer(e, f):
        return e.type_value(f.args[1])

    @staticmethod
    def evaluate(e, f, frame):
        e.fail(f, f"Binding {f.args[0]} was read before initialization", "runtime")

    @staticmethod
    def execute(e, f, frame):
        node = f.args[0]
        initializer = e.db.one("Req_Initialize", node)
        kind = e.infer(node)
        value = value_for(e, initializer.args[1], kind, initializer, frame) if initializer else default(e, kind)
        frame.cells[node] = Cell(value)
