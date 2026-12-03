import json
import subprocess
import sys
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path

from node import GraphSnapshot

from . import BridgesError, Status, evaluate, parse
from . import integers
from .language import MAX_DEPTH, MAX_SOURCE, tokenize


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = Path(__file__).with_name("example.bridge")


class DescriptionTests(unittest.TestCase):
    def test_graph_uses_existing_node_foundation_and_preserves_shared_arguments(self):
        program = parse("node x;Req_Nat(x);z=x+x;")
        self.assertIsInstance(program.graph, GraphSnapshot)
        operation = next(node for node, info in program.descriptions.items() if info.kind == "Operation")
        info = program.descriptions[operation]
        self.assertIs(info.arguments[0], program.symbols["x"])
        self.assertIs(info.arguments[0], info.arguments[1])
        self.assertEqual(info.argument_slots[0], info.argument_slots[1])
        self.assertEqual(program.expression("z"), "(x + x)")
        before = program.export_graph()
        self.assertEqual(evaluate(program, {"x": 7}).values["z"], 14)
        self.assertEqual(program.export_graph(), before)
        self.assertEqual(evaluate(program, {"x": 8}).values["z"], 16)
        self.assertEqual(program.export_graph(), before)

    def test_all_physical_slots_are_unique_bound_and_point_backward(self):
        program = parse(EXAMPLE.read_text())
        graph = program.export_graph()
        nodes = {node["id"]: node for node in graph["nodes"]}
        reached, pending = set(), [graph["final"]]
        while pending:
            number = pending.pop()
            if number in reached:
                continue
            reached.add(number)
            pending.extend(nodes[number]["outputs"])
        self.assertEqual(reached, set(nodes))
        for node in nodes.values():
            self.assertEqual(len(node["outputs"]), len(set(node["outputs"])))
            for target in node["outputs"]:
                self.assertIsNotNone(target)
                self.assertLess(nodes[target]["position"], node["position"])
            for argument, slot in zip(node["arguments"], node["argumentSlots"]):
                self.assertEqual(node["outputs"][slot], argument)

    def test_equal_source_occurrences_remain_fresh(self):
        program = parse("a=1;b=1;")
        integers = [node for node, info in program.descriptions.items() if info.kind == "Integer"]
        self.assertEqual(len(integers), 2)
        self.assertIsNot(integers[0], integers[1])
        self.assertIsNot(program.symbols["a"], program.symbols["b"])

    def test_descriptions_and_results_are_immutable(self):
        program = parse("node x;y=x+1;")
        with self.assertRaises(TypeError):
            program.symbols["x"] = program.final
        result = evaluate(program, {"x": 3})
        with self.assertRaises(TypeError):
            result.values["x"] = 7
        with self.assertRaises(FrozenInstanceError):
            result.context = "other"

    def test_expression_display_retains_named_dependencies_without_exponential_expansion(self):
        source = "node x;" + "".join(
            f"z{i}={previous}+{previous};" for i in range(50)
            for previous in ("x" if i == 0 else f"z{i-1}",)
        )
        program = parse(source)
        self.assertEqual(program.expression("z49"), "(z48 + z48)")
        self.assertEqual(evaluate(program, {"x": 1}).values["z49"], 2**50)

    def test_root_context_and_empty_program_are_complete_graphs(self):
        program = parse("")
        result = evaluate(program)
        self.assertEqual(result.status, Status.SATISFIED)
        self.assertEqual(result.values, {})
        self.assertEqual(result.requirements, ())
        self.assertEqual(set(program.contexts), {""})

    def test_comments_and_source_locations(self):
        program = parse("// input\nnode x;\nReq_BiggerThan(x,5); // condition\nz=x+x;")
        req = program.descriptions[program.requirements[0]]
        self.assertEqual((req.line, req.column), (3, 1))
        self.assertEqual(evaluate(program, {"x": 7}).values["z"], 14)

    def test_reassignment_duplicates_and_forward_references_are_rejected(self):
        for source in ("node x;node x;", "node x;x=1;", "z=1;z=2;",
                       "z=x+1;node x;", "z=z+1;", "ctx gg{}ctx gg{}",
                       "node gg;ctx gg{}", "ctx gg{}node gg;"):
            with self.subTest(source=source):
                with self.assertRaises(BridgesError) as caught:
                    parse(source)
                self.assertEqual(caught.exception.stage, "binding")

    def test_unknown_requirements_and_bad_arity_are_not_ignored(self):
        for source in ("node x;Req_Magic(x);", "node x;Req_Nat();",
                       "node x;Req_Nat(x,1);", "node x;Req_Equal(x);"):
            with self.subTest(source=source):
                with self.assertRaises(BridgesError) as caught:
                    parse(source)
                self.assertEqual(caught.exception.stage, "schema")

    def test_syntax_errors_are_explicit_and_never_execute_host_code(self):
        for source in ("node x", "node x=1;", "ctx gg{node x;", "}",
                       "node x;z=x**2;", 'node x;z="hello";',
                       "__import__('os');"):
            with self.subTest(source=source):
                with self.assertRaises(BridgesError):
                    parse(source)
        with self.assertRaises(BridgesError) as caught:
            parse("node x;\nReq_Nat(@);")
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 9))

    def test_input_and_nesting_limits(self):
        for source in (" " * (MAX_SOURCE + 1), "x=" + "1" * 1025 + ";",
                       "x=" + "(" * (MAX_DEPTH + 1) + "1" + ")" * (MAX_DEPTH + 1) + ";"):
            with self.subTest(prefix=source[:25]):
                with self.assertRaises(BridgesError) as caught:
                    parse(source)
                self.assertEqual(caught.exception.stage, "limit")
        with self.assertRaises(BridgesError):
            tokenize(None)


