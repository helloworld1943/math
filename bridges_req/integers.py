"""The first small subsystem: exact integer computation and numeric requirements."""

MAX_BITS = 4096


class IntegerInputError(ValueError):
    """An operation received something outside its input contract."""


class IntegerLimitError(ValueError):
    """An integer exceeded the experiment's resource budget."""


ARITIES = {
    "Req_Int": 1,
    "Req_Nat": 1,
    "Req_Equal": 2,
    "Req_BiggerThan": 2,
    "Req_LessThan": 2,
}


def integer(value: object) -> int:
    if type(value) is not int:
        raise IntegerInputError("Expected an integer (not Bool, Float, text, or null)")
    if value.bit_length() > MAX_BITS:
        raise IntegerLimitError(f"Integer exceeds the {MAX_BITS}-bit budget")
    return value


def compute(operator: str, arguments: tuple[int, ...]) -> int:
    values = tuple(integer(value) for value in arguments)
    if operator in ("negate", "positive"):
        if len(values) != 1:
            raise IntegerInputError("Unary arithmetic requires one argument")
        return integer(-values[0] if operator == "negate" else values[0])
    if len(values) != 2:
        raise IntegerInputError("Binary arithmetic requires two arguments")
    left, right = values
    if operator == "+":
        result = left + right
    elif operator == "-":
        result = left - right
    elif operator == "*":
        result = left * right
    elif operator == "/":
        if right == 0:
            raise IntegerInputError("Division by zero")
        quotient = abs(left) // abs(right)
        result = -quotient if (left < 0) != (right < 0) else quotient
    else:
        raise IntegerInputError(f"Unknown integer operation '{operator}'")
    return integer(result)


def check(requirement: str, arguments: tuple[int, ...]) -> bool:
    if requirement not in ARITIES or len(arguments) != ARITIES[requirement]:
        raise IntegerInputError(f"Unknown requirement or incorrect arity: '{requirement}'")
    values = tuple(integer(value) for value in arguments)
    if requirement == "Req_Int":
        return True
    if requirement == "Req_Nat":
        return values[0] >= 0
    if requirement == "Req_Equal":
        return values[0] == values[1]
    if requirement == "Req_BiggerThan":
        return values[0] > values[1]
    return values[0] < values[1]
