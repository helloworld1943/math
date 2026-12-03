"""The chosen connections between three otherwise independent systems."""

from dataclasses import dataclass

from node import Node
from .function_system import Functions
from .graph import LanguageError, Store
from .number_system import Numbers
from .type_system import Types


@dataclass(frozen=True)
class Contract:
    inputs: tuple[str, ...]
    result: str


class Bridge:
    def __init__(self) -> None:
        self.store = Store()
        self.numbers = Numbers(self.store)
        self.types = Types(self.store)
        self.functions = Functions(self.store)
        self.contracts: dict[Node, Contract] = {}
        self.trace: list[str] = []
        self.types.declare("Int")
        self.steps = 0

    def literal(self, value: int) -> Node:
        node = self.numbers.literal(value)
        self.types.assert_type(node, "Int")
        self.trace.append(f"number/type: literal n{node.number} has type Int")
        return node

    def operation(self, operator: str, left: Node, right: Node) -> Node:
        self.types.require(left, "Int")
        self.types.require(right, "Int")
        node = self.numbers.operation(operator, left, right)
        self.types.assert_type(node, "Int")
        self.trace.append(f"number/type: {operator} requires Int operands and produces Int")
        return node

    def parameter(self, name: str, type_name: str) -> Node:
        self.types.require_type(type_name)
        node = self.functions.parameter(name)
        self.types.assert_type(node, type_name)
        self.trace.append(f"function/type: parameter {name} assumes {type_name}")
        return node

    def define(self, parameters: tuple[Node, ...], body: Node, result: str) -> Node:
        self.types.require(body, result)
        inputs = tuple(self.types.facts[node] for node in parameters)
        node = self.functions.define(parameters, body)
        self.contracts[node] = Contract(inputs, result)
        self.store.add("bridge", "contract", (node, *(self.types.require_type(t)
                       for t in (*inputs, result))))
        self.trace.append(f"function/type: checked body against contract {inputs} -> {result}")
        return node

    def application(self, function: Node, arguments: tuple[Node, ...]) -> Node:
        contract = self.contracts.get(function)
        if contract is None:
            raise LanguageError("Function has no checked bridge contract")
        if len(arguments) != len(contract.inputs):
            raise LanguageError("Function argument count mismatch")
        for argument, expected in zip(arguments, contract.inputs):
            self.types.require(argument, expected)
        node = self.functions.application(function, arguments)
        self.types.assert_type(node, contract.result)
        self.trace.append(f"function/type: checked call n{node.number}, result {contract.result}")
        return node

    def evaluate(self, node: Node, environment: dict[Node, int] | None = None,
                 depth: int = 0) -> int:
        self.steps += 1
        if self.steps > 20000 or depth > 64:
            raise LanguageError("Evaluation limit exceeded (20000 steps / 64 levels)")
        bindings = {} if environment is None else environment
        description = self.store.descriptions[node]
        if description.system == "number":
            if description.kind == "literal":
                return self.numbers.integer(int(description.text))
            left, right = description.arguments
            return self.numbers.compute(
                description.kind, self.evaluate(left, bindings, depth + 1),
                self.evaluate(right, bindings, depth + 1))
        if description.system == "function":
            if description.kind == "parameter":
                if node not in bindings:
                    raise LanguageError("Unbound function parameter")
                return bindings[node]
            if description.kind == "application":
                function, *arguments = description.arguments
                values = tuple(self.evaluate(arg, bindings, depth + 1) for arg in arguments)
                self.trace.append("function/number: evaluate arguments, bind opaque values, evaluate body")
                return self.functions.apply(
                    function, values,
                    lambda body, frame: self.evaluate(body, frame, depth + 1))
        raise LanguageError(f"No evaluation bridge for {description.system}/{description.kind}")
