"""Runtime program registry, real invocation traces and inspectable source."""

from dataclasses import dataclass
from functools import partial
import inspect
import ast
from pathlib import Path

from .x_syntax import XError
from .rt_state import Returned, Instance, Cell, Frame
from .x_type_terms import TypeValue, FunctionValue

PROGRAMS = {}
CONTRACTS = {
    "Req_CheckProgram_RT": ("Run checked packages: dependency initialization precedes ordered effects.",
                            "All static obligations passed; formal-check programs never enter runtime."),
    "Req_IsVar_RT": ("Initialize a reached variable once in this declaration execution.",
                    "Checked type/default policy and a fresh local or uninitialized global cell."),
    "Req_Initialize_RT": ("Evaluate the initializer, then store its result.",
                         "Declared type and initializer compatibility were checked."),
    "Req_Reference_RT": ("Read an established access plan. Never rerun an initializer.",
                        "The referenced storage must already be initialized."),
    "Req_Item_RT": ("Visit explicit ordered items, not source-file line order.",
                   "Container positions were checked; package variables have already initialized."),
    "Req_Apply_RT": ("Evaluate the receiver once, then arguments, then dispatch the checked call.",
                    "Checked callable contract and argument types; each call uses current state."),
    "Req_Print_RT": ("Evaluate an argument, format its value, append one output line.",
                    "The print statement is reached in the current execution path."),
    "Req_Assign_RT": ("Evaluate the right side before locating and updating writable storage.",
                     "Writability, const rules and compatibility were checked."),
    "Req_If_RT": ("Evaluate the condition and execute only its selected branch.",
                 "A checked Boolean condition and checked branches."),
    "Req_While_RT": ("Reevaluate the condition and execute the body repeatedly.",
                    "Checked Boolean condition; the visit budget bounds nontermination."),
    "Req_Return_RT": ("Evaluate the result and transfer control to the active invocation.",
                     "The enclosing function result contract was checked."),
    "Req_Constructor_RT": ("Allocate the constructor's receiver with uninitialized field cells.",
                          "A checked owning introduction rule; ordered body initialization follows."),
}
NO_ACTION = {
    "Req_Context": "Opaque graph containment and source name visibility are fixed at build time; a container is not a runtime frame or action.",
    "Req_DeclaredType": "A checked type contract supplies runtime metadata; it has no independent runtime effect.",
    "Req_IsFunction": "A function declaration does not execute its body. Req_Invoke_RT runs it when called.",
    "Req_Check": "Formal checking suppresses program runtime; it never runs an RT handler.",
    "Req_Program": "Program structure is consumed by Req_CheckProgram_RT.",
    "Req_Unit": "Unit metadata groups packages; it does not load source or execute by itself.",
    "Req_IsPackage": "Package metadata is consumed by program scheduling and Req_Item_RT.",
    "Req_IsBlock": "Block descriptions are entered through Req_Body_RT.",
}
ASSOCIATED = {
    "Req_IsFunction": ("Req_Invoke_RT",),
    "Req_IsBlock": ("Req_Body_RT",),
    "Req_Program": ("Req_CheckProgram_RT",),
    "Req_IsVar": ("Req_IsVar_RT", "Req_ReadVar_RT"),
    "Req_BuiltinType": ("Req_TypeValue_RT",),
    "Req_Sort": ("Req_TypeValue_RT",),
    "Req_FunctionType": ("Req_TypeValue_RT",),
    "Req_DependentFunctionType": ("Req_TypeValue_RT",),
    "Req_TypeOnly": ("Req_TypeValue_RT",),
    "Req_LayoutType": ("Req_TypeValue_RT",),
    "Req_Reference": ("Req_Reference_RT", "Req_FunctionValue_RT", "Req_TypeValue_RT"),
}


def runtime_rule(name):
    def register(function):
        if name in PROGRAMS:
            raise RuntimeError(f"Duplicate runtime program {name}")
        PROGRAMS[name] = function
        return function
    return register


