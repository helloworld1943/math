"""Literal, primitive operation and bounded scalar evaluation programs."""

import json
import math
import re

from . import register
from ..req_services import INT, BOOL, FLOAT, STRING, NIL


def bounded(e, f, value):
    if type(value) is int and value.bit_length() > 100000:
        e.fail(f, "Integer exceeds 100000 bits", "limit")
    if type(value) is float and not math.isfinite(value):
        e.fail(f, "Float must be finite", "limit")
    if isinstance(value, str):
        if len(value) > 32000:
            e.fail(f, "String exceeds 32000 characters", "limit")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            e.fail(f, "String requires valid Unicode scalar values")
    return value


@register("Req_Literal", concepts=("exact scalar types", "Unicode strings", "bounded literals"),
          services=("immutable Type",))
class Literal:
    @staticmethod
    def value(e, f):
        _, kind, raw = f.args
        try:
            if kind == "integer" and re.fullmatch(r"[0-9]+", raw):
                if len(raw) > 30104:
                    e.fail(f, "Integer literal exceeds bit limit", "limit")
                # Chunking does not depend on the host's decimal conversion limit.
                value = 0
                for start in range(0, len(raw), 1000):
                    chunk = raw[start:start + 1000]
                    value = value * 10 ** len(chunk) + int(chunk)
            elif kind == "decimal" and re.fullmatch(r"(?:[0-9]+\.[0-9]+(?:[eE][+-]?[0-9]+)?|[0-9]+[eE][+-]?[0-9]+)", raw):
                value = float(raw)
            elif kind == "string":
                value = json.loads(raw)
                if not isinstance(value, str):
                    e.fail(f, "String literal spelling must decode to a String")
            elif kind == "boolean" and raw in ("true", "false"):
                value = raw == "true"
            elif kind == "nil_literal" and raw == "nil":
                value = None
            else:
                e.fail(f, f"Invalid {kind} literal spelling")
        except (ValueError, OverflowError) as error:
            e.fail(f, f"Malformed literal: {error}")
        return bounded(e, f, value)

    @staticmethod
    def validate(e, f):
        Literal.value(e, f)

    @staticmethod
    def infer(e, f):
        Literal.value(e, f)
        if f.args[0] in e.literal_expectations:
            return e.literal_expectations[f.args[0]]
        return {"integer": INT, "decimal": FLOAT, "string": STRING, "boolean": BOOL, "nil_literal": NIL}[f.args[1]]

    @staticmethod
    def evaluate(e, f, frame):
        value = Literal.value(e, f)
        if f.args[1] == "integer" and e.literal_expectations.get(f.args[0]) == FLOAT:
            try:
                value = float(value)
            except OverflowError:
                e.fail(f, "Float literal overflow", "runtime")
        return bounded(e, f, value)


@register("Req_Operation", concepts=("no Bool numeric coercion", "truncating integer division",
          "short circuit", "resource guards"), depends_on=("Req_Literal",), services=("Engine.infer", "Engine.evaluate"))
class Operation:
    @staticmethod
    def validate(e, f):
        Operation.infer(e, f)

    @staticmethod
    def infer(e, f, expected=None):
        from .bindings import infer_expected
        _, operator, *nodes = f.args
        if len(nodes) == 1:
            hint = BOOL if operator == "!" else expected
            types = [infer_expected(e, nodes[0], hint, f) if hint else e.infer(nodes[0])]
        elif len(nodes) == 2:
            left_node, right_node = (e.definition(node) for node in nodes)
            left_integer = left_node.predicate == "Req_Literal" and left_node.args[1] == "integer"
            right_integer = right_node.predicate == "Req_Literal" and right_node.args[1] == "integer"
            if left_integer and not right_integer:
                right = e.infer(nodes[1])
                left = infer_expected(e, nodes[0], right, f)
            else:
                left = infer_expected(e, nodes[0], expected, f) if expected else e.infer(nodes[0])
                right = infer_expected(e, nodes[1], left, f)
            types = [left, right]
        else:
            types = [e.infer(node) for node in nodes]
        for node in nodes:
            e.access(node, f.args[0])
        if len(types) == 1:
            if operator == "!" and types[0] == BOOL:
                return BOOL
            if operator in ("+", "-") and types[0] in (INT, FLOAT):
                return types[0]
        if len(types) == 2:
            left, right = types
            if operator in ("&&", "&", "||", "|") and left == right == BOOL:
                return BOOL
            if operator in ("==", "!=") and left == right and (
                left in (INT, BOOL, FLOAT, STRING) or left.name in e.fields
            ):
                return BOOL
            if operator in ("==", "!=") and ((left == NIL and right.name in e.fields) or (right == NIL and left.name in e.fields)):
                from .bindings import default_allowed
                default_allowed(e, right if left == NIL else left, f)
                return BOOL
            if operator in ("<", "<=", ">", ">=") and left == right and left in (INT, FLOAT):
                return BOOL
            if operator == "+" and left == right == STRING:
                return STRING
            if operator in ("+", "-", "*", "/", "%") and left == right and left in (INT, FLOAT):
                return left
        e.fail(f, f"Invalid operator {operator} for {[str(t) for t in types]}")

    @staticmethod
    def evaluate(e, f, frame):
        _, op, *nodes = f.args
        left = e.evaluate(nodes[0], frame)
        if len(nodes) == 1:
            return bounded(e, f, not left if op == "!" else +left if op == "+" else -left)
        if op in ("&&", "&") and not left:
            return False
        if op in ("||", "|") and left:
            return True
        right = e.evaluate(nodes[1], frame)
        if op in ("==", "!=") and (left is None or right is None):
            from .bindings import default
            if left is None:
                left = default(e, e.infer(nodes[1]), nil=True)
            if right is None:
                right = default(e, e.infer(nodes[0]), nil=True)
        if op in ("&&", "&", "||", "|"):
            return right
        if op == "*" and type(left) is int and left and right and left.bit_length() + right.bit_length() > 100001:
            e.fail(f, "Integer multiplication exceeds bit limit", "limit")
        if op == "+" and isinstance(left, str) and len(left) + len(right) > 32000:
            e.fail(f, "String exceeds 32000 characters", "limit")
        if op in ("/", "%") and right == 0:
            e.fail(f, "Division by zero", "runtime")
        if op in ("/", "%") and type(left) is int:
            quotient = abs(left) // abs(right) * (-1 if (left < 0) != (right < 0) else 1)
            return bounded(e, f, quotient if op == "/" else left - quotient * right)
        try:
            operations = {
                "+": lambda: left + right, "-": lambda: left - right, "*": lambda: left * right,
                "/": lambda: left / right, "%": lambda: math.fmod(left, right),
                "==": lambda: left == right, "!=": lambda: left != right,
                "<": lambda: left < right, "<=": lambda: left <= right,
                ">": lambda: left > right, ">=": lambda: left >= right,
            }
            return bounded(e, f, operations[op]())
        except (OverflowError, ValueError):
            e.fail(f, "Invalid or non-finite numeric result", "runtime")
