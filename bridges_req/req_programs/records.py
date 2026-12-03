"""Ordinary nominal records, storage order, shallow copy and member dispatch."""

from . import register
from ..req_services import Type, SORT1, CallableValue, Object
from .bindings import default_allowed, default, has_constructors, fits, value_for


def prepare(e):
    for f in e.db.all("Req_IsClass"):
        e.fields[f.args[0]] = [field.args[1] for field in e.db.ordered("Req_ClassField", f.args[0])]


def member(e, f):
    _, base, selector = f.args
    base = e.resolve(base)
    definition = e.definition(base)
    static = definition.predicate in ("Req_IsClass", "Req_TypeAlias")
    layout = e.type_value(base).name if static else e.infer(base).name
    if layout not in e.fields:
        e.fail(f, f"{layout} has no members")
    e.access(base, f.args[0])
    fields = [field for field in e.fields[layout] if e.names[field] == selector]
    aliases = [alias.args[0] for alias in e.db.all("Req_TypeAlias")
               if e.contexts.get(alias.args[0]) == layout and e.names.get(alias.args[0]) == selector]
    methods = [name for name, info in e.functions.items() if info.args[1] == layout
               and e.db.one("Req_FunctionName", name, True).args[1] == selector]
    candidates = fields + aliases + methods
    if not candidates and selector == "Copy" and not static and not has_constructors(e, layout):
        return "copy", layout, False
    if len(candidates) != 1:
        e.fail(f, f"Unknown or ambiguous member {selector} of {layout}")
    target = candidates[0]
    e.access(target, f.args[0])
    if target in fields:
        if static:
            e.fail(f, "Stored fields require an instance receiver")
        return "field", target, static
    if target in aliases:
        return "alias", target, static
    function = e.functions[target]
    if definition.predicate == "Req_TypeAlias":
        e.fail(f, "A type alias does not introduce a static function receiver")
    if function.predicate == "Req_Method" and static:
        e.fail(f, "Instance method requires an instance receiver")
    if function.predicate in ("Req_StaticFunction", "Req_Constructor") and not static:
        e.fail(f, "Static functions and constructors require a class selector")
    return "method", target, static


@register("Req_IsClass Req_ClassField", concepts=("nominal records", "ordered storage",
          "alias/storage separation", "recursive layouts"), depends_on=("Req_HasType", "Req_MemberOrder"),
          services=("immutable Type", "Database"))
class Class:
    @staticmethod
    def validate(e, f):
        if f.predicate == "Req_IsClass":
            node, domain = f.args
            if e.type_value(domain) != SORT1:
                e.fail(f, "Proposition generators, evidence classes and higher universes need dependent proof rules", "unsupported")
            fields = e.fields[node]
            members = [row.args[2] for row in e.db.ordered("Req_MemberOrder", node)]
            expected_members = set(fields) | {
                alias.args[0] for alias in e.db.all("Req_TypeAlias") if e.contexts.get(alias.args[0]) == node
            }
            if set(members) != expected_members or len(members) != len(expected_members):
                e.fail(f, "MemberOrder must enumerate every field and alias once", "validation")
            for position, item in enumerate(members):
                definition = e.definition(item)
                if definition.predicate == "Req_TypeAlias":
                    universe = e.infer(item)
                    if universe.name != "Sort" or int(universe.arguments[0].name) > 1:
                        e.fail(f, "Alias type exceeds the class universe")
                pending, seen = [definition.args[1]], set()
                while pending:
                    dependency = e.resolve(pending.pop())
                    if dependency in seen:
                        continue
                    seen.add(dependency)
                    if dependency in members and members.index(dependency) >= position:
                        e.fail(f, "Schema field and alias dependencies must refer to earlier members")
                    dependency_fact = e.definition(dependency)
                    if dependency_fact.predicate in ("Req_TypeAlias", "Req_FunctionType", "Req_LayoutType", "Req_TypeOnly"):
                        pending.extend(dependency_fact.args[1:])
            for field in fields:
                if e.contexts.get(field) != node or field not in e.names:
                    e.fail(f, "Every class field requires its class context and binding name", "validation")
                e.db.one("Req_HasType", field, True)
            for method in e.functions:
                if e.functions[method].args[1] == node:
                    selector = e.db.one("Req_FunctionName", method, True).args[1]
                    if selector and selector in {e.names[field] for field in fields}:
                        e.fail(f, "Methods and fields cannot share a selector")
        else:
            owner, field, _ = f.args
            if owner not in e.fields or field not in e.fields[owner]:
                e.fail(f, "ClassField requires a class owner", "validation")
            if not e.db.has("Req_HasType", field):
                e.fail(f, "Stored field is missing HasType", "validation")
            if e.db.has("Req_Initialize", field):
                e.fail(f, "Schema fields cannot have variable initializers", "validation")
            if e.names.get(field) == "Copy":
                e.fail(f, "Copy is a reserved stored field name")

    @staticmethod
    def type_value(e, f):
        return Type(f.args[0])

    @staticmethod
    def infer(e, f):
        return SORT1

    @staticmethod
    def evaluate(e, f, frame):
        return Type(f.args[0])


