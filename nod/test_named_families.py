from pathlib import Path
import unittest

from .language import LanguageError, parse, run_source


EXAMPLE = Path(__file__).with_name("named_family_example.nod").read_text()
ITEM = """package main {
public class Item@Type {
    public empty: {},
    public number: {
        public Int value;
        func number(Int n) {this.value=n;}
    },
    public text: {
        public String value;
        func text(String s) {this.value=s;}
    }
}
Item.number@Item n=Item.number(3);
Item.text@Item s=Item.text("hello");
print(n.value);
print(s.value);
}"""
CHOICE = """package main {
class Choice@Type {
    cls: {
        public const @@Type a;
        func cls(a) {class.a=a;}
    },
    empty: {},
    value: {
        public class.a item;
        func value(item) {this.item=item;}
    }
}
const Choice@Type C=Choice.cls(Int);
const Choice@Type B=Choice.cls(Bool);
C v=C.value(3);
match v {
    case Choice.empty none {print("empty");}
    case Choice.value some {print(some.item);}
}
C.value@C known=C.value(4);
print(known.item);
}"""


class NamedFamilyTests(unittest.TestCase):
    def reject(self, source, message=None):
        with self.assertRaises(LanguageError) as caught:
            run_source(source)
        if message is not None:
            self.assertIn(message, caught.exception.message)
        return caught.exception

    def test_nat_and_any_builder_complete_example(self):
        result = run_source(EXAMPLE)
        self.assertEqual(result["output"], ["true", "true",
            "<proof AnyBuilder(a=Int, b=truth)>", "<proof AnyBuilder(a=Int, b=truth)>"])
        self.assertTrue({"Nat.zero", "Nat.succ", "AnyBuilder.cls", "AnyBuilder.evidence"}
                        <= {function["name"] for function in result["functions"]})
        self.assertTrue(all(not function["unnamed"] for function in result["functions"]
                            if function["name"] in ("Nat.zero", "Nat.succ", "AnyBuilder.evidence")))
        families = {family["name"]: family for family in result["families"]}
        self.assertFalse(families["Nat"]["parameterized"])
        self.assertTrue(families["AnyBuilder"]["parameterized"])
        self.assertEqual(families["Nat"]["cases"][0]["fields"], [])
        self.assertEqual(families["Nat"]["cases"][1]["fields"][0]["name"], "previous")
        self.assertEqual([field["name"] for field in families["AnyBuilder"]["cases"][0]["fields"]], ["h"])

    def test_cases_have_distinct_payloads_even_when_field_names_repeat(self):
        result = run_source(ITEM)
        self.assertEqual(result["output"], ["3", "hello"])
        cases = {item["name"]: item for item in result["classes"] if item.get("familyCase")}
        self.assertEqual(cases["Item.empty"]["fields"], [])
        self.assertEqual([field["type"] for field in cases["Item.number"]["fields"]], ["Int"])
        self.assertEqual([field["type"] for field in cases["Item.text"]["fields"]], ["String"])

    def test_parameterized_data_cases_and_narrowing(self):
        self.assertEqual(run_source(CHOICE)["output"], ["3", "4"])

    def test_typed_receiver_case_in_match(self):
        source = CHOICE.replace("case Choice.empty", "case C.empty").replace("case Choice.value", "case C.value")
        self.assertEqual(run_source(source)["output"], ["3", "4"])

    def test_other_selected_family_receiver_cannot_label_a_case(self):
        self.reject(CHOICE.replace("case Choice.value", "case B.value"), "different family instance")
        self.reject(CHOICE.replace("C.value@C known", "B.value@C known"), "different family instance")

    def test_layout_cannot_claim_an_unrelated_semantic_family(self):
        self.reject(ITEM.replace("Item.number@Item n", "Item.number@Int n"), "different semantic family")

    def test_selected_layout_cannot_claim_unrelated_parameterized_schema(self):
        source = CHOICE.replace("C.value@C known", "C.value@Int known")
        self.reject(source, "own family")

    def test_known_other_case_cannot_access_an_absent_field(self):
        source = ITEM.replace("Item.number@Item n=Item.number(3);", "Item.empty@Item n=Item.empty();")
        self.reject(source, "Unknown field")

    def test_shared_semantic_view_cannot_project_case_fields(self):
        self.reject(ITEM.replace("Item.number@Item n=", "Item n="), "Unknown field")

    def test_wrong_payload_type_is_rejected(self):
        self.reject(ITEM.replace("Item.number(3)", 'Item.number("wrong")'), "Expected")
        self.reject(CHOICE.replace("C.value(3)", "C.value(true)"), "Expected")

    def test_uninitialized_field_cannot_be_hidden_by_another_case(self):
        self.reject(ITEM.replace("this.value=n;", ""), "initializ")

    def test_nonempty_case_needs_a_constructor(self):
        self.reject("package main {class X@Type {some:{Int x;}}}", "explicit constructor")

    def test_empty_case_is_a_real_nullary_constructor_not_a_default(self):
        self.assertEqual(run_source("package main {class X@Type {empty:{}}print(X.empty());}")["output"],
                         ["X{}"])
        self.reject("package main {class X@Type {empty:{}}X x;}", "explicit construction")
        self.reject("package main {class X@Prop {intro:{}}X proof;}", "explicit construction")

    def test_no_implicit_family_receiver_is_created(self):
        self.reject(CHOICE.replace("C.value(3)", "Choice.value(3)"), "receiver explicitly")

    def test_cls_requires_an_explicit_formation_function(self):
        self.reject("package main {class X@Type {cls:{},some:{}}}", "func cls")

    def test_family_universe_and_formation_universe_must_match(self):
        self.reject("package main {class X@Int {some:{}}}", "Prop or Type")
        source = CHOICE.replace("func cls(a) {", "func cls(a) Choice@Prop {")
        self.reject(source, "declared universe")

    def test_constructor_names_and_results_must_match_their_case(self):
        self.reject(ITEM.replace("func number(", "func text("), "must be named")
        self.reject(ITEM.replace("func number(Int n) {", "func number(Int n) Int {"), "declaring family")

    def test_explicit_constructor_result_is_allowed_for_parameterless_family(self):
        source = ITEM.replace("func number(Int n) {", "func number(Int n) Item {")
        self.assertEqual(run_source(source)["output"], ["3", "hello"])

    def test_duplicate_cases_and_constructors_are_rejected(self):
        self.reject("package main {class X@Type {some:{},some:{}}}", "Duplicate family case")
        self.reject("package main {class X@Type {some:{func some(){}func some(){}}}}",
                    "more than one constructor")

    def test_metadata_cannot_shadow_case_selection(self):
        source = CHOICE.replace("public const @@Type a;", "public const @@Type value;").replace(
            "func cls(a) {class.a=a;}", "func cls(value) {class.value=value;}").replace("class.a item", "class.value item")
        self.reject(source, "cannot shadow")

    def test_absent_cls_is_not_an_implicit_callable_formation_function(self):
        self.reject("package main {class X@Type {some:{}}print(X.cls());}", "Unknown constructor")

    def test_parameterized_receiver_is_stable_and_proof_payload_must_fit(self):
        source = EXAMPLE.replace("const AnyBuilder@Prop P=", "AnyBuilder@Prop P=")
        self.reject(source, "const")
        self.reject(EXAMPLE.replace("P.evidence(IntProofs.prove)", "P.evidence(true)"), "Expected")

    def test_parameterized_case_constructor_cannot_switch_its_selected_result(self):
        source = EXAMPLE.replace("func evidence(@@H h) {", "func evidence(@@H h) AnyBuilder@Truth {")
        self.reject(source, "selected family")

    def test_trailing_comma_is_allowed(self):
        result = run_source("package main {class X@Type {some:{},}print(X.some());}")
        self.assertEqual(result["output"], ["X{}"])

    def test_match_is_exhaustive_over_distinct_layouts(self):
        source = ITEM.replace('print(n.value);', """Item x=n;
match x {
    case Item.empty e {print("empty");}
    case Item.number num {print(num.value);}
    case Item.text str {print(str.value);}
}""")
        self.assertEqual(run_source(source)["output"], ["3", "hello"])
        self.reject(source.replace('case Item.empty e {print("empty");}', ""), "exhaustive")

    def test_parameterless_proof_cases_remain_opaque_and_cannot_be_matched(self):
        self.reject("""package main {class P@Prop {intro:{Int n;func intro(Int n){this.n=n;}}}
P.intro@P proof=P.intro(3);print(proof.n);}""", "opaque")
        self.reject("""package main {class P@Prop {intro:{}}P proof=P.intro();
match proof {case P.intro h {print(1);}}}""", "never a proof")

    def test_formation_metadata_still_requires_const_and_complete_initialization(self):
        self.reject(CHOICE.replace("public const @@Type a;", "public @@Type a;"), "must be const")
        self.reject(CHOICE.replace("class.a=a;", ""), "initializ")

    def test_proof_case_cannot_add_runtime_effects(self):
        self.reject("package main {class P@Prop {intro:{func intro(){print(1);}}}P p=P.intro();}",
                    "print effects")

    def test_private_case_is_not_exported_by_public_family(self):
        with self.assertRaises(LanguageError):
            run_source("package main {import lib;lib.X x=lib.X.hidden();}",
                       {"lib.nod": "package lib {public class X@Type {hidden:{}}}"})

    def test_public_cases_can_be_imported_and_matched(self):
        result = run_source("""package main {import lib;lib.X x=lib.X.some(7);
match x {case lib.X.none n {print(0);}case lib.X.some s {print(s.value);}}}""",
            {"lib.nod": """package lib {public class X@Type {
public none:{},
public some:{public Int value;func some(Int n){this.value=n;}}
}}"""})
        self.assertEqual(result["output"], ["7"])

    def test_source_and_executed_graphs_keep_named_blocks(self):
        program = parse(ITEM)
        self.assertTrue(any(info.kind == "named_family" for info in program.descriptions.values()))
        result = run_source(ITEM)
        self.assertTrue(any(node["kind"] == "named_family_case" for node in result["nodes"]))


if __name__ == "__main__":
    unittest.main()
