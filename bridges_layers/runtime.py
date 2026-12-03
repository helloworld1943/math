"""Runtime computation is separate from checking and never manufactures judgments."""

from node import Node
from .model import LanguageError, Program


class Runtime:
    def __init__(self, program: Program) -> None:
        self.program = program
        self.steps = 0
        self.events: list[str] = []

    def evaluate(self, node: Node, frame: dict[Node, int | bool], depth: int = 0) -> int | bool:
        self.steps += 1
        if self.steps > 20000 or depth > 64:
            raise LanguageError("Runtime limit exceeded (20000 visits / 64 levels)")
        item = self.program.descriptions[node]
        if item.kind == "int":
            return int(item.text)
        if item.kind == "bool":
            return item.text == "true"
        if item.kind == "parameter":
            if node not in frame:
                raise LanguageError("Unbound parameter")
            return frame[node]
        if item.kind == "operation":
            left, right = (self.evaluate(arg, frame, depth + 1) for arg in item.arguments)
            if type(left) is not int or type(right) is not int:
                raise LanguageError("Arithmetic requires exact integers")
            if item.text == "+":
                result = left + right
            elif item.text == "-":
                result = left - right
            elif item.text == "*":
                result = left * right
            elif item.text == "//":
                if right == 0:
                    raise LanguageError("Integer division by zero")
                result = left // right
            else:
                raise LanguageError(f"Unknown operation {item.text}")
            if result.bit_length() > 4096:
                raise LanguageError("Integer limit exceeded (4096 bits)")
            return result
        if item.kind == "call":
            target, *arguments = item.arguments
            function = self.program.functions[target]
            values = [self.evaluate(arg, frame, depth + 1) for arg in arguments]
            self.events.append(f"Call {function.name} with {values}; evaluate body in a fresh parameter frame")
            return self.evaluate(function.body, dict(zip(function.parameters, values)), depth + 1)
        raise LanguageError(f"No runtime rule for {item.kind}")
