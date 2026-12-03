"""Integer descriptions and arithmetic; no types or functions."""

from bridges.graph import LanguageError, Store
from node import Node


class Numbers:
    OPERATIONS = frozenset(("+", "-", "*", "//"))

    def __init__(self, store: Store) -> None:
        self.store = store

    @staticmethod
    def integer(value: int) -> int:
        if type(value) is not int:
            raise LanguageError("Arithmetic requires exact integers")
        if value.bit_length() > 4096:
            raise LanguageError("Integer limit exceeded (4096 bits)")
        return value

    def literal(self, value: int) -> Node:
        return self.store.add("number", "literal", text=str(self.integer(value)))

    def operation(self, operator: str, left: Node, right: Node) -> Node:
        if operator not in self.OPERATIONS:
            raise LanguageError(f"Unknown integer operation {operator}")
        return self.store.add("number", operator, (left, right))

    def compute(self, operator: str, left: int, right: int) -> int:
        self.integer(left)
        self.integer(right)
        if operator == "+":
            result = left + right
        elif operator == "-":
            result = left - right
        elif operator == "*":
            result = left * right
        elif operator == "//":
            if right == 0:
                raise LanguageError("Integer division by zero")
            result = left // right
        else:
            raise LanguageError(f"Unknown integer operation {operator}")
        return self.integer(result)