class RealizationTests(unittest.TestCase):
    def test_example_accepts_7_and_reports_failed_requirements_for_3(self):
        program = parse(EXAMPLE.read_text())
        good = evaluate(program, {"x": 7})
        self.assertEqual(good.status, Status.SATISFIED)
        self.assertEqual(dict(good.values), {"x": 7, "z": 14})
        bad = evaluate(program, {"x": 3})
        self.assertEqual(bad.status, Status.VIOLATED)
        self.assertEqual(bad.values["z"], 6)
        self.assertEqual([result.status for result in bad.requirements],
                         [Status.SATISFIED, Status.VIOLATED, Status.VIOLATED])
        self.assertEqual(good.values["x"], 7)

    def test_symbolic_values_stay_unresolved_and_no_witness_is_invented(self):
        program = parse("node x;Req_Nat(x);Req_BiggerThan(x,5);z=x+x;")
        result = evaluate(program)
        self.assertEqual(result.status, Status.UNRESOLVED)
        self.assertEqual(dict(result.values), {"x": None, "z": None})
        self.assertEqual(result.missing["z"], ("x",))
        self.assertTrue(all(req.status is Status.UNRESOLVED for req in result.requirements))
        self.assertEqual(program.expression("z"), "(x + x)")

    def test_requirements_do_not_assign_even_an_equality(self):
        result = evaluate(parse("node x;Req_Equal(x,3);z=x+1;"))
        self.assertEqual(result.status, Status.UNRESOLVED)
        self.assertIsNone(result.values["x"])
        self.assertIsNone(result.values["z"])

    def test_negative_integer_is_valid_data_but_violates_nat(self):
        result = evaluate(parse("node x;Req_Int(x);Req_Nat(x);"), {"x": -1})
        self.assertEqual(result.status, Status.VIOLATED)
        self.assertEqual(result.requirements[0].status, Status.SATISFIED)
        self.assertEqual(result.requirements[1].status, Status.VIOLATED)

    def test_non_integer_binding_is_invalid_input_not_a_false_inequality(self):
        program = parse("node x;Req_Nat(x);Req_BiggerThan(x,5);z=x+x;")
        for value in (True, 7.0, "7", None, [], {}):
            with self.subTest(value=value):
                result = evaluate(program, {"x": value})
                self.assertEqual(result.status, Status.INVALID_INPUT)
                self.assertTrue(all(req.status is Status.INVALID_INPUT for req in result.requirements))
                self.assertIn("Expected an integer", result.errors["x"])
                self.assertIn("z", result.errors)

    def test_integer_arithmetic_precedence_and_truncating_division(self):
        result = evaluate(parse("a=1+2*3;b=(1+2)*3;c=-7/3;d=7/-3;e=-7/-3;f=+5;g=8-3-1;"))
        self.assertEqual(dict(result.values), {"a": 7, "b": 9, "c": -2, "d": -2, "e": 2, "f": 5, "g": 4})

    def test_division_errors_are_not_reported_as_false(self):
        result = evaluate(parse("node x;z=x/0;Req_Equal(z,1);"), {"x": 7})
        self.assertEqual(result.status, Status.INVALID_INPUT)
        self.assertEqual(result.errors["z"], "Division by zero")
        self.assertEqual(result.requirements[0].status, Status.INVALID_INPUT)
        self.assertIsNone(result.requirements[0].arguments[0])

    def test_missing_bindings_do_not_hide_independent_errors(self):
        result = evaluate(parse("node x;z=x+(1/0);Req_Nat(z);"))
        self.assertEqual(result.status, Status.INVALID_INPUT)
        self.assertEqual(result.requirements[0].missing, ("x",))
        self.assertEqual(result.requirements[0].error, "Division by zero")

    def test_contradictory_requirements_are_not_solved_or_accepted(self):
        program = parse("node x;Req_BiggerThan(x,0);Req_LessThan(x,0);")
        self.assertEqual(evaluate(program).status, Status.UNRESOLVED)
        for value in (-1, 0, 1):
            self.assertEqual(evaluate(program, {"x": value}).status, Status.VIOLATED)

    def test_binding_mapping_is_copied_and_results_never_reinterpret_old_values(self):
        program = parse("node x;z=x+x;")
        supplied = {"x": 7}
        first = evaluate(program, supplied)
        supplied["x"] = 9
        self.assertEqual(first.values["z"], 14)
        self.assertEqual(evaluate(program, supplied).values["z"], 18)

    def test_unknown_and_computed_bindings_are_rejected(self):
        program = parse("node x;z=x+x;")
        for bindings in ({"missing": 3}, {"z": 14}, {7: 3}, []):
            with self.subTest(bindings=bindings):
                with self.assertRaises(BridgesError) as caught:
                    evaluate(program, bindings)
                self.assertEqual(caught.exception.stage, "input")

    def test_numeric_work_budget_is_an_error_not_constraint_false(self):
        program = parse("node x;z=x*x;Req_Nat(z);")
        with self.assertRaises(BridgesError) as caught:
            evaluate(program, {"x": 1 << (integers.MAX_BITS - 1)})
        self.assertEqual(caught.exception.stage, "limit")

    def test_result_export_is_json_and_retains_requirement_provenance(self):
        program = parse(EXAMPLE.read_text())
        report = evaluate(program, {"x": 7}).as_dict()
        self.assertEqual(json.loads(json.dumps(report))["values"], {"x": 7, "z": 14})
        self.assertEqual(report["requirements"][0]["node"], program.requirements[0].number)


