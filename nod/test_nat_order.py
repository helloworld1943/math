from pathlib import Path
import unittest

from .language import LanguageError, run_source


EXAMPLE = Path(__file__).with_name("nat_order_example.nod").read_text()
BOUND_EXAMPLE = Path(__file__).with_name("nat_bound_example.nod").read_text()
GENERIC = """
package tokens {
public Define Token:Type;
public class Red {}
public class Blue {}
public constructor func Red() Red@Token {}
public constructor func Blue() Blue@Token {}
}
package relation {
import tokens;
public class Equal { public const @@tokens.Token a; public const @@tokens.Token b; }
public constructor func Equal(a,b) Equal@Prop {this.a=a;this.b=b;}
public class Refl {public const @@tokens.Token a;}
public constructor func Refl(a) Refl@Equal(a,a) {this.a=a;}
public constructor func Refl.alternative(a renamed) Refl@Equal(renamed,renamed) {this.a=renamed;}
}
package main {
import tokens;
import relation;
TypeAlias Goal=relation.Equal(tokens.Red(),tokens.Red());
const Goal proof=relation.Refl(tokens.Red());
const Goal alternative=relation.Refl.alternative(tokens.Red());
print(proof);
}
"""


class NatOrderTests(unittest.TestCase):
    def reject(self, source, sources=None):
        with self.assertRaises(LanguageError) as caught:
            run_source(source, sources)
        self.assertIn(caught.exception.stage, ("type", "package"))
        return caught.exception

    def test_seven_greater_five(self):
        result = run_source(EXAMPLE)
        self.assertEqual(result["output"][0], "7 > 5 = 5 < 7 = 6 <= 7")
        proof = result["variables"]["seven_gt_five"]
        self.assertEqual(proof["type"], result["variables"]["sameProof"]["type"])
        self.assertEqual(proof["type"], result["variables"]["reducedProof"]["type"])

    def test_universal_bound_is_a_symbolic_checked_function(self):
        result = run_source(BOUND_EXAMPLE)
        function = next(function for function in result["functions"] if function["name"] == "Bounds.prove")
        self.assertEqual(function["parameters"], [("n", "sys.numbers.Nat")])
        self.assertIn("NatSuccessor(sys.numbers.NatSuccessor(n))", function["returns"])
        self.assertTrue(function["contract"])
        self.assertEqual(result["output"][0], "For every Nat n: n + 2 >= 1")
        self.assertEqual([report["rule"] for report in result["proofReports"]],
                         ["sys.numbers.order.Lift", "sys.numbers.order.Lift"])
        self.assertTrue(all(report["premises"] for report in result["proofReports"]))

    def test_universal_bound_checks_without_any_concrete_instantiation(self):
        source = BOUND_EXAMPLE[:BOUND_EXAMPLE.index("// These are applications")]
        source += "check Bounds.prove : Bounds.AllNat;\n}"
        result = run_source(source, check_only=True)
        self.assertEqual(result["variables"], {})
        self.assertEqual(result["proofReports"], [])
        self.assertTrue(any("Bounds.prove" in item for item in result["output"]))

    def test_universal_bound_rejects_false_stronger_goal(self):
        source = BOUND_EXAMPLE.replace(
            "sys.numbers.order.Le(one,sys.numbers.NatSuccessor(sys.numbers.NatSuccessor(n)))",
            "sys.numbers.order.Le(sys.numbers.NatSuccessor(sys.numbers.NatSuccessor(one)),"
            "sys.numbers.NatSuccessor(sys.numbers.NatSuccessor(n)))",
        )
        self.reject(source)

    def test_universal_bound_rejects_wrong_premise_and_boolean_proof(self):
        for replacement in ("true", "sys.numbers.order.Refl(zero)"):
            source = BOUND_EXAMPLE.replace(
                "sys.numbers.order.ZeroLe(sys.numbers.NatSuccessor(n))", replacement)
            with self.subTest(replacement=replacement):
                self.reject(source)

    def test_universal_bound_binder_cannot_be_mutated(self):
        self.reject(BOUND_EXAMPLE.replace(
            "static func AllNat Bounds.prove {",
            "static func AllNat Bounds.prove {n=sys.numbers.NatZero();",
        ))

    def test_symbolic_arrow_inputs_do_not_make_mutable_record_indices_static(self):
        source = """package main {
public class Payload {Int value;}
class Claim {public const Payload payload;}
constructor func Claim(Payload payload) Claim@Prop {this.payload=payload;}
class Contracts {TypeAlias Invalid=((payload:Payload)->Claim(payload));}
}"""
        error = self.reject(source)
        self.assertIn("statically established", error.message)

    def test_standard_order_rule_endpoints_cannot_be_misused(self):
        prefix = BOUND_EXAMPLE[:BOUND_EXAMPLE.index("class Bounds")]
        invalid = [
            "TypeAlias Goal=sys.numbers.order.Le(one,zero);"
            "const Goal wrong=sys.numbers.order.ZeroLe(zero);",
            "TypeAlias Goal=sys.numbers.order.Le(one,zero);"
            "const Goal wrong=sys.numbers.order.Lift(zero,zero,sys.numbers.order.ZeroLe(zero));",
        ]
        for tail in invalid:
            with self.subTest(tail=tail):
                self.reject(prefix + tail + "}")

    def test_wrong_endpoints(self):
        for expression in ("Order.gt(five,seven)", "Order.gt(seven,seven)"):
            source = EXAMPLE.replace("Order.gt(seven,five)", expression)
            with self.subTest(expression=expression), self.assertRaises(LanguageError):
                run_source(source)

    def test_bad_premise(self):
        for premise in ("true", "five", "sys.numbers.order.Refl(five)"):
            with self.subTest(premise=premise), self.assertRaises(LanguageError):
                run_source(EXAMPLE.replace("Step(six,six,reflexivity)", f"Step(six,six,{premise})"))

    def test_false_statements_are_formable_without_proofs(self):
        source = EXAMPLE[:EXAMPLE.index("TypeAlias SevenGreaterFive")] + """
            const Prop backwards=sys.numbers.order.Order.gt(five,seven);
            const Prop equal=sys.numbers.order.Order.gt(seven,seven);
            print(backwards); print(equal);
        }"""
        result = run_source(source)
        self.assertEqual(len(result["output"]), 2)
        self.assertEqual(result["proofReports"], [])

    def test_independently_constructed_peano_values_are_definitionally_equal(self):
        source = EXAMPLE.replace("Refl(six)", "Refl(sys.numbers.NatSuccessor(five))")
        self.assertTrue(run_source(source)["proofReports"])

    def test_reported_fully_expanded_proof_replays_without_translation(self):
        result = run_source(EXAMPLE)
        report = next(item for item in result["proofReports"] if "seven_gt_five" in item["names"])
        replay = EXAMPLE.replace("sys.numbers.order.Step(six,six,reflexivity)",
                                 report["expandedProofTerm"])
        self.assertEqual(run_source(replay)["output"], result["output"])

    def test_wrong_left_and_previous_right_indices(self):
        for expression in ("Step(five,six,reflexivity)", "Step(six,five,reflexivity)",
                           "Step(seven,six,reflexivity)"):
            self.reject(EXAMPLE.replace("Step(six,six,reflexivity)", expression))

    def test_no_client_introduction_rule_can_forge_library_relation(self):
        prefix = EXAMPLE[:EXAMPLE.index("TypeAlias SevenGreaterFive")]
        self.reject(prefix + """
            class Forged {}
            constructor func Forged() Forged@sys.numbers.order.Le(five,seven) {}
        }""")

    def test_no_client_rule_can_extend_a_particular_generated_goal(self):
        prefix = EXAMPLE[:EXAMPLE.index("TypeAlias SevenGreaterFive")]
        self.reject(prefix + """
            const sys.numbers.order.Le@Prop P=sys.numbers.order.Le(five,seven);
            class Forged:P {}
            constructor func Forged() Forged {}
        }""")

    def test_proof_defaults_literals_nil_and_copy_are_not_introductions(self):
        start = EXAMPLE[:EXAMPLE.index("const SevenGreaterFive seven_gt_five")]
        for expression in ("true", "nil", "sys.numbers.order.Step{}", "reflexivity.Copy()"):
            self.reject(start + f"const SevenGreaterFive forged={expression};" + "}")
        self.reject(start + "SevenGreaterFive forged;}")

    def test_mutable_value_and_effectful_conversion_cannot_be_type_indices(self):
        self.reject(EXAMPLE.replace("const sys.numbers.NatSuccessor@sys.numbers.Nat five=",
                                    "sys.numbers.NatSuccessor@sys.numbers.Nat five="))
        self.reject(EXAMPLE.replace("Order.gt(seven,five)",
                                    "Order.gt(sys.numbers.Numbers.fromInt(7),five)"))

    def test_proofs_remain_opaque_even_with_public_description_metadata(self):
        self.reject(EXAMPLE.replace("print(seven_gt_five);", "print(seven_gt_five.n);"))
        self.reject(EXAMPLE.replace("print(seven_gt_five);", """
            match seven_gt_five { case sys.numbers.order.Step s { print(s); } }
        """))

    def test_missing_import_and_standard_source_override_are_rejected(self):
        self.reject(EXAMPLE.replace("import sys.numbers.order;", ""))
        self.reject(EXAMPLE, {"spoof.nod": "package sys.numbers.order {public class Forged{}}"})

    def test_proof_graph_contains_real_rules_premise_and_closed_peano_terms(self):
        result = run_source(EXAMPLE)
        report = next(item for item in result["proofReports"] if "seven_gt_five" in item["names"])
        self.assertEqual(report["rule"], "sys.numbers.order.Step")
        self.assertEqual(report["proofTerm"],
                         "sys.numbers.order.Step(six, six, sys.numbers.order.Refl(six))")
        self.assertEqual(report["fields"]["n"]["numeral"], 6)
        self.assertEqual(report["fields"]["m"]["numeral"], 7)
        self.assertEqual(len(report["premises"]), 1)
        self.assertEqual(set(report["typeAliases"]), {"SevenGreaterFive", "FiveLessSeven", "SixLeSeven"})
        self.assertEqual(report["fields"]["n"]["term"].count("NatSuccessor("), 6)
        self.assertEqual(report["fields"]["m"]["term"].count("NatSuccessor("), 7)
        nodes = result["proofGraph"]["nodes"]
        by_id = {node["id"]: node for node in nodes}
        self.assertEqual(by_id[report["premises"][0]]["label"], "sys.numbers.order.Refl")
        self.assertEqual(report["source"]["file"], "main.nod")
        self.assertEqual(report["ruleSource"]["file"], "sys.numbers.order.nod")
        for node in nodes:
            self.assertEqual(len(node["outputs"]), len(set(node["outputs"])))
            for target in node["outputs"]:
                self.assertIn(target, by_id)
                if node["id"] != 0:
                    self.assertLess(by_id[target]["position"], node["position"])
            for child, slot in zip(node["children"], node["childSlots"]):
                self.assertEqual(node["outputs"][slot], child)

    def test_indexed_introductions_are_generic_not_nat_comparison_primitives(self):
        result = run_source(GENERIC)
        self.assertEqual(result["variables"]["proof"]["type"], result["variables"]["alternative"]["type"])
        self.reject(GENERIC.replace("Equal(tokens.Red(),tokens.Red())",
                                    "Equal(tokens.Red(),tokens.Blue())"))

    def test_different_dependent_constructor_results_are_rejected(self):
        self.reject(GENERIC.replace("Refl@Equal(renamed,renamed)", "Refl@Equal(renamed,tokens.Blue())"))

    def test_unstable_constructor_fields_cannot_collapse_index_identity(self):
        source = GENERIC.replace("public class Red {}", "public class Red {public const Int tag;}")
        source = source.replace("Red() Red@Token {}", "Red(Int tag) Red@Token {this.tag=tag;}")
        source = source.replace("tokens.Red()", "tokens.Red(1)")
        self.reject(source)

    def test_proof_recursion_is_still_rejected(self):
        prefix = EXAMPLE[:EXAMPLE.index("TypeAlias SevenGreaterFive")]
        self.reject(prefix + """
            TypeAlias Goal=sys.numbers.order.Le(six,seven);
            class Loop {}
            static func Loop.prove() Goal {return Loop.prove();}
        }""")
