import json
import re
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from nod.language import LanguageError, run_source
from nod.runtime import World

from .converter import compile_req, to_req
from .kernel import compiled_standard_program, execute_req
from .test_converter import COUNTER


ROOT = Path(__file__).resolve().parents[2]


class DirectExecutionTests(unittest.TestCase):
    def execute(self, source, sources=None):
        return execute_req(to_req(source, sources))

    def assert_matches(self, source, sources=None):
        expected = run_source(source, sources)
        actual = self.execute(source, sources)
        for key in ("output", "variables", "objects"):
            self.assertEqual(actual[key], expected[key], key)
        return actual

    def test_exact_counter_assignment_uses_bound_paths_not_name_nodes(self):
        req = to_req(COUNTER)
        self.assertIn("Req_Assign(global.program.Counter.value,global.program._g1.parameters.value);", req)
        self.assertNotIn("Req_NameReference", req)
        self.assertNotIn("Req_SetTarget", req)
        self.assertNotIn("Req_SetValue", req)
        self.assertEqual(execute_req(req)["output"], ["5", "5", "true"])

    def test_receiver_fields_and_invocation_parameters_are_not_shared(self):
        source = """package main{
class Counter{Int value;}
constructor func Counter(Int value) Counter{this.value=value;}
func Counter.add(Int amount) Int{this.value=this.value+amount;return this.value;}
Counter a=Counter(3);Counter b=Counter(10);Counter alias=a;
print(a.add(2));print(b.value);print(b.add(7));print(a.value);
print(alias.add(1));print(a.value);print(alias==a);print(a==b);
}"""
        result = self.assert_matches(source)
        self.assertEqual(result["output"], ["5", "10", "17", "5", "6", "6", "true", "false"])

    def test_self_assignment_uses_distinct_reference_slots(self):
        source = "package main{Int x=3;x=x;print(x);}"
        req = to_req(source)
        self.assertIn("ref(", req)
        self.assertEqual(execute_req(req)["output"], ["3"])

    def test_repeated_arguments_keep_order_and_occurrence_identity(self):
        source = """package main{
class F{} static func F.sub(Int x,Int y) Int{return x-y;}
Int x=7;print(F.sub(x,x));print(F.sub(9,x));
}"""
        self.assertEqual(self.assert_matches(source)["output"], ["0", "2"])

    def test_local_and_parameter_shadowing_selects_the_bound_location(self):
        source = """package main{
Int value=100;
class C{Int value;}
constructor func C(Int value) C{this.value=value;}
func C.set(Int value) Int{
if(true){Int value=9;this.value=value;}
this.value=this.value+value;return this.value;
}
C c=C(1);print(c.set(3));print(value);
}"""
        self.assertEqual(self.assert_matches(source)["output"], ["12", "100"])

    def test_full_single_file_examples_execute_without_source_round_trips(self):
        for path in sorted((ROOT / "nod").glob("*example.nod")):
            with self.subTest(path=path.name):
                self.assert_matches(path.read_text())

    def test_multi_file_examples_preserve_observable_initialization(self):
        for path in sorted((ROOT / "nod").glob("*example.json")):
            with self.subTest(path=path.name):
                payload = json.loads(path.read_text())
                actual = self.assert_matches(payload["source"], payload["sources"])
                expected = run_source(payload["source"], payload["sources"])
                self.assertEqual(
                    [(row["file"], row["package"], row["name"]) for row in actual["initializationOrder"]],
                    [(row["file"], row["package"], row["name"]) for row in expected["initializationOrder"]],
                )

    def test_execution_never_calls_nod_parser_or_inverse_emitter_even_for_libraries_and_proofs(self):
        source = (ROOT / "nod/nat_bound_example.nod").read_text()
        req = to_req(source)
        compiled_standard_program.cache_clear()
        def forbidden(*args, **kwargs):
            raise AssertionError("Nod source generation/parsing entered Req execution")
        with ExitStack() as stack:
            for name in (
                "nod.language.parse", "nod.language.make_parser", "nod.language.tokenize",
                "nod.runtime.parse", "AI.nod_lan.reductions.emit",
                "AI.nod_lan.reductions.source_parser", "AI.nod_lan.reductions.lower",
                "AI.nod_lan.converter.generate", "AI.nod_lan.converter.from_req",
                "AI.nod_lan.converter.round_trip",
            ):
                stack.enter_context(patch(name, forbidden))
            result = execute_req(req)
        self.assertIn("For every Nat", result["output"][0])

    def test_compilation_has_no_inverse_dependency(self):
        with patch("AI.nod_lan.converter.generate", side_effect=AssertionError("inverse called")), patch(
            "AI.nod_lan.reductions.emit", side_effect=AssertionError("emitter called")
        ), patch("AI.nod_lan.converter.round_trip", side_effect=AssertionError("round trip called")):
            result = compile_req(COUNTER)
        self.assertIn("Req_Assign", result["req"])
        self.assertNotIn("source", result)

    def test_foreign_parameter_reference_is_rejected(self):
        source = """package main{
class F{}
static func F.a(Int first) Int{return first;}
static func F.b(Int second) Int{return second;}
print(F.a(1));print(F.b(2));
}"""
        req = to_req(source)
        first = re.search(r"ref\(([^)]+\.parameters\.first)\)", req).group(1)
        second = re.search(r"ref\(([^)]+\.parameters\.second)\)", req).group(1)
        with self.assertRaisesRegex(LanguageError, "scope"):
            execute_req(req.replace(f"ref({second})", f"ref({first})"))

    def test_explicit_global_binding_is_not_rebound_to_same_named_parameter(self):
        source = """package main{
Int value=100;class F{}
static func F.get(Int value) Int{return value;}
print(F.get(3));
}"""
        req = to_req(source)
        parameter = re.search(r"ref\(([^)]+\.parameters\.value)\)", req).group(1)
        edited = req.replace(f"ref({parameter})", "ref(global.program.value)")
        self.assertEqual(execute_req(edited)["output"], ["100"])

    def test_class_field_cannot_be_used_as_static_singleton_storage(self):
        source = """package main{
class A{Int value;}constructor func A(Int value) A{this.value=value;}
class B{Int value;}constructor func B(Int value) B{this.value=value;}
A a=A(1);B b=B(2);print(a.value);print(b.value);
}"""
        req = to_req(source)
        bad = req.replace("Req_Assign(global.program.B.value,", "Req_Assign(global.program.A.value,")
        self.assertNotEqual(req, bad)
        with self.assertRaisesRegex(LanguageError, "receiver"):
            execute_req(bad)

    def test_kernel_type_const_and_proof_errors_have_no_success_shaped_result(self):
        for source in (
            "package main{Int x=true;print(x);}",
            "package main{const Int x=3;x=4;}",
            "package main{Define P:Prop;@@P p=nil;}",
        ):
            with self.subTest(source=source), self.assertRaises(LanguageError):
                self.execute(source)

    def test_public_package_alias_and_abstract_method_contracts(self):
        source = """package library{public TypeAlias I=Int;
public class abstract Display{public func text() String;}
public class C{} public func C.text() String{return "ok";}
}
package main{import library;I x=3;C c;Display d=c;print(x);print(d.text());}
"""
        self.assertEqual(self.assert_matches(source)["output"], ["3", "ok"])

    def test_check_commands_use_shared_checker_without_runtime_effects(self):
        result = self.execute('package main{class C{}check C:Type;print("never");}')
        self.assertEqual(len(result["theory"]["reports"]), 1)
        self.assertNotIn("never", result["output"])
        self.assertEqual(result["variables"], {})

    def test_warm_standard_cache_does_not_hide_source_drift(self):
        source = "package main{import sys.numbers;print(Numbers.toInt(Numbers.fromInt(1)));}"
        req = to_req(source)
        self.assertEqual(execute_req(req)["output"], ["1"])
        with patch("nod.standard.source", return_value="changed standard source"):
            with self.assertRaisesRegex(LanguageError, "stale"):
                execute_req(req)

    def test_compiled_program_entry_api_rejects_missing_entry(self):
        with self.assertRaises(LanguageError):
            World.from_programs({})

    def test_check_in_additional_file_does_not_bypass_entry_requirement(self):
        source = "package library{class C{}}"
        sources = {"checks.nod": "package library{check C:Type;}"}
        req = to_req(source, sources)
        with self.assertRaisesRegex(LanguageError, "main"):
            execute_req(req)
        self.assertEqual(len(execute_req(req, check_only=True)["theory"]["reports"]), 1)


if __name__ == "__main__":
    unittest.main()