class ContextTests(unittest.TestCase):
    def test_context_input_is_fixed_per_realization_and_uses_parent_requirements(self):
        program = parse(EXAMPLE.read_text())
        first = evaluate(program, {"x": 7, "gg.y": 8}, context="gg")
        self.assertEqual(first.status, Status.SATISFIED)
        self.assertEqual(first.values["gg.total"], 22)
        second = evaluate(program, {"x": 7, "gg.y": 9}, context="gg")
        self.assertEqual(second.values["gg.total"], 23)
        self.assertEqual(first.values["gg.total"], 22)
        missing = evaluate(program, {"x": 7}, context="gg")
        self.assertEqual(missing.status, Status.UNRESOLVED)
        self.assertEqual(missing.missing["gg.total"], ("gg.y",))
        structural = next(req for req in missing.requirements if req.name == "Req_IsParam")
        self.assertEqual(structural.status, Status.SATISFIED)
        self.assertEqual(structural.arguments, ("gg.y", "gg"))

    def test_sibling_contexts_do_not_leak_requirements_or_values(self):
        program = parse("node x;ctx a{Req_Nat(x);node y;}ctx b{Req_Equal(x,0);node y;}")
        result = evaluate(program, {"x": 7, "a.y": 1}, context="a")
        self.assertEqual(result.status, Status.SATISFIED)
        self.assertNotIn("b.y", result.values)
        self.assertEqual(len(result.requirements), 1)
        self.assertEqual(result.requirements[0].name, "Req_Nat")
        with self.assertRaises(BridgesError):
            evaluate(program, {"b.y": 1}, context="a")

    def test_nested_contexts_inherit_fixed_inputs_and_allow_lexical_shadowing(self):
        program = parse("""
            node x;Req_BiggerThan(x,0);
            ctx gg {
                node x;Req_IsParam(x,gg);Req_BiggerThan(x,5);
                ctx inner {node y;Req_IsParam(y,inner);z=x+y;}
            }
        """)
        result = evaluate(program, {"x": 1, "gg.x": 7, "gg.inner.y": 2}, context="gg.inner")
        self.assertEqual(result.status, Status.SATISFIED)
        self.assertEqual(result.values["gg.inner.z"], 9)

    def test_out_of_scope_inner_elements_cannot_be_referenced(self):
        for source in ("ctx gg{node y;}z=gg.y+1;",
                       "ctx a{node x;}ctx b{z=a.x+1;}"):
            with self.assertRaises(BridgesError) as caught:
                parse(source)
            self.assertEqual(caught.exception.stage, "binding")

    def test_parameter_role_cannot_be_added_to_a_computed_value_or_another_context(self):
        for source in ("ctx gg{y=1;Req_IsParam(y,gg);}",
                       "ctx a{}ctx b{node y;Req_IsParam(y,a);}",
                       "ctx gg{node y;Req_IsParam(y,missing);}"):
            with self.subTest(source=source):
                with self.assertRaises(BridgesError):
                    parse(source)

    def test_context_and_binding_names_are_explicit(self):
        program = parse("ctx gg{node y;Req_Nat(y);}")
        for bindings, context in (({}, "missing"), ({"gg.y": 3}, ""), ({"y": 3}, "gg")):
            with self.assertRaises(BridgesError):
                evaluate(program, bindings, context=context)


