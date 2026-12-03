import ast
from pathlib import Path
import unittest
from unittest.mock import patch

from .executor import execute
from .independent import program_catalog
from .rt_registry import PROGRAMS
from .semantic_x import translate

EXAMPLE = Path(__file__).with_name("direct_example.x").read_text()


def run(source):
    return execute(translate(source)["text"])


class RuntimeProgramsTests(unittest.TestCase):
    def test_print_code_is_actually_dispatched_not_just_displayed(self):
        original = PROGRAMS["Req_Print_RT"]
        calls = []

        def observed(runtime, node, frame):
            calls.append(node)
            return original(runtime, node, frame)

        with patch.dict(PROGRAMS, {"Req_Print_RT": observed}):
            result = execute(EXAMPLE)
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["summary"]["output"], ["15"])

    def test_initialization_and_print_have_actual_nested_runtime_calls(self):
        result = execute(EXAMPLE)
        trace = result["runtimeTrace"]
        initialize = next(event for event in trace if event["rule"] == "Req_Initialize_RT")
        self.assertIn("Req_Value_RT", [trace[index]["rule"] for index in initialize["children"]])
        self.assertIn("Req_StoreInitial_RT", [trace[index]["rule"] for index in initialize["children"]])
        printed = next(event for event in trace if event["rule"] == "Req_Print_RT")
        self.assertEqual(printed["outputCountBefore"], 0)
        self.assertEqual(printed["outputCountAfter"], 1)
        self.assertLess(initialize["id"], printed["id"])
        self.assertTrue(any(event["rule"] == "Req_Operation_RT" for event in trace))

    def test_variable_reads_do_not_reinitialize_storage(self):
        result = run("package main {Int x=0;x=x+1;print(x);print(x);}")
        self.assertEqual(result["summary"]["output"], ["1", "1"])
        self.assertEqual(len([event for event in result["runtimeTrace"]
                              if event["rule"] == "Req_Initialize_RT"]), 1)
        self.assertGreaterEqual(len([event for event in result["runtimeTrace"]
                                     if event["rule"] == "Req_Reference_RT"]), 3)

    def test_loop_runs_same_handler_node_repeatedly_with_new_state(self):
        result = run("package main {Int x=0;while(x<3){print(x);x=x+1;}}")
        self.assertEqual(result["summary"]["output"], ["0", "1", "2"])
        prints = [event for event in result["runtimeTrace"] if event["rule"] == "Req_Print_RT"]
        self.assertEqual(len(prints), 3)
        self.assertEqual(len({event["node"] for event in prints}), 1)
        self.assertEqual([event["outputCountBefore"] for event in prints], [0, 1, 2])

    def test_unselected_branch_and_short_circuit_have_no_execution(self):
        result = run("package main {if(false){print(999);}else{print(3);}print(false&&(1/0==0));}")
        self.assertEqual(result["summary"]["output"], ["3", "false"])
        self.assertEqual(len([event for event in result["runtimeTrace"]
                              if event["rule"] == "Req_Print_RT"]), 2)
        self.assertFalse(any(event["status"] == "failed" for event in result["runtimeTrace"]))

    def test_return_is_control_transfer_not_a_failure(self):
        result = run("package main {class F {}static func F.f(Int x) Int {return x+1;}print(F.f(3));}")
        self.assertEqual(result["summary"]["output"], ["4"])
        returns = [event for event in result["runtimeTrace"] if event["rule"] == "Req_Return_RT"]
        self.assertEqual(returns[0]["status"], "return-control")
        invokes = [event for event in result["runtimeTrace"] if event["rule"] == "Req_Invoke_RT"]
        self.assertEqual(invokes[0]["status"], "completed")
        self.assertFalse(any(event["status"] == "failed" for event in result["runtimeTrace"]))

    def test_constructors_fields_and_case_use_actual_registered_programs(self):
        result = run("""package main {class Box {Int n;}
constructor func Box(Int n) Box {this.n=n;}
Box b=Box(3);match b {case Box value {print(value.n);}}}""")
        self.assertTrue(result["accepted"], result["error"])
        rules = {event["rule"] for event in result["runtimeTrace"]}
        self.assertTrue({"Req_Constructor_RT", "Req_Case_RT", "Req_Assign_RT"} <= rules)
        record = run("package main {class Box {Int n;}Box b=Box{n:3};print(b.n);}")
        self.assertTrue(any(event["rule"] == "Req_InitializerField_RT" for event in record["runtimeTrace"]))

    def test_no_runtime_on_static_rejection_check_only_or_formal_checks(self):
        examples = [
            (EXAMPLE, True),
            (EXAMPLE.replace('Req_BuiltinType(Int, "Int");', 'Req_BuiltinType(Int, "Bool");'), False),
            (translate("package main {Int x=3;check x:Int;print(999);}")["text"], False),
        ]
        for text, check_only in examples:
            result = execute(text, check_only=check_only)
            self.assertEqual(result["runtimeTrace"], [])
            self.assertEqual(result["execution"]["status"], "not-run")

    def test_runtime_failure_retains_the_actual_failed_handler_path(self):
        result = run("package main {print(1/0);}")
        self.assertFalse(result["accepted"])
        self.assertTrue(result["staticAccepted"])
        failed = [event for event in result["runtimeTrace"] if event["status"] == "failed"]
        self.assertTrue(any(event["rule"] == "Req_Operation_RT" for event in failed))
        self.assertTrue(any(event["rule"] == "Req_Print_RT" for event in failed))
        self.assertNotIn("output", result["summary"])

    def test_trace_is_bounded_without_truncating_the_execution(self):
        result = run("package main {Int n=0;while(n<500){n=n+1;}print(n);}")
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["500"])
        self.assertEqual(len(result["runtimeTrace"]), 5000)
        self.assertGreater(result["runtimeTraceOmitted"], 0)
        self.assertFalse(result["runtimeTraceComplete"])

    def test_trace_is_an_actual_tree_not_memoized_checking_evidence(self):
        trace = execute(EXAMPLE)["runtimeTrace"]
        self.assertEqual(trace[0]["rule"], "Req_CheckProgram_RT")
        for event in trace:
            self.assertNotEqual(event["status"], "running")
            for child in event["children"]:
                self.assertEqual(trace[child]["parent"], event["id"])
                self.assertGreater(child, event["id"])

    def test_catalog_pairs_checking_code_with_registered_execution_code(self):
        catalog = program_catalog()
        for name in ("Req_Print", "Req_Apply", "Req_Operation", "Req_Initialize", "Req_Constructor"):
            rule = next(rule for rule in catalog["rules"] if rule["name"] == name)
            handler = next(handler for handler in rule["runtime"]["handlers"] if handler["name"] == name + "_RT")
            self.assertIn(name + "_RT", PROGRAMS)
            self.assertIn("@runtime_rule", handler["source"])
            self.assertIn("rt_programs.py", handler["file"])
            self.assertFalse(handler["memoized"])
        declared_type = next(rule for rule in catalog["rules"] if rule["name"] == "Req_DeclaredType")
        self.assertEqual(declared_type["runtime"]["handlers"], [])
        self.assertIn("no independent runtime effect", declared_type["runtime"]["explanation"])
        function = next(rule for rule in catalog["rules"] if rule["name"] == "Req_IsFunction")
        self.assertEqual(function["runtime"]["mode"], "metadata")
        self.assertEqual(function["runtime"]["handlers"][0]["name"], "Req_Invoke_RT")

    def test_all_declared_runtime_subcalls_are_registered(self):
        for program in program_catalog()["runtimePrograms"]:
            self.assertTrue(set(program["calls"]) <= set(PROGRAMS), program["name"])
        programs = {entry["name"]: entry for entry in program_catalog()["runtimePrograms"]}
        self.assertIn("Req_Value_RT", programs["Req_Print_RT"]["calls"])
        self.assertIn("Req_StoreInitial_RT", programs["Req_Initialize_RT"]["calls"])
        self.assertIn("self.dispatch('Req_Value_RT'", programs["Req_Print_RT"]["source"])

    def test_registered_source_and_function_names_match_the_runtime_vocabulary(self):
        for name, function in PROGRAMS.items():
            self.assertEqual(function.__name__, name)
        for program in program_catalog()["runtimePrograms"]:
            self.assertIn("def " + program["name"] + "(", program["source"])

    def test_runtime_class_contains_no_hidden_execution_method_bodies(self):
        tree = ast.parse(Path(__file__).with_name("x_runtime.py").read_text())
        runtime = next(node for node in tree.body if isinstance(node, ast.ClassDef))
        methods = [node.name for node in runtime.body if isinstance(node, ast.FunctionDef)]
        self.assertEqual(methods, ["__init__"])


if __name__ == "__main__":
    unittest.main()
