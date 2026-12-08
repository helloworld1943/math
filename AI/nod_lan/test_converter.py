import json
import re
import unittest
from pathlib import Path

from nod.language import LanguageError, run_source

from .converter import MAX_REQ, analyze_req, from_req, round_trip, source_set, to_req
from .reductions import BINARY, UNARY, grammar_coverage, lower
from .semantic_graph import OPERATORS, catalogue, field_patterns, parse_req


ROOT = Path(__file__).resolve().parents[2]
MINIMAL = """global{
    Counter{
        node value;
        Req_IsInt(value);
    }
    Req_IsClass(Counter);
}
"""
COUNTER = """package main {
class Counter {Int value;}
constructor func Counter(Int value) Counter {this.value=value;}
func Counter.add(Int amount) Int {this.value=this.value+amount;return this.value;}
Counter counter=Counter(3);
Counter alias=counter;
print(alias.add(2));print(counter.value);print(counter==alias);
}"""


class ConversionTests(unittest.TestCase):
    def test_exact_user_counter_shape_from_fragment_and_full_source(self):
        self.assertEqual(to_req("class Counter { Int value; }"), MINIMAL)
        self.assertEqual(to_req("package main {class Counter {Int value;}}"), MINIMAL)

    def test_handwritten_req_inverse_needs_no_tokens_or_source(self):
        files = from_req(MINIMAL)
        self.assertEqual(files["main.nod"], "package main {\nclass Counter{\nInt value;\n}\n}")
        self.assertEqual(run_source(files["main.nod"])["output"], [])

    def test_editing_semantic_constraint_changes_type(self):
        result = from_req(MINIMAL.replace("Req_IsInt", "Req_IsBool"))
        self.assertIn("Bool value;", result["main.nod"])
        self.assertNotIn("Int value;", result["main.nod"])

    def test_field_membership_and_other_rules_actually_execute(self):
        result = analyze_req(MINIMAL)
        self.assertTrue(any(fact["predicate"] == "Req_FieldOf" for fact in result["inferences"]))
        self.assertTrue(any(fact["predicate"] == "Req_IsScalarBinding" for fact in result["inferences"]))
        self.assertTrue(any(fact["predicate"] == "Req_IsTypeDeclaration" for fact in result["inferences"]))
        self.assertEqual(from_req(result["decorated"]), from_req(MINIMAL))

    def test_decorating_cannot_invent_class_or_literal_type(self):
        graph = parse_req('global{node x;Req_IntValue(x,"3");}')
        graph.decorate()
        names = {fact.predicate for fact in graph.facts}
        self.assertIn("Req_IsExpression", names)
        self.assertNotIn("Req_IsInt", names)
        self.assertNotIn("Req_IsClass", names)

    def test_guards_need_both_class_and_scalar_fact(self):
        for text in (MINIMAL.replace("Req_IsClass(Counter);", ""),
                     MINIMAL.replace("Req_IsInt(value);", "")):
            graph = parse_req(text)
            graph.decorate()
            self.assertFalse(any(fact.predicate == "Req_FieldOf" for fact in graph.facts))

    def test_counter_execution_and_semantic_normal_form(self):
        result = round_trip(COUNTER)
        self.assertIn("Req_Parameters", result["req"])
        self.assertIn("Req_IsConstructor", result["req"])
        self.assertIn("Req_AssignedValue", result["req"])
        self.assertEqual(run_source(result["source"])["output"], ["5", "5", "true"])
        self.assertEqual(lower(COUNTER)[0], lower(result["source"])[0])

    def test_no_parser_representation_or_source_escape_hatch(self):
        req = to_req(COUNTER)
        for forbidden in ("Req_Nod", "TokenSequence", "Req_Syntax", "SlotIndex", "SourceText", "INTEGER", "LBRACE"):
            self.assertNotIn(forbidden, req)

    def test_all_shipped_single_file_examples_match_output_variables_objects(self):
        for path in sorted((ROOT / "nod").glob("*example.nod")):
            with self.subTest(path=path.name):
                source = path.read_text()
                result = round_trip(source)
                original, rebuilt = run_source(source), run_source(result["source"])
                for key in ("output", "variables", "objects"):
                    self.assertEqual(rebuilt[key], original[key], key)
                self.assertEqual(from_req(result["decorated"])["main.nod"], result["source"])

    def test_shipped_multifile_examples_preserve_initialization(self):
        for path in sorted((ROOT / "nod").glob("*example.json")):
            with self.subTest(path=path.name):
                payload = json.loads(path.read_text())
                result = round_trip(payload["source"], payload["sources"])
                original = run_source(payload["source"], payload["sources"])
                rebuilt = run_source(result["source"], result["sources"])
                for key in ("output", "variables", "objects"):
                    self.assertEqual(rebuilt[key], original[key])
                self.assertEqual(set(result["sources"]), set(payload["sources"]))
                self.assertEqual(
                    [(row["file"], row["package"], row["name"]) for row in original["initializationOrder"]],
                    [(row["file"], row["package"], row["name"]) for row in rebuilt["initializationOrder"]],
                )

    def test_all_binary_and_unary_reductions_and_precedence(self):
        expressions = ["1+2*3", "-7/3", "-7%3", "1==2", "1!=2", "1<2", "1<=2",
                       "2>1", "2>=1", "1-2", "3*4", "true&&false", "true||false",
                       "true&false", "true|false", "!false", "+3", "-3"]
        source = "package main {" + "".join(f"print({value});" for value in expressions) + "}"
        result = round_trip(source)
        self.assertEqual(run_source(result["source"])["output"], run_source(source)["output"])
        for kind in set(BINARY.values()) | set(UNARY.values()):
            self.assertIn(OPERATORS[kind] + "(", result["req"])

    def test_type_first_colon_parentheses_have_same_semantics(self):
        a = "class C{Int value;}"
        b = "class C{value:Int;}"
        self.assertEqual(to_req(a), to_req(b))
        self.assertEqual(to_req(a), to_req("class C{@@Int value;}"))
        self.assertEqual(to_req("package main {print(1);}"), to_req("package main {print(((1)));}"))

    def test_graph_reserved_and_req_prefixed_source_names_round_trip(self):
        source = "package main {class global{Int node;Bool ref;}class Req_Custom{Int value;}global g;print(g.node);}"
        result = round_trip(source)
        self.assertIn('Req_SourceName', result["req"])
        self.assertEqual(run_source(result["source"])["output"], ["0"])

    def test_handwritten_method_owner_is_a_semantic_relation(self):
        req = """global{
C{}
show{
    parameters{}
    body{}
    Req_IsParameterList(parameters);
    Req_IsBlock(body);
}
Req_IsClass(C);
Req_IsFunction(show);
Req_IsProcedure(show);
Req_Parameters(show,global.show.parameters);
Req_Body(show,global.show.body);
Req_StaticOwner(show,C);
}"""
        source = from_req(req)["main.nod"]
        self.assertIn("static func C.show()", source)
        self.assertEqual(run_source(source)["output"], [])

    def test_strings_are_decoded_values_not_original_token_spellings(self):
        source = r'package main {String text="\u0061";print(text+"b");}'
        equivalent = 'package main {String text="a";print(text+"b");}'
        self.assertEqual(to_req(source), to_req(equivalent))
        self.assertEqual(run_source(round_trip(source)["source"])["output"], ["ab"])

    def test_named_scopes_forward_reference_and_recursive_records(self):
        source = """package main {
class A{B b;} class B{A a;} class Functions{}
static func Functions.f(Int n) Int {
if(n<1){return 1;}else{return n*Functions.f(n-1);}
}
print(Functions.f(5));A a;print(a.b.a==nil);
}"""
        result = round_trip(source)
        self.assertEqual(run_source(result["source"])["output"], run_source(source)["output"])

    def test_shadowing_and_control_flow(self):
        source = """package main {Int x=1;
if(true){Int x=2;print(x);}else{print(0);}
while(x<3){x=x+1;} require(x==3); print(x);}"""
        self.assertEqual(run_source(round_trip(source)["source"])["output"], ["2", "3"])

    def test_public_const_alias_and_procedure_reductions(self):
        source = """package main {
public class C {public TypeAlias T=Int; public const Int x;}
static func C.show(const Int x){print(x);}
C.show(3);
}"""
        result = round_trip(source)
        self.assertIn("Req_IsProcedure", result["req"])
        self.assertIn("Req_IsAlias", result["req"])
        self.assertEqual(run_source(result["source"])["output"], ["3"])

    def test_explicit_and_implicit_packages_empty_inputs(self):
        for source in ("", "package main {}", "package library {class X{}}"):
            with self.subTest(source=source):
                result = round_trip(source)
                self.assertEqual(lower(source)[0], lower(result["source"])[0])
        self.assertIn("package main", from_req("global{}")["main.nod"])

    def test_semantically_invalid_program_does_not_gain_checked_authority(self):
        result = round_trip("package main {Int x=true;}")
        with self.assertRaises(LanguageError):
            run_source(result["source"])

    def test_formal_mode_has_no_runtime_effects(self):
        result = round_trip('package main {class C{}check C:Type;print("never");}')
        run = run_source(result["source"])
        self.assertNotIn("never", run["output"])
        self.assertEqual(len(run["theory"]["reports"]), 1)

    def test_duplicate_facts_bypass(self):
        duplicate = MINIMAL.replace("Req_IsInt(value);", "Req_IsInt(value);Req_IsInt(value);")
        self.assertEqual(from_req(duplicate), from_req(MINIMAL))

    def test_identity_renaming_retains_source_name(self):
        graph = MINIMAL.replace("Counter", "Other")
        self.assertIn("class Other", from_req(graph)["main.nod"])
        graph = MINIMAL.replace("value", "_field").replace("Req_IsInt(_field);", 'Req_IsInt(_field);Req_SourceName(_field,"value");')
        self.assertIn("Int value;", from_req(graph)["main.nod"])

    def test_explicit_ref_operand_positions(self):
        graph = """global{
node one;Req_IntValue(one,"1");
operands{ref(global.one) a;ref(global.one) b;Req_After(b,a);}
node result;Req_Add(operands,result);
print{ref(global.result) argument;}
Req_IsPrint(print);Req_PrintedValue(print,global.print.argument);
}"""
        # Literal helper one is not itself a top-level statement.
        with self.assertRaises(LanguageError):
            from_req(graph)
        graph = """global{
statement{
node one;Req_IntValue(one,"1");
operands{ref(global.statement.one) a;ref(global.statement.one) b;Req_After(b,a);}
node result;Req_Add(operands,result);
}
Req_IsPrint(statement);Req_PrintedValue(statement,global.statement.result);
}"""
        self.assertEqual(run_source(from_req(graph)["main.nod"])["output"], ["2"])

    def test_bad_graphs_report_explicit_errors(self):
        graphs = [
            MINIMAL.replace("Req_IsClass", "Req_NodVerified"),
            MINIMAL.replace("Req_IsInt", "Req_Unknown"),
            MINIMAL.replace("Req_IsInt(value);", "Req_IsInt(value);Req_IsBool(value);"),
            MINIMAL.replace("Req_IsClass(Counter);", "Req_IsClass(missing);"),
            MINIMAL.replace("node value;", "node value;node value;"),
            MINIMAL.replace("node value;", "node value;node unused;"),
            MINIMAL.replace("Req_IsClass(Counter);", "Req_IsClass(global);"),
            'global{node c;Req_IsClass(c);}',
            'global{c{Req_IsClass(c);}}',
            'global{node x;Req_HasType(x,x);}',
            'global{Req_IsClass(c);c{}}',
            'global{node x;Req_NameReference(x,"x);print(4);");}',
            'global{c{node x;Req_IsInt(x);}Req_IsClass(c);Req_IsProcedure(c);}',
            MINIMAL + "node outside;",
            'global{node x;Req_IntValue(x,"-4");}',
        ]
        for graph in graphs:
            with self.subTest(graph=graph[:80]), self.assertRaises(LanguageError):
                from_req(graph)

    def test_order_cycles_and_conflicting_roles_fail(self):
        graph = to_req("package main {print(1);print(2);}")
        matches = re.findall(r"Req_After\((\w+),(\w+)\)", graph)
        later, earlier = matches[-1]
        bad = graph.rsplit("}", 1)[0] + f"Req_After({earlier},{later});" + "}"
        with self.assertRaises(LanguageError):
            from_req(bad)
        bad = MINIMAL.replace("Req_IsInt(value);", 'Req_IsInt(value);Req_SourceName(value,"first");Req_SourceName(value,"second");')
        with self.assertRaises(LanguageError):
            from_req(bad)

    def test_invalid_filenames_input_types_and_limits(self):
        for filename in ("main.nod", "../x", "/x", "a//b", "a\\b", "a:b", "a/./b", "a\x00b"):
            with self.subTest(filename=filename), self.assertRaises(LanguageError):
                to_req("", {filename: ""})
        for source, sources in ((None, {}), ("", []), ("", {1: ""}), ("", {"x": 1})):
            with self.subTest(source=source, sources=sources), self.assertRaises(LanguageError):
                source_set(source, sources)
        with self.assertRaises(LanguageError):
            from_req(" " * (MAX_REQ + 1))
        with self.assertRaises(LanguageError):
            to_req(" " * 32001)
        with self.assertRaises(LanguageError):
            to_req("", {f"{index}.nod": "" for index in range(33)})

    def test_catalogue_and_actual_lark_dispatch_coverage(self):
        self.assertEqual(grammar_coverage()["missing"], [])
        signatures, rules = catalogue()
        self.assertGreaterEqual(len(rules), 202)
        self.assertEqual(len(field_patterns()), 4)
        for (predicate, variables), (_, params), _ in rules:
            self.assertLessEqual(set(variables), set(params))
            self.assertTrue(predicate == "CheckCtx" or predicate in signatures)


if __name__ == "__main__":
    unittest.main()
