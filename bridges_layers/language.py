"""Check first, report actual obligation dependencies, then optionally execute."""

from . import rules
from .engine import Checker
from .model import LanguageError, Program
from .runtime import Runtime


def analyze(source: str, *, check_only: bool = False) -> dict[str, object]:
    if type(check_only) is not bool:
        raise LanguageError("check_only must be Boolean")
    program = Program.parse(source)
    checker = Checker(program)
    accepted = checker.check()
    runtime = Runtime(program)
    output: list[int | bool] = []
    variables: dict[str, int | bool] = {}
    execution: dict[str, object] = {"status": "not-run", "reason":
        "Check-only requested" if check_only else "Static obligations did not all succeed"}
    if accepted and not check_only:
        try:
            variables = {name: runtime.evaluate(node, {}) for name, node in program.bindings}
            output = [runtime.evaluate(node, {}) for node in program.prints]
        except LanguageError as error:
            output, variables = [], {}
            execution = {"status": "failed", "error": str(error)}
        else:
            execution = {"status": "completed"}
    return {
        "accepted": accepted, "checkOnly": check_only, "execution": execution,
        "output": output, "variables": variables, "runtimeEvents": runtime.events,
        "runtimeSteps": runtime.steps, "roots": checker.roots, "obligations": checker.report(),
        "descriptions": [
            {"id": node.number, "kind": item.kind, "text": item.text, "line": item.line,
             "declaredType": program.annotations.get(node),
             "arguments": [arg.number for arg in item.arguments],
             "physicalTargets": [program.graph.get_output(node, slot).number
                                 for slot in range(program.graph.get_output_count(node))]}
            for node, item in program.descriptions.items()
        ],
        "scope": "Small first-order expression language; not full Nod or a general proof kernel",
    }
