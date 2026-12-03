"""Universe constants, transparent aliases, nondependent function and primitive views."""

from . import register
from ..req_services import Type, SORT1


def check_type_access(e, node, site, seen=None):
    seen = set() if seen is None else seen
    node = e.resolve(node)
    if node in seen:
        return
    seen.add(node)
    e.access(node, site)
    definition = e.definition(node)
    if definition.predicate in ("Req_TypeAlias", "Req_FunctionType", "Req_LayoutType", "Req_TypeOnly"):
        for child in definition.args[1:]:
            check_type_access(e, child, site, seen)


@register("Req_Builtin", concepts=("primitive type values", "universe hierarchy"),
          services=("immutable Type",))
class Builtin:
    @staticmethod
    def validate(e, f):
        _, name, level = f.args
        if name == "Sort":
            normal = level.lstrip("0") or "0"
            if not level.isascii() or not level.isdecimal() or len(normal) > 3 or int(normal) > 100:
                e.fail(f, "Invalid universe level")
        elif name not in ("Int", "Bool", "Float", "String", "SortU") or level:
            e.fail(f, "Unknown builtin or invalid level")
        elif name == "SortU":
            e.fail(f, "SortU needs universe-polymorphic static rules", "unsupported")

    @staticmethod
    def type_value(e, f):
        Builtin.validate(e, f)
        _, name, level = f.args
        return Type("Sort", (Type(str(int(level.lstrip("0") or "0"))),)) if name == "Sort" else Type(name)

    @staticmethod
    def infer(e, f):
        kind = Builtin.type_value(e, f)
        return Type("Sort", (Type(str(int(kind.arguments[0].name) + 1)),)) if kind.name == "Sort" else SORT1

    @staticmethod
    def evaluate(e, f, frame):
        return Builtin.type_value(e, f)


@register("Req_TypeAlias", concepts=("storage-free aliases", "delta conversion", "cycle rejection"),
          depends_on=("Req_Builtin",), services=("Engine.type_value", "immutable Type"))
class Alias:
    @staticmethod
    def validate(e, f):
        check_type_access(e, f.args[1], f.args[0])
        e.type_value(f.args[0])

    @staticmethod
    def type_value(e, f):
        return e.type_value(f.args[1])

    @staticmethod
    def infer(e, f):
        return e.infer(f.args[1])

    @staticmethod
    def evaluate(e, f, frame):
        return e.type_value(f.args[0])

    @staticmethod
    def execute(e, f, frame):
        return None


@register("Req_FunctionType", concepts=("nondependent arrow types",), depends_on=("Req_TypeAlias",),
          services=("Engine.type_value",))
class FunctionType:
    @staticmethod
    def validate(e, f):
        FunctionType.type_value(e, f)

    @staticmethod
    def type_value(e, f):
        return Type("Function", tuple(e.type_value(node) for node in f.args[1:]))

    @staticmethod
    def infer(e, f):
        FunctionType.type_value(e, f)
        universes = [e.infer(node) for node in f.args[1:]]
        if any(kind.name != "Sort" for kind in universes):
            e.fail(f, "Function domains and codomains must be types")
        return Type("Sort", (Type(str(max(int(kind.arguments[0].name) for kind in universes))),))

    @staticmethod
    def evaluate(e, f, frame):
        return e.type_value(f.args[0])


@register("Req_LayoutType Req_TypeOnly", concepts=("primitive layout erasure", "safe view restrictions"),
          depends_on=("Req_Builtin",), services=("Engine.type_value",))
class Views:
    @staticmethod
    def validate(e, f):
        Views.type_value(e, f)

    @staticmethod
    def type_value(e, f):
        types = [e.type_value(node) for node in f.args[1:]]
        if any(kind.name not in ("Int", "Bool", "Float", "String") for kind in types):
            e.fail(f, "Nonprimitive erased/refined views need dependent layout rules", "unsupported")
        if len(types) == 2 and types[0] != types[1]:
            e.fail(f, "A primitive layout cannot represent a different semantic type")
        return types[-1]

    @staticmethod
    def infer(e, f):
        Views.type_value(e, f)
        return SORT1

    @staticmethod
    def evaluate(e, f, frame):
        return e.type_value(f.args[0])


@register("Req_Annotation", concepts=("checked annotations",), depends_on=("Req_HasType",),
          services=("Engine.infer", "Engine.type_value", "Engine.require_type"))
class Annotation:
    @staticmethod
    def validate(e, f):
        Annotation.infer(e, f)

    @staticmethod
    def infer(e, f):
        from .bindings import fits
        kind = e.type_value(f.args[2])
        fits(e, f.args[1], kind, f)
        return kind

    @staticmethod
    def evaluate(e, f, frame):
        from .bindings import value_for
        return value_for(e, f.args[1], e.infer(f.args[0]), f, frame)

    @staticmethod
    def execute(e, f, frame):
        return Annotation.evaluate(e, f, frame)