@register("Req_Member", concepts=("field projection", "visibility", "static/instance dispatch",
          "implicit shallow Copy"), depends_on=("Req_IsClass", "Req_FunctionName", "Req_Public"),
          services=("CallableValue", "Object", "Engine.access"))
class Member:
    @staticmethod
    def validate(e, f):
        Member.infer(e, f)

    @staticmethod
    def infer(e, f):
        kind, target, static = member(e, f)
        if kind == "copy" or kind == "method" and not static:
            for consumer in e.db.facts:
                if f.args[0] not in consumer.args or consumer is f:
                    continue
                if consumer.predicate == "Req_InContext":
                    continue
                if consumer.predicate == "Req_Apply" and consumer.args[1] == f.args[0] and f.args[0] not in consumer.args[2:]:
                    continue
                e.fail(f, "Instance methods and implicit Copy may only appear as call selectors")
        if kind == "copy":
            return Type("Function", (Type(target),))
        return e.infer(target)

    @staticmethod
    def type_value(e, f):
        kind, target, _ = member(e, f)
        if kind != "alias":
            e.fail(f, "Only a storage-free alias can be used as a member type")
        return e.type_value(target)

    @staticmethod
    def evaluate(e, f, frame):
        kind, target, static = member(e, f)
        base = e.evaluate(f.args[1], frame)
        if kind == "alias":
            return e.type_value(target)
        if kind == "method":
            return CallableValue(target, None if static else base)
        if not isinstance(base, Object):
            e.fail(f, "Member receiver is not a class object", "runtime")
        if kind == "copy":
            return CallableValue("", base, copy=True)
        if target not in base.fields:
            e.fail(f, "Uninitialized constructor field", "runtime")
        return base.fields[target]


@register("Req_ClassValue Req_InitializerField", concepts=("ordered record literals", "default fields",
          "constructor-controlled creation"), depends_on=("Req_IsClass", "Req_HasType"),
          services=("Object", "Engine.type_value", "Database.ordered"))
class ClassValue:
    @staticmethod
    def validate(e, f):
        if f.predicate == "Req_InitializerField":
            if not e.db.has("Req_ClassValue", f.args[0]):
                e.fail(f, "InitializerField needs a ClassValue", "validation")
            return
        layout = e.type_value(f.args[1]).name
        if layout not in e.fields:
            e.fail(f, "A class literal requires a class layout")
        if has_constructors(e, layout):
            e.fail(f, "A constructor-controlled class cannot use a direct literal")
        initializers = e.db.ordered("Req_InitializerField", f.args[0])
        seen = set()
        for item in initializers:
            _, _, selector, expression = item.args
            fields = [field for field in e.fields[layout] if e.names[field] == selector]
            if len(fields) != 1 or selector in seen:
                e.fail(item, "Unknown or duplicate initializer field")
            seen.add(selector)
            field = fields[0]
            e.access(field, f.args[0])
            fits(e, expression, e.infer(field), item)
        for field in e.fields[layout]:
            if e.names[field] not in seen:
                default_allowed(e, e.infer(field), f)

    @staticmethod
    def infer(e, f):
        ClassValue.validate(e, f)
        return e.type_value(f.args[1])

    @staticmethod
    def evaluate(e, f, frame):
        layout = e.type_value(f.args[1]).name
        values = e.db.ordered("Req_InitializerField", f.args[0])
        provided = {row.args[2] for row in values}
        fields = {field: default(e, e.infer(field), nil=True) for field in e.fields[layout]
                  if e.names[field] not in provided}
        for row in values:
            field = next(field for field in e.fields[layout] if e.names[field] == row.args[2])
            fields[field] = value_for(e, row.args[3], e.infer(field), row, frame)
        ordered = {}
        for field in e.fields[layout]:
            ordered[field] = fields[field]
        return Object(layout, ordered)
