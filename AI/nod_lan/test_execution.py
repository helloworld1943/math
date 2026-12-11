import json
import re
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from nod.language import LanguageError, run_source

from .converter import compile_rel, to_rel
from .kernel import compiled_standard_program, execute_rel
from .semantic_graph import parse_rel
from .test_converter import COUNTER, MINIMAL


ROOT = Path(__file__).resolve().parents[2]


class ExecutionTests(unittest.TestCase):
    def assert_matches(self, source, sources=None):
        expected = run_source(source, sources)
        actual = execute_rel(to_rel(source, sources))
        for key in ("output", "variables", "objects"):
            self.assertEqual(actual[key], expected[key], key)
        return actual

    def test_exact_counter_operation_selects_shared_declarations(self):
        text = to_rel(COUNTER)
        graph = parse_rel(text)
        assignment = next(rel for rel in graph.relations if rel.name == "Core_Assign")
        self.assertEqual(assignment.arguments[1], "global.program.Counter.value")
        self.assertEqual(assignment.arguments[2], "global.program.create_Counter.params.value")
        self.assertFalse(any(path.startswith(assignment.arguments[0] + ".") for path in graph.entities))
        self.assertEqual(execute_rel(text)["output"], ["5", "5", "true"])

    def test_handwritten_class_annotations_execute_without_original_nod(self):
        result = execute_rel(MINIMAL)
        self.assertEqual(result["output"], [])
        self.assertIn("Counter", [row["name"] for row in result["classes"]])

    def test_handwritten_assignment_add_and_combined_effect(self):
        text = """import Core; global{
program <main @Core_Main>[
    x <binding @Core_Init @Core_Int>{
        node initial @Core_Init.value <literal @Core_Integer("3")>;
    }
    update <assignment @Core_Assign>{
        node target @Core_Assign.target;
        sum @Core_Assign.value <addition @Core_Add>{
            node left @Core_Add.left;
            node right @Core_Add.right <literal @Core_Integer("4")>;
            <read @Core_Reference>{
                global.program.update.sum.left @Core_Reference.expression;
                global.program.x @Core_Reference.declaration;
            }
        }
        <writeTarget @Core_Reference>{
            global.program.update.target @Core_Reference.expression;
            global.program.x @Core_Reference.declaration;
        }
    }
    node output <effect @Core_Print>;
    <readOutput @Core_Reference>{
        global.program.output @Core_Reference.expression;
        global.program.x @Core_Reference.declaration;
    }
]
}"""
        self.assertEqual(execute_rel(text)["output"], ["7"])

    def test_two_receivers_call_frames_aliases_are_distinct(self):
        source = """package main{
class Counter{Int value;}
constructor func Counter(Int value) Counter{this.value=value;}
func Counter.add(Int amount) Int{this.value=this.value+amount;return this.value;}
Counter a=Counter(3);Counter b=Counter(10);Counter alias=a;
print(a.add(2));print(b.value);print(b.add(7));print(a.value);
print(alias.add(1));print(a.value);print(alias==a);print(a==b);
}"""
        self.assertEqual(self.assert_matches(source)["output"], ["5", "10", "17", "5", "6", "6", "true", "false"])

    def test_self_assignment_and_repeated_arguments_keep_occurrence_identity(self):
        self.assertEqual(self.assert_matches("package main{Int x=3;x=x;print(x);}")["output"], ["3"])
        source = """package main{
class F{}static func F.sub(Int x,Int y) Int{return x-y;}
Int x=7;print(F.sub(x,x));print(F.sub(9,x));
}"""
        self.assertEqual(self.assert_matches(source)["output"], ["0", "2"])

    def test_shadowing_and_result_type_carriers_are_not_storage_bindings(self):
        source = """package main{
Int result=100;class F{}
static func F.get(Int value) Int{
if(true){Int value=9;print(value);}return value+result;
}
print(F.get(3));
}"""
        self.assertEqual(self.assert_matches(source)["output"], ["9", "103"])

    def test_compact_primitive_return_types_use_shared_checker(self):
        source = """package main{
class F{}
static func F.integer(Int x) Int{return x;}
static func F.boolean(Bool x) Bool{return x;}
static func F.decimal(Float x) Float{return x;}
static func F.text(String x) String{return x;}
print(F.integer(7));print(F.boolean(true));print(F.decimal(2.5));print(F.text("ok"));
}"""
        self.assertEqual(self.assert_matches(source)["output"], ["7", "true", "2.5", "ok"])

    def test_compact_return_types_reject_invalid_ambiguous_and_missing_payloads(self):
        text = to_rel("package main{class F{}static func F.get() Int{return 7;}print(F.get());}")
        for payload in ('""', '"Unknown"', '"Int;print(9)"'):
            with self.subTest(payload=payload), self.assertRaisesRegex(LanguageError, "primitive type"):
                execute_rel(text.replace('@Core_ReturnType("Int")', f"@Core_ReturnType({payload})"))
        with self.assertRaisesRegex(LanguageError, "payload"):
            execute_rel(text.replace('@Core_ReturnType("Int")', "@Core_ReturnType"))
        graph = parse_rel(text)
        callable = next(rel.arguments[0] for rel in graph.relations if rel.name == "Core_ReturnType")
        owner = graph.entities[callable].parent
        result = graph.declare(callable, "result")
        graph.add(callable, "Core_Int", result)
        graph.add(owner, "Core_Returns", callable, result)
        ambiguous = graph.render()
        with self.assertRaisesRegex(LanguageError, "one return description"):
            execute_rel(ambiguous)
        with self.assertRaises(LanguageError):
            execute_rel(text.replace('@Core_ReturnType("Int")', '@Core_ReturnType("Bool")'))

    def test_recursion_forward_types_and_default_nil_objects(self):
        source = """package main{
class A{B b;}class B{A a;}class F{}
static func F.factorial(Int n) Int{
if(n<1){return 1;}else{return n*F.factorial(n-1);}
}
A a;print(a.b.a==nil);print(F.factorial(5));
}"""
        self.assertEqual(self.assert_matches(source)["output"], ["true", "120"])

    def test_operators_short_circuit_numeric_and_string_behavior(self):
        expressions = ["1+2*3", "-7/3", "-7%3", "1==2", "1!=2", "1<2", "1<=2",
                       "2>1", "2>=1", "1-2", "3*4", "true&&false", "true||false",
                       "true&false", "true|false", "!false", "+3", "-3",
                       "false && (1/0==0)", "true || (1/0==0)", '\"a\"+\"b\"', "1e2+2.5"]
        source = "package main{" + "".join(f"print({expression});" for expression in expressions) + "}"
        self.assert_matches(source)

    def test_loops_else_blocks_and_mutation_keep_order(self):
        source = """package main{Int x=0;
while(x<3){if(x==1){print(9);}else{Int value=x;print(value);}x=x+1;}
require(x==3);print(x);}"""
        self.assertEqual(self.assert_matches(source)["output"], ["0", "9", "2", "3"])

    def test_all_shipped_single_file_examples_match_state_and_output(self):
        for path in sorted((ROOT / "nod").glob("*example.nod")):
            with self.subTest(path=path.name):
                source = path.read_text()
                text = to_rel(source)
                self.assertNotIn("Req_", text)
                self.assertNotRegex(text, r"\b_g\d+\b")
                self.assert_matches(source)
                graph = parse_rel(text)
                graph.decorate()
                self.assertEqual(execute_rel(graph.render(decorated=True))["output"], run_source(source)["output"])

    def test_shipped_multifile_examples_preserve_initialization(self):
        for path in sorted((ROOT / "nod").glob("*example.json")):
            with self.subTest(path=path.name):
                payload = json.loads(path.read_text())
                actual = self.assert_matches(payload["source"], payload["sources"])
                expected = run_source(payload["source"], payload["sources"])
                self.assertEqual(
                    [(row["file"], row["package"], row["name"]) for row in actual["initializationOrder"]],
                    [(row["file"], row["package"], row["name"]) for row in expected["initializationOrder"]],
                )

    def test_raw_rel_execution_never_enters_nod_source_frontend_or_compiler(self):
        text = to_rel((ROOT / "nod/nat_bound_example.nod").read_text())
        compiled_standard_program.cache_clear()
        def forbidden(*args, **kwargs):
            raise AssertionError("Nod source frontend entered Rel execution")
        with ExitStack() as stack:
            for name in (
                "nod.language.parse", "nod.language.make_parser", "nod.language.tokenize",
                "nod.runtime.parse", "AI.nod_lan.reductions.lower",
                "AI.nod_lan.reductions.source_parser", "AI.nod_lan.converter.to_rel",
            ):
                stack.enter_context(patch(name, forbidden))
            result = execute_rel(text)
        self.assertIn("For every Nat", result["output"][0])

    def test_foreign_parameter_reference_and_mismatched_receivers_are_rejected(self):
        source = """package main{
class F{}
static func F.a(Int first) Int{return first;}
static func F.b(Int second) Int{return second;}
print(F.a(1));print(F.b(2));
}"""
        text = to_rel(source)
        first = re.search(r"(global\.[\w.]+\.params\.first) @Core_Reference.declaration", text).group(1)
        second = re.search(r"(global\.[\w.]+\.params\.second) @Core_Reference.declaration", text).group(1)
        with self.assertRaisesRegex(LanguageError, "scope"):
            execute_rel(text.replace(second + " @Core_Reference.declaration", first + " @Core_Reference.declaration"))
        source = """package main{
class A{Int value;}constructor func A(Int value) A{this.value=value;}
class B{Int value;}constructor func B(Int value) B{this.value=value;}
A a=A(1);B b=B(2);print(a.value);print(b.value);
}"""
        text = to_rel(source)
        bad = text.replace("global.program.B.value @Core_Assign.target",
                           "global.program.A.value @Core_Assign.target")
        self.assertNotEqual(text, bad)
        with self.assertRaisesRegex(LanguageError, "receiver"):
            execute_rel(bad)

    def test_explicit_global_binding_is_not_rebound_by_a_parameter_name(self):
        source = """package main{
Int value=100;class F{}
static func F.get(Int value) Int{return value;}
print(F.get(3));}"""
        text = to_rel(source)
        target = re.search(r"(global\.[\w.]+\.params\.value) @Core_Reference.declaration", text).group(1)
        edited = text.replace(target + " @Core_Reference.declaration",
                              "global.program.value @Core_Reference.declaration")
        self.assertEqual(execute_rel(edited)["output"], ["100"])

    def test_repeated_effects_are_not_deduplicated(self):
        result = self.assert_matches("package main{print(1);print(1);print(2);}")
        self.assertEqual(result["output"], ["1", "1", "2"])

    def test_formal_check_has_no_runtime_effects(self):
        result = execute_rel(to_rel('package main{class C{}check C:Type;print("never");}'))
        self.assertEqual(len(result["theory"]["reports"]), 1)
        self.assertEqual(result["variables"], {})
        self.assertNotIn("never", result["output"])

    def test_full_checker_rejects_bad_types_consts_and_forged_evidence(self):
        for source in ("package main{Int x=true;}", "package main{const Int x=3;x=4;}",
                       "package main{Define P:Prop;@@P p=nil;}"):
            with self.subTest(source=source), self.assertRaises(LanguageError):
                compile_rel(source)

    def test_no_unknown_members_modifiers_or_literal_code_injection(self):
        cases = [
            "import Core; global{Counter@Core_Class{node unknown;}}",
            "import Core; global{node value@Core_Print;Core_Integer(\"3;print(4)\"|value);}",
            "import Core; global{node value@Core_Print;Core_Name(\"x);print(4)\"|value);}",
            "import Core; global{node value@Core_Int@Core_Procedure;}",
            "import Core; global{C@Core_Class@Core_Init{node value@Core_Init.value;Core_Integer(\"3\"|value);}}",
            "import Core; global{node value@Core_Print;Core_Integer(value);}",
        ]
        for source in cases:
            with self.subTest(source=source), self.assertRaises(LanguageError):
                execute_rel(source)

    def test_trusted_library_source_drift_is_an_explicit_error_even_with_warm_cache(self):
        text = to_rel("package main{import sys.numbers;print(Numbers.toInt(Numbers.fromInt(1)));}")
        self.assertEqual(execute_rel(text)["output"], ["1"])
        with patch("nod.standard.source", return_value="changed source"):
            with self.assertRaisesRegex(LanguageError, "stale"):
                execute_rel(text)

    def test_check_in_additional_file_does_not_bypass_entry_requirement(self):
        text = to_rel("package library{class C{}}", {"checks.nod": "package library{check C:Type;}"})
        with self.assertRaisesRegex(LanguageError, "main"):
            execute_rel(text)
        self.assertEqual(len(execute_rel(text, check_only=True)["theory"]["reports"]), 1)


if __name__ == "__main__":
    unittest.main()
