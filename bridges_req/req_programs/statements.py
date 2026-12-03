"""Ordered statement checking and execution; both branches are statically checked."""

from . import register
from ..req_services import BOOL, VOID, NIL, Returned, Object
from .bindings import fits, value_for
from .records import member


def check_block(e, block):
    for fact in e.db.ordered("Req_Statement", block):
        e.invoke(e.definition(fact.args[2]), "validate")
    return block_returns(e, block)


def block_returns(e, block):
    for fact in e.db.ordered("Req_Statement", block):
        statement = e.definition(fact.args[2])
        if statement.predicate == "Req_Return":
            return True
        if statement.predicate == "Req_If" and len(statement.args) == 4:
            if block_returns(e, statement.args[2]) and block_returns(e, statement.args[3]):
                return True
    return False


@register("Req_Assign", concepts=("lvalues", "const references", "mutable record fields"),
          depends_on=("Req_HasType", "Req_Const", "Req_Member"),
          services=("Frame", "Engine.current_function"))
class Assign:
    @staticmethod
    def target(e, f):
        target = e.resolve(f.args[1])
        definition = e.definition(target)
        if definition.predicate == "Req_Member":
            kind, field, _ = member(e, definition)
            if kind != "field":
                e.fail(f, "Assignment target must be a stored field")
            function = e.functions.get(e.current_function)
            constructor_init = function is not None and function.predicate == "Req_Constructor"
            if e.db.has("Req_Const", field) and not constructor_init:
                e.fail(f, "Cannot assign a const field")
            return e.infer(field), field, definition
        if definition.predicate not in ("Req_HasType", "Req_Parameter"):
            e.fail(f, "Assignment target must be a variable, parameter or field")
        if e.db.has("Req_Const", target):
            e.fail(f, "Cannot assign a const binding")
        e.access(target, f.args[0])
        return e.infer(target), target, None

    @staticmethod
    def validate(e, f):
        expected, _, _ = Assign.target(e, f)
        fits(e, f.args[2], expected, f)

    @staticmethod
    def execute(e, f, frame):
        # Static validation establishes const/ownership permissions. Do not rely on
        # the checker's temporary active-function state during recursive execution.
        target = e.resolve(f.args[1])
        definition = e.definition(target)
        if definition.predicate == "Req_Member":
            _, field, _ = member(e, definition)
            value = value_for(e, f.args[2], e.infer(field), f, frame)
            base = e.evaluate(definition.args[1], frame)
            if not isinstance(base, Object):
                e.fail(f, "Cannot assign a field on nil", "runtime")
            base.fields[field] = value
        else:
            frame.cell(target).value = value_for(e, f.args[2], e.infer(target), f, frame)


@register("Req_Return", concepts=("function return contracts", "all-path returns"),
          depends_on=("Req_Result",), services=("Returned", "Engine.current_function"))
class Return:
    @staticmethod
    def validate(e, f):
        function = e.current_function
        if function is None:
            e.fail(f, "return is only valid inside a function")
        if e.functions[function].predicate == "Req_Constructor":
            e.fail(f, "Constructor bodies do not return a runtime value")
        expected = e.signatures[function].arguments[-1]
        if expected == VOID:
            e.fail(f, "A procedure cannot return a value")
        fits(e, f.args[1], expected, f)
        e.types[f.args[0]] = expected

    @staticmethod
    def execute(e, f, frame):
        raise Returned(value_for(e, f.args[1], e.types[f.args[0]], f, frame))


@register("Req_Print Req_Require Req_Evaluate", concepts=("runtime Boolean obligations",
          "observable output", "expression statements"), depends_on=("Req_Operation",),
          services=("Engine.evaluate", "Engine.output"))
class Simple:
    @staticmethod
    def validate(e, f):
        kind = e.infer(f.args[1])
        e.access(f.args[1], f.args[0])
        if kind == NIL:
            e.fail(f, "nil requires an explicit nominal type context")
        if f.predicate == "Req_Require":
            e.require_type(kind, BOOL, f)

    @staticmethod
    def execute(e, f, frame):
        value = e.evaluate(f.args[1], frame)
        if f.predicate == "Req_Print":
            if len(e.output) >= 2000:
                e.fail(f, "Print output exceeds 2000 lines", "runtime")
            e.output.append(e.display(value))
        elif f.predicate == "Req_Require" and value is not True:
            e.fail(f, "require(false)", "runtime")


@register("Req_If Req_While", concepts=("Boolean conditions", "ordered state transitions",
          "lexical block frames", "static dead-branch checking"), depends_on=("Req_Block", "Req_Statement"),
          services=("Engine.check_block", "Engine.run_block", "Engine.tick"))
class Control:
    @staticmethod
    def validate(e, f):
        if f.predicate == "Req_If" and len(f.args) not in (3, 4):
            e.fail(f, "If requires exactly a then block and optional else block", "validation")
        e.require_type(e.infer(f.args[1]), BOOL, f)
        for block in f.args[2:]:
            if not e.db.has("Req_Block", block):
                e.fail(f, "Control-flow bodies must be explicit blocks", "validation")
            if e.contexts.get(block) != e.contexts.get(f.args[0]):
                e.fail(f, "Control-flow body requires the statement's lexical parent", "validation")
            e.check_block(block)

    @staticmethod
    def execute(e, f, frame):
        if f.predicate == "Req_If":
            if e.evaluate(f.args[1], frame):
                e.run_block(f.args[2], frame)
            elif len(f.args) == 4:
                e.run_block(f.args[3], frame)
        else:
            while e.evaluate(f.args[1], frame):
                e.tick()
                e.run_block(f.args[2], frame)