class IntegerSubsystemTests(unittest.TestCase):
    def test_subsystem_is_usable_without_graph_or_language(self):
        self.assertEqual(integers.compute("+", (3, 4)), 7)
        self.assertTrue(integers.check("Req_Equal", (7, 7)))
        self.assertFalse(integers.check("Req_BiggerThan", (3, 5)))
        with self.assertRaises(integers.IntegerInputError):
            integers.compute("/", (1, 0))
        with self.assertRaises(integers.IntegerInputError):
            integers.check("Req_Nat", (True,))
        with self.assertRaises(integers.IntegerInputError):
            integers.check("Req_Unknown", (1,))


class CommandTests(unittest.TestCase):
    def command(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "bridges", str(EXAMPLE), *args],
            cwd=ROOT, capture_output=True, text=True, timeout=10,
        )

    def test_cli_examples_graph_and_exit_statuses(self):
        valid = self.command("--bind", "x=7", "--graph")
        self.assertEqual(valid.returncode, 0, valid.stderr)
        result = json.loads(valid.stdout)
        self.assertEqual(result["status"], "Satisfied")
        self.assertEqual(result["values"]["z"], 14)
        self.assertEqual(result["expressions"]["z"], "(x + x)")
        self.assertIn("graph", result)
        invalid = self.command("--bind", "x=3")
        self.assertEqual(invalid.returncode, 1)
        self.assertEqual(json.loads(invalid.stdout)["status"], "Violated")
        symbolic = self.command()
        self.assertEqual(symbolic.returncode, 1)
        self.assertEqual(json.loads(symbolic.stdout)["status"], "Unresolved")
        context = self.command("--bind", "x=7", "--bind", "gg.y=8", "--context", "gg")
        self.assertEqual(context.returncode, 0, context.stderr)
        self.assertEqual(json.loads(context.stdout)["values"]["gg.total"], 22)

    def test_cli_bad_bindings_are_explicit_errors(self):
        for args in (("--bind", "x=3.0"), ("--bind", "x=3", "--bind", "x=4"),
                     ("--bind", "missing=3"), ("--bind", "x=1_000")):
            result = self.command(*args)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertIn("input at", result.stderr)


if __name__ == "__main__":
    unittest.main()
