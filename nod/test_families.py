from pathlib import Path
import unittest

from .language import LanguageError, inspect_stage, parse, run_source


EXAMPLE = Path(__file__).with_name("family_example.nod").read_text()
CELL = """package main {
class Cell {
    [public const @@Type a;
     func Cell(a) Cell@Type {class.a=a;}
    ][
     class.a value;
     func constructor make(value) Cell@class {this.value=value;}
    ]
}
const Cell@Type C=Cell(Int);
Cell@C first=C.make(3);
print(first.value);
print(Cell(Int).make(4).value);
}"""


class FamilyTests(unittest.TestCase):
    def reject(self, source, message=None):
        with self.assertRaises(LanguageError) as caught:
            run_source(source)
        if message is not None:
            self.assertIn(message, caught.exception.message)
        return caught.exception

    def test_named_and_inline_proposition_receivers_construct_real_evidence(self):
        result = run_source(EXAMPLE)
        self.assertEqual(result["output"], ["<proof AnyBuilder(a=Int, b=truth)>",
                                           "<proof AnyBuilder(a=Bool, b=truthBool)>"])

    def test_named_and_inline_type_receivers_construct_data(self):
        result = run_source(CELL)
        self.assertEqual(result["output"], ["3", "4"])
        self.assertTrue(all(family["sort"] == 1 for family in result["generatedPropositions"]))

    def test_inferred_family_object_creation_is_rejected(self):
        self.reject(EXAMPLE.replace("P.Evidance(IntProofs.prove)",
                                    "AnyBuilder.Evidance(IntProofs.prove)"),
                    "Select a family receiver explicitly")

    def test_wrong_payload_is_rejected(self):
        self.reject(EXAMPLE.replace("P.Evidance(IntProofs.prove)", "P.Evidance(BoolProofs.prove)"),
                    "Expected")
        self.reject(CELL.replace("C.make(3)", "C.make(true)"), "Expected")

    def test_missing_payload_initialization_is_rejected(self):
        self.reject(EXAMPLE.replace("this.h=h;", ""), "initializ")

    def test_missing_schema_initialization_is_rejected(self):
        self.reject(EXAMPLE.replace("class.b=b;", ""), "initializ")

    def test_family_results_cannot_change_schema_parameters(self):
        self.reject(EXAMPLE.replace("AnyBuilder@class", "AnyBuilder@Truth"),
                    "selected family")
        self.reject(EXAMPLE.replace("AnyBuilder@class", "Truth@class"),
                    "declaring class layout")

    def test_formation_result_requires_own_layout_and_a_universe(self):
        self.reject(EXAMPLE.replace("AnyBuilder@Prop {", "Truth@Prop {"),
                    "declaring class layout")
        self.reject(EXAMPLE.replace("AnyBuilder@Prop {", "AnyBuilder@Truth {"),
                    "Prop or ClassName@Type")

    def test_formation_function_requires_declaring_name(self):
        self.reject(EXAMPLE.replace("func AnyBuilder(a,b)", "func Other(a,b)"),
                    "declaring class's name")

    def test_family_requires_both_formation_and_instance_constructors(self):
        self.reject("package main {class F {[][]}}", "exactly one formation")

    def test_duplicate_instance_names_are_rejected(self):
        original = "func constructor Evidance(@@H h) AnyBuilder@class {\n            this.h=h;\n        }"
        self.assertIn(original, EXAMPLE)
        self.reject(EXAMPLE.replace(original, original + "\n" + original),
                    "Duplicate or reserved family constructor")

    def test_multiple_instance_constructors_share_receiver_contract(self):
        original = "func constructor Evidance(@@H h) AnyBuilder@class {\n            this.h=h;\n        }"
        alternative = original.replace("Evidance(", "Alternative(")
        source = EXAMPLE.replace(original, original + "\n" + alternative)
        source = source.replace("P.Evidance(", "P.Alternative(")
        self.assertEqual(run_source(source)["output"][0], "<proof AnyBuilder(a=Int, b=truth)>")

    def test_mutable_family_receiver_is_rejected(self):
        self.reject(EXAMPLE.replace("const AnyBuilder@Prop P=", "AnyBuilder@Prop P="),
                    "const")

    def test_type_only_receiver_cannot_recover_family_layout(self):
        self.reject(EXAMPLE.replace("const AnyBuilder@Prop P=", "const @@Prop P="))

    def test_effectful_formation_is_rejected(self):
        self.reject(EXAMPLE.replace("class.b=b;", "class.b=b;print(1);"), "only initializes")

    def test_effectful_proof_introduction_is_rejected(self):
        self.reject(EXAMPLE.replace("this.h=h;", "this.h=h;print(1);"), "print effects")

    def test_proof_fields_remain_opaque(self):
        self.reject(EXAMPLE.replace("print(first);", "print(first.h);"), "opaque")

    def test_type_instance_fields_remain_mutable_when_declared_mutable(self):
        source = CELL.replace("print(first.value);", "first.value=7;print(first.value);")
        self.assertEqual(run_source(source)["output"], ["7", "4"])

    def test_foreign_family_evidence_does_not_fit_selected_receiver(self):
        source = EXAMPLE.replace("AnyBuilder@P first=P.Evidance(IntProofs.prove);",
                                 "AnyBuilder@P first=AnyBuilder(Bool,Functions.truthBool).Evidance(BoolProofs.prove);")
        self.reject(source, "Expected")

    def test_receiver_declaration_can_follow_dependent_initializer(self):
        source = EXAMPLE.replace("const AnyBuilder@Prop P=AnyBuilder(Int,Functions.truth);\n", "")
        source = source.replace("print(first);",
                                "const AnyBuilder@Prop P=AnyBuilder(Int,Functions.truth);\nprint(first);")
        self.assertEqual(run_source(source)["output"][0], "<proof AnyBuilder(a=Int, b=truth)>")

    def test_instance_constructor_cannot_read_uninitialized_payload(self):
        self.reject(CELL.replace("this.value=value;", "this.value=this.value;"), "before initialization")

    def test_class_reference_outside_family_has_an_explicit_error(self):
        self.reject("package main {print(class);}", "Not a runtime expression")

    def test_reserved_lowering_identifiers_are_not_source_handles(self):
        self.reject(CELL.replace("C.make(3)", "__family_Cell.make(C,3)"))

    def test_parse_graph_and_source_positions_include_family_sections(self):
        program = parse(EXAMPLE)
        kinds = {info.kind for info in program.descriptions.values()}
        self.assertTrue({"family_class", "family_class_context", "family_instance_context",
                         "family_schema_marker", "family_instance_marker"} <= kinds)
        exported = inspect_stage(EXAMPLE, syntax=True)
        self.assertTrue(any(node["kind"] == "family_class" for node in exported["nodes"]))
        executed = run_source(EXAMPLE)
        self.assertTrue(any(node["kind"] == "family_class_context" for node in executed["nodes"]))
        self.assertTrue(any(node["kind"] == "family_instance_context" for node in executed["nodes"]))

    def test_existing_any_evidence_example_is_unchanged(self):
        source = Path(__file__).with_name("any_evidence_example.nod").read_text()
        self.assertEqual(len(run_source(source)["output"]), 2)

    def test_public_family_and_introduction_can_be_used_from_importing_package(self):
        source = """package colors {
public class Cell {
    [public const @@Type a;
     public func Cell(a) Cell@Type {class.a=a;}
    ][
     public class.a value;
     public func constructor make(value) Cell@class {this.value=value;}
    ]
}
}"""
        result = run_source("""package main {import colors;
const colors.Cell@Type C=colors.Cell(Int);
colors.Cell@C first=C.make(8);
print(first.value);
print(colors.Cell(Int).make(9).value);
}""", {"colors.nod": source})
        self.assertEqual(result["output"], ["8", "9"])

    def test_private_introduction_is_not_granted_by_public_family(self):
        source = """package colors {public class Cell {
    [public const @@Type a;
     public func Cell(a) Cell@Type {class.a=a;}
    ][public class.a value;
       func constructor make(value) Cell@class {this.value=value;}
    ]
}}"""
        with self.assertRaisesRegex(LanguageError, "Private or unimported"):
            run_source("""package main {import colors;
const colors.Cell@Type C=colors.Cell(Int);
print(C.make(8));}""", {"colors.nod": source})

    def test_inline_type_receiver_can_initialize_named_data(self):
        source = CELL.replace("print(Cell(Int).make(4).value);",
                              "Cell@C second=Cell(Int).make(4);print(second.value);")
        self.assertEqual(run_source(source)["output"], ["3", "4"])

    def test_proof_payload_must_be_total_even_with_explicit_receiver(self):
        source = EXAMPLE.replace("static func H IntProofs.prove {return Truth();}",
                                 "static func H IntProofs.prove {while(true){}return Truth();}")
        self.reject(source, "cannot loop")


if __name__ == "__main__":
    unittest.main()
