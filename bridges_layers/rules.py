"""The semantic rules: explicit composition, shared judgments, declared primitives."""

from .engine import Checker, rule
from node import Node


@rule("Req_TypeFormed", "1 / Primitive judgments",
      "The named nominal type has been declared.", "Type name.",
      "Int and Bool are built-in; other types need an explicit declaration.",
      "This name denotes an available nominal type.",
      "Membership in the program's declared type-name set.")
def type_formed(c: Checker, name: str) -> str:
    c.ensure(name in c.program.types, f"Unknown type {name}")
    return name


@rule("Req_SameArity", "1 / Primitive judgments",
      "Two ordered lists have the same number of elements.", "Actual and expected counts.",
      "Counts describe the supplied argument and parameter lists.",
      "Positional pairing covers both lists completely.", "Exact integer equality.")
def same_arity(c: Checker, actual: int, expected: int) -> bool:
    c.ensure(actual == expected, f"Argument count mismatch: expected {expected}, got {actual}")
    return True


@rule("Req_TypeCompatible", "2 / Shared relationships",
      "An established actual type is acceptable for an expected type.", "Actual and expected type names.",
      "Both names must denote formed types.",
      "The actual type can be used where the expected type is required.",
      "Nominal name equality; no coercions, subtyping or implicit conversions.")
def compatible(c: Checker, actual: str, expected: str) -> bool:
    c.require("Req_TypeFormed", actual)
    c.require("Req_TypeFormed", expected)
    c.ensure(actual == expected, f"Type mismatch: expected {expected}, got {actual}")
    return True


@rule("Req_ExpressionFits", "3 / Expression obligations",
      "An expression meets an expected type.", "Expression node and expected type.",
      "Its type must be established, not merely asserted by an annotation.",
      "The expression satisfies this particular type expectation.",
      "None: composes type synthesis and the common compatibility rule.")
def expression_fits(c: Checker, expression: Node, expected: str) -> bool:
    actual = c.require("Req_TypeOf", expression)
    c.require("Req_TypeCompatible", actual, expected)
    return True


@rule("Req_ArgumentFits", "4 / Contracts and arguments",
      "One actual argument satisfies its corresponding input contract.", "Argument and expected input type.",
      "Argument and input have already been positionally paired.",
      "This argument fits this input.",
      "None: delegates to the same expression-fit rule used for bodies and annotated bindings.")
def argument_fits(c: Checker, argument: Node, expected: str) -> bool:
    c.require("Req_ExpressionFits", argument, expected)
    return True


@rule("Req_ArgumentsFit", "4 / Contracts and arguments",
      "The whole ordered argument list fits the function's inputs.", "Argument nodes and input types.",
      "A callable contract supplied the expected types.",
      "All positions fit and there are no missing or extra arguments.",
      "Finite positional traversal after the shared arity check; stops at the first failed premise.")
def arguments_fit(c: Checker, arguments: tuple[Node, ...], inputs: tuple[str, ...]) -> bool:
    c.require("Req_SameArity", len(arguments), len(inputs))
    for argument, expected in zip(arguments, inputs):
        c.require("Req_ArgumentFits", argument, expected)
    return True


@rule("Req_FunctionValid", "4 / Contracts and arguments",
      "A named function body satisfies its declared ordinary contract.", "Function description node.",
      "Parameters are symbolic typed inputs; the body is a single expression.",
      "The function's declared result is justified under its parameter assumptions.",
      "Reads the described signature; parameter annotations are explicit local assumptions, not constructed values.")
def function_valid(c: Checker, function: Node) -> bool:
    c.ensure(function in c.program.functions, "Target is not a named function")
    definition = c.program.functions[function]
    c.require("Req_TypeFormed", definition.result)
    for parameter in definition.parameters:
        c.require("Req_TypeOf", parameter)
    c.require("Req_ExpressionFits", definition.body, definition.result)
    return True


@rule("Req_Callable", "4 / Contracts and arguments",
      "The target supplies a checked named-function contract.", "Target description node.",
      "Only earlier, named, first-order functions are callable in this experiment.",
      "Its parameter and result annotations may be used for call checking.",
      "Target classification; body validity is a separate premise, never assumed.")
def callable_contract(c: Checker, target: Node) -> Node:
    c.ensure(target in c.program.functions, f"{c.program.label(target)} is not a named callable")
    c.require("Req_FunctionValid", target)
    return target


@rule("Req_ValidCall", "5 / Whole operations",
      "An ordinary function application has a justified result type.", "Call description node.",
      "The target must have a checked contract; all actual arguments must fit.",
      "This call has the checked contract's declared result type.",
      "Reads the result from the validated contract; no function body is executed here.")
def valid_call(c: Checker, call: Node) -> str:
    description = c.program.descriptions[call]
    c.ensure(description.kind == "call", "Expected a call description")
    target, *arguments = description.arguments
    function = c.require("Req_Callable", target)
    definition = c.program.functions[function]
    inputs = tuple(c.program.annotations[param] for param in definition.parameters)
    c.require("Req_ArgumentsFit", tuple(arguments), inputs)
    return definition.result


@rule("Req_TypeOf", "3 / Expression obligations",
      "Synthesize an expression's type using explicit rules for its form.", "Expression description node.",
      "Parameter annotations are scoped assumptions; call types require valid calls.",
      "A typing judgment, distinct from a runtime value.",
      "Literal classification and parameter assumptions. Arithmetic requires Int inputs and yields Int. "
      "Calls delegate to Req_ValidCall. Recursion follows smaller expression descriptions, not layer numbers.")
def type_of(c: Checker, expression: Node) -> str:
    description = c.program.descriptions[expression]
    if description.kind in ("int", "bool"):
        kind = "Int" if description.kind == "int" else "Bool"
        c.require("Req_TypeFormed", kind)
        return kind
    if description.kind == "parameter":
        kind = c.program.annotations[expression]
        c.require("Req_TypeFormed", kind)
        return kind
    if description.kind == "operation":
        for operand in description.arguments:
            c.require("Req_ExpressionFits", operand, "Int")
        return "Int"
    if description.kind == "call":
        return c.require("Req_ValidCall", expression)
    c.ensure(False, f"No typing rule for {description.kind}: {description.text}")
    raise AssertionError("ensure(False) must reject")