def summarize(value):
    if isinstance(value, Instance):
        return {"objectIdentity": id(value), "layout": value.layout, "semantic": value.semantic,
                "nil": value.nil}
    if isinstance(value, Cell):
        return {"initialized": value.initialized, "value": summarize(value.value)}
    if isinstance(value, Frame):
        return {"scope": value.scope}
    if isinstance(value, (TypeValue, FunctionValue)):
        return type(value).__name__
    if isinstance(value, (tuple, list)):
        return [summarize(item) for item in value[:8]]
    if value is None or type(value) in (str, int, float, bool):
        if isinstance(value, str):
            return value[:250]
        if type(value) is int and value.bit_length() > 512:
            return f"<integer: {value.bit_length()} bits>"
        return value
    return type(value).__name__


class RuntimeDispatch:
    def setup_dispatch(self):
        self.rt_events = []
        self.rt_stack = []
        self.rt_omitted = 0

    def __getattr__(self, name):
        target = self.aliases.get(name)
        if target is None:
            raise AttributeError(name)
        return partial(self.dispatch, target)

    def dispatch(self, name, *args, **kwargs):
        function = PROGRAMS.get(name)
        if function is None:
            raise XError(f"No runtime program registered for {name}", stage="runtime")
        if len(self.rt_events) >= 5000:
            self.rt_omitted += 1
            return function(self, *args, **kwargs)
        parent = self.rt_stack[-1] if self.rt_stack else None
        node = args[0] if args and isinstance(args[0], str) and args[0] in self.c.m.definitions else None
        event = {"id": len(self.rt_events), "rule": name, "node": node, "phase": "runtime",
                 "inputs": summarize(args), "options": {key: summarize(value) for key, value in kwargs.items()},
                 "status": "running", "children": [],
                 "parent": parent["id"] if parent else None, "outputCountBefore": len(self.output)}
        self.rt_events.append(event)
        if parent is not None:
            parent["children"].append(event["id"])
        self.rt_stack.append(event)
        try:
            value = function(self, *args, **kwargs)
        except Returned as signal:
            event.update(status="return-control", result=summarize(signal.value))
            raise
        except XError as error:
            event.update(status="failed", error=error.as_dict())
            raise
        except RecursionError:
            event.update(status="failed", error={"stage": "limit", "message": "Host runtime nesting limit exceeded"})
            raise
        else:
            event.update(status="completed", result=summarize(value))
            return value
        finally:
            event["outputCountAfter"] = len(self.output)
            self.rt_stack.pop()


def catalog():
    from .x_runtime import Runtime
    entries = []
    for name, function in PROGRAMS.items():
        source, line = inspect.getsourcelines(function)
        calls = set()
        for node in ast.walk(ast.parse("".join(source))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if isinstance(node.func.value, ast.Name) and node.func.value.id == "self":
                    if node.func.attr == "dispatch" and node.args and isinstance(node.args[0], ast.Constant):
                        calls.add(node.args[0].value)
                    elif node.func.attr in Runtime.aliases:
                        calls.add(Runtime.aliases[node.func.attr])
        meaning, prerequisite = CONTRACTS.get(name, (
            "Shared runtime operation; inspect its actual implementation and registered subcalls.",
            "Invoked by a checked runtime parent with the required frame/state."))
        entries.append({"name": name, "source": "".join(source), "line": line,
                        "file": "bridges_layers/" + Path(inspect.getsourcefile(function)).name,
                        "physicalLines": len(source), "calls": sorted(calls),
                        "meaning": meaning, "prerequisites": prerequisite,
                        "memoized": False})
    return entries


def for_checking_rule(name, entries):
    associated = ASSOCIATED.get(name, (name + "_RT",))
    handlers = [entry for entry in entries if entry["name"] in associated]
    return {
        "handlers": handlers,
        "mode": "metadata" if name in NO_ACTION else "runtime" if handlers else "checking-only",
        "explanation": NO_ACTION.get(name, "Runs only when reached; runtime calls are not memoized."
                                    if handlers else "No independent runtime action. Its checked facts or policies are consumed by runtime programs."),
    }
