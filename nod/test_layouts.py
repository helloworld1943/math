"""Semantic identities, checked static layout views, and declared introductions."""

from pathlib import Path
import unittest

from .language import LanguageError, parse, run_source


NUMBERS = """
package numbers {
    public Define Nat:Type;
    public class Zero {}
    public constructor func Zero() Zero@Nat {}
    public class Successor { public const @@Nat previous; }
    public constructor func Successor(@@Nat n) Successor@Nat {this.previous=n;}
    public const Zero@Nat zero=Zero();
    public const Successor@Nat one=Successor(zero);
}
package main {
import numbers;
"""


class LayoutTests(unittest.TestCase):
    def reject(self, source, fragment=None, packages=None):
        with self.assertRaises(LanguageError) as caught:
            run_source(source, packages)
        if fragment:
            self.assertIn(fragment, caught.exception.message)
        return caught.exception

    def test_different_layouts_share_one_semantic_type_without_sharing_payloads(self):
        result = run_source((NUMBERS + """
            const @@numbers.Nat zero=numbers.zero;
            const @@numbers.Nat one=numbers.one;
            print(zero==one);print(numbers.one.previous==zero);
        """) + "\n}")
        self.assertEqual(result["output"], ["false", "true"])
        self.assertEqual(result["variableViews"]["zero"]["layout"], None)
        self.assertEqual(result["variableViews"]["numbers.one"]["layout"], "numbers.Successor")
        self.assertEqual({obj["type"] for obj in result["objects"]}, {"numbers.Nat"})
        zero, successor = result["objects"]
        self.assertEqual(zero["layout"], "numbers.Zero")
        self.assertEqual(zero["fields"], {})
        self.assertEqual(successor["layout"], "numbers.Successor")
        self.assertEqual(set(successor["fields"]), {"previous"})
        semantic = result["semanticTypes"][0]
        self.assertEqual(semantic["builders"], ["numbers.Zero", "numbers.Successor"])

    def test_erasure_is_not_reverse_narrowing_or_runtime_field_inference(self):
        for suffix in (
            "@@numbers.Nat n=numbers.one;print(n.previous);",
            "@@numbers.Nat n=numbers.one;numbers.Successor@numbers.Nat s=n;",
            "numbers.Zero@numbers.Nat z=numbers.one;",
            "print((numbers.one:@@numbers.Nat).previous);",
            "print(numbers.one.previous.previous);",
        ):
            with self.subTest(suffix=suffix):
                self.reject((NUMBERS + suffix) + "\n}")
        result = run_source((NUMBERS + """
            numbers.Successor@numbers.Nat s=numbers.one;
            @@numbers.Nat n=s;
            print(s.previous==numbers.zero);
        """) + "\n}")
        self.assertEqual(result["output"], ["true"])
        result = run_source((NUMBERS + """
            TypeAlias View=numbers.Successor@numbers.Nat;
            @@View value=numbers.one;print(value==numbers.one);
        """) + "\n}")
        self.assertEqual(result["output"], ["true"])
        self.reject((NUMBERS + "TypeAlias View=numbers.Successor@numbers.Nat;"
                    "@@View value=numbers.one;print(value.previous);") + "\n}", "type-only")

    def test_pair_grammar_uses_fresh_occurrences_and_requires_both_parts(self):
        program = parse('package main {class X{}Define T:Type;X@T x;@@T y;\n}')
        pairs = [node for node, info in program.descriptions.items() if info.kind == "layout_type"]
        self.assertEqual(len(pairs), 1)
        pair = program.description(pairs[0])
        self.assertEqual(len(pair.children), 2)
        self.assertTrue(all(program.graph.get_output(pairs[0], slot) is child
                            for slot, child in zip(pair.slots, pair.children)))
        for source in (
            'package main {class X{}X@ x;\n}', 'package main {class X{}constructor func X() X@{}\n}',
            'package main {Define T:Type;@@ x;\n}', 'package main {Define T:Type;T@@T x;\n}',
            'package main {Define T:Type;@@(@@T) x;\n}', 'package main {class X{}Define T:Type;X@(X@T) x;\n}',
        ):
            with self.subTest(source=source):
                self.reject(source)

    def test_define_is_fresh_and_typealias_is_transparent(self):
        result = run_source('package main {\n            Define A:Type;Define B:Type;TypeAlias Alias=A;\n            class L{}constructor func L() L@A{}\n            L@Alias a=L();@@A erased=a;print(A==B);print(erased==a);\n        \n}')
        self.assertEqual(result["output"], ["false", "true"])
        self.reject('package main {\n            Define A:Type;Define B:Type;class L{}constructor func L() L@A{}\n            @@B b=L();\n        \n}', "Expected")
        for source in ('package main {Define value:Nat;\n}', 'package main {Define value:Int;\n}', 'package main {Define U:SortU;\n}',
                       'package main {Define T:Type;Define x:T;\n}', 'package main {Define P:Prop;P p;\n}',
                       'package main {Define P:Prop;@@P p;\n}', 'package main {Define P:Prop;P p=nil;\n}',
                       'package main {Define T:Type;constructor func T() T{}\n}'):
            with self.subTest(source=source):
                self.reject(source)

    def test_native_types_have_no_arbitrary_record_construction_rules(self):
        for native in ("Int", "Bool", "Float"):
            for target in (native, "@@" + native, "X@" + native):
                with self.subTest(target=target):
                    self.reject("package main {" + (f"class X{{}}constructor func X() {target}{{}}") + "\n}")
        self.reject('package main {TypeAlias Native=Int;class X{}constructor func X() X@Native{}\n}')
        self.reject((NUMBERS + "numbers.Nat n=Int(1);") + "\n}", "Expected")
        self.reject((NUMBERS + "print(+numbers.one);") + "\n}", "numeric")
        self.reject((NUMBERS + "print(numbers.one+numbers.zero);") + "\n}")
        self.assertEqual(run_source((NUMBERS + "print(Int(1)+Int(2));") + "\n}")["output"], ["3"])

    def test_rule_ownership_is_exact_not_ancestor_or_import_permission(self):
        self.reject((NUMBERS + """
            class Foreign{}constructor func Foreign() Foreign@numbers.Nat{}
        """) + "\n}", "semantic type's package")
        self.reject('\n            package owner {public Define T:Type;}\n            package owner.child {class Foreign{}constructor func Foreign() Foreign@owner.T{}}\n        \npackage main {import owner;}', "semantic type's package")
        self.reject((NUMBERS + "constructor func numbers.Zero.other() numbers.Zero@numbers.Nat{}") + "\n}",
                    "class's package")

    def test_constructor_results_preserve_actual_layout(self):
        for result in ("B@T", "@@T", "T"):
            self.reject("package main {" + (f"Define T:Type;class A{{}}class B{{}}constructor func A() {result}{{}}") + "\n}")
        self.reject('package main {class A{}class B{}constructor func A() A@B{}\n}')
        self.reject('package main {Define T:Type;class A{Int n;}constructor func A() A@T{}\n}',
                    "uninitialized")
        self.reject('package main {Define T:Type;class A{}constructor func A() A@T{return A{};}\n}',
                    "own this")
        self.reject('package main {\n            Define A:Type;Define B:Type;class Layout{const Int n;}\n            constructor func Layout(Int n) Layout@A{this.n=n;}\n            constructor func Layout.other(Int n) Layout@B{this.n=n;}\n        \n}', "one result contract")

    def test_constructor_controlled_types_have_no_default_nil_or_literal_bypass(self):
        for suffix in ("@@numbers.Nat n;", "numbers.Successor@numbers.Nat n;",
                       "numbers.Nat n=nil;", "numbers.Nat n=numbers.Successor{};",
                       "numbers.Nat n=numbers.Nat(nil);", "numbers.one.Copy();"):
            self.reject((NUMBERS + suffix) + "\n}")
        self.reject('package main {\n            Define T:Type;class Loop{const @@T previous;}\n            constructor func Loop(@@T previous) Loop@T{this.previous=previous;}\n            @@T value=Loop(value);\n        \n}')

    def test_constructor_this_has_its_semantic_result_not_a_raw_layout_type(self):
        source = 'package main {\n            Define T:Type;class Builder{const Int n;}class F{}\n            static func F.read(Builder@T b) Int{return b.n;}\n            constructor func Builder() Builder@T{\n                this.n=1;Int n=F.read(this);return this;\n            }\n            Builder@T value=Builder();print(value.n);\n        \n}'
        self.assertEqual(run_source(source)["output"], ["1"])
        self.reject(source.replace("F.read(Builder@T b)", "F.read(Builder b)"), "Expected Builder")

    def test_universe_bounds_apply_to_semantic_rules_and_aliases(self):
        self.reject('package main {Define T:Type;class L:Sort(2){}constructor func L() L@T{}\n}',
                    "universe")
        self.reject('package main {Define T:Type;class L{const @@Type a;}constructor func L(@@Type a) L@T{this.a=a;}\n}',
                    "Sort(2)")
        result = run_source('package main {\n            Define T:Sort(2);class L:Sort(2){const @@Type a;}\n            constructor func L(@@Type a) L@T{this.a=a;}\n            L@T value=L(Int);print(value.a);\n        \n}')
        self.assertEqual(result["output"], ["Int"])
        for source in ("package main {" + ("Define T:Sort(" + "9" * 300 + ");") + "\n}",
                       "package main {" + ("class L:Sort(" + "9" * 300 + "){}") + "\n}"):
            self.reject(source, "Sort level is too large")

    def test_proof_layouts_are_opaque_even_when_fields_are_public(self):
        source = 'package main {\n            public Define Truth:Prop;Define Choice:Prop;class TruthBuilder{}\n            constructor func TruthBuilder() TruthBuilder@Truth{}\n            class Left{public const @@Truth proof;}\n            constructor func Left(@@Truth proof) Left@Choice{this.proof=proof;}\n            Left@Choice left=Left(TruthBuilder());@@Choice erased=left;\n        \n}'
        self.assertEqual(run_source(source.removesuffix("\n}") + "print(left);print(erased);\n}")["output"],
                         ["<proof Choice>", "<proof Choice>"])
        self.reject(source.removesuffix("\n}") + "print(left.proof);\n}", "opaque")
        self.reject(source.removesuffix("\n}") + "print(erased.proof);\n}", "type-only")
        for obj in run_source(source)["objects"]:
            self.assertTrue(obj["prop"])
            self.assertEqual(obj["fields"], {})
        self.reject('package main {\n            Define Falsehood:Prop;Define Choice:Prop;class Right{const @@Falsehood proof;}\n            constructor func Right(@@Falsehood proof) Right@Choice{this.proof=proof;}\n            Right@Choice right=Right(nil);\n        \n}')

    def test_recursive_proof_rules_and_effectful_proof_callbacks_are_rejected(self):
        for field in ("@@P p", "@@P->P h", "P p"):
            self.reject("package main {" + (f"Define P:Prop;class Recursive{{const {field};}}"
                        "constructor func Recursive() Recursive@P{}") + "\n}", "positivity")
        source = """
            Define P:Prop;class Builder{}constructor func Builder() Builder@P{}
            class F{TypeAlias H=((n:Int)->P);}
        """
        for body in ("print(n);return Builder();", "while(true){}return Builder();",
                     "return F.bad(n);", "Int x=Int(-1);return Builder();"):
            self.reject("package main {" + (source + f"static func H F.bad{{{body}}}F.H f=F.bad;") + "\n}")

    def test_const_aliases_cannot_mutate_refined_payloads(self):
        self.reject((NUMBERS + """
            numbers.Successor@numbers.Nat alias=numbers.one;
            alias.previous=numbers.zero;
        """) + "\n}", "const field")
        result = run_source('package main {\n            class C{Int n;}C@C c=C{n:1};C@C alias=c;alias.n=2;\n            C@C copied=c.Copy();copied.n=3;print(c.n);print(copied.n);\n            C@C defaults;C@C nilValue=nil;print(defaults.n);print(nilValue.n);\n        \n}')
        self.assertEqual(result["output"], ["2", "3", "0", "0"])

    def test_public_signatures_and_aliases_cannot_export_private_dependencies(self):
        for source in (
            'package p{Define T:Type;public class L{}public constructor func L() L@T{}}\npackage main {import p;}',
            'package p{public Define T:Type;class L{}public constructor func L() L@T{}}\npackage main {import p;}',
            'package p{class Hidden{}public TypeAlias Alias=Hidden;}\npackage main {import p;}',
            'package p{class Hidden{}public class L{public const Hidden value;}}\npackage main {import p;}',
            'package p{public class L:Sort(2){const @@Type a;public TypeAlias B=a;}}\npackage main {import p;}',
            'package p{TypeAlias Hidden=Int;public class F{}public static func F.id(@@Hidden n) Int{return n;}}\npackage main {import p;}',
            'package p{public class F{TypeAlias Hidden=Int;}public class G{}public static func G.id(@@F.Hidden n) Int{return n;}}\npackage main {import p;}',
        ):
            self.reject(source, "private")
        packages = {"p": "package p{public Define T:Type;TypeAlias Hidden=T;}"}
        self.reject('package main {import p;@@p.Hidden value;\n}', packages=packages)
        private = {"hidden": "package hidden{class Private{public Int n;}public class F{}"
                   "public static func F.type() Type{return Private;}}"}
        self.reject('package main {import hidden;const @@Type T=hidden.F.type();@@T value;\n}',
                    "Private construction layout", private)

    def test_annotations_and_native_erasure_preserve_static_type_validity(self):
        result = run_source('package main {\n            const @@Type T=(Int:@@Type);\n            const @@Int n=3;\n            class C{const @@Int n;}\n            constructor func C(@@Int n) C@C{this.n=n;}\n            const C@C c=C(n-5);\n            class Tag{const @@Int n;}\n            constructor func Tag(@@Int n) Tag@Prop{this.n=n;}\n            const Tag@Prop P=Tag(n-5);\n            const Tag@Prop Q=Tag(-2);\n            print(c.n);print((Int:@@Type)==Int);print((3:T)==n);print(P==Q);\n        \n}')
        self.assertEqual(result["output"], ["-2", "true", "true", "true"])
        self.reject('package main {class X{}Define T:Type;constructor func X() X@T{}@@T value=X();X@T narrowed=(value:@@T);\n}')

    def test_unknown_scalar_callbacks_cannot_determine_new_proof_layouts(self):
        self.reject('package main {\n            Define P:Prop;class F{TypeAlias Scalar=Int->Int;}\n            class Builder{const Int n;}\n            constructor func Builder(F.Scalar f) Builder@P{this.n=f(Int(0));}\n            static func F.bad(Int n) Int{print(n);return n;}\n            Builder@P proof=Builder(F.bad);\n        \n}')

    def test_function_views_erase_results_without_narrowing_input_promises(self):
        source = 'package main {\n            Define T:Type;class L{}constructor func L() L@T{}\n            class F{TypeAlias Broad=@@T->Int;TypeAlias Narrow=L@T->Int;}\n            static func F.broad(@@T value) Int{return 1;}\n            static func F.narrow(L@T value) Int{return 2;}\n            F.Narrow accepted=F.broad;print(accepted(L()));\n        \n}'
        self.assertEqual(run_source(source)["output"], ["1"])
        self.reject(source.removesuffix("\n}") + "F.Broad rejected=F.narrow;\n}", "Expected")
        example = Path(__file__).with_name("proposition_example.nod").read_text()
        result = run_source(example.removesuffix("}\n") + """
            class F{}
            static func F.proof(Nat n) logic.Truth.intro@logic.Truth{return logic.Truth.intro();}
            @@logic.P evidence=logic.P.evidence(F.proof);print(evidence);
        \n}""")
        self.assertEqual(result["output"][-1], "<proof logic.AnyBuilder(a=sys.numbers.Nat, b=always)>")

    def test_multiple_blocks_and_matching_package_sources_do_not_change_parse(self):
        packages = {"p": "package p{public Define T:Type;public class L{}"
                         "public constructor func L() L@T{}}"}
        result = run_source('package main {import p;p.L@p.T value=p.L();\n}', packages)
        self.assertEqual(result["objects"][0]["layout"], "p.L")
        error = self.reject('package main {import p;\n}', packages={"part.nod": "package wrong{}"})
        self.assertEqual(error.stage, "package")
        merged = run_source('package main {import p;}', {"part.nod": "package p{}package p{}package other{}"})
        self.assertEqual(set(merged["packageGraphs"]), {"main", "p", "other"})
        self.reject('package a{class X{}}package a{class X{}}\npackage main {import a;}', "Duplicate")
        self.reject('package a{import b;}package b{import a;}\npackage main {import a;}', "Cyclic package")
        self.reject('package a{package a.b{}}\npackage main {import a;}')
        self.assertEqual(self.reject('package a{public Define T:Type;}@@a.T x;\npackage main {import a;}').stage, "syntax")
        self.assertTrue(parse('package a{public Define T:Type;}\npackage main {import a;}').descriptions)

    def test_package_ancestor_visibility_is_explicit_and_consistent(self):
        result = run_source('\n            package owner{Define Hidden:Type;class L{}constructor func L() L@Hidden{}}\n            package owner.child{@@owner.Hidden x=owner.L();}\n        \npackage main {import owner;}')
        self.assertEqual(result["variableViews"]["owner.child.x"]["semanticType"], "owner.Hidden")
        self.reject('\n            package owner{Define Hidden:Type;}\n            package unrelated{import owner;@@owner.Hidden x;}\n        \npackage main {import owner;}')

    def test_typealias_class_local_order_and_snapshots(self):
        result = run_source('package main {\n            class Box:Sort(2){const @@Type a;TypeAlias Value=a;const @@Value value;}\n            constructor func Box(@@Type a,@@Value value) Box@Box{this.a=a;this.value=value;}\n            const Box@Box b=Box(Int,Int(3));b.Value n=Int(4);\n            class F{}\n            static func F.run() Int{TypeAlias N=Int;@@N n=3;return n;}\n            print(n);print(F.run());\n        \n}')
        self.assertEqual(result["output"], ["4", "3"])
        self.reject('package main {class C{TypeAlias A=B;TypeAlias B=Int;}\n}', "Unknown")
        self.reject('package main {class F{}static func F.run() Int{@@N n=1;TypeAlias N=Int;return n;}\n}',
                    "Unknown")
        self.reject('package main {class C{TypeAlias N=Nat;}C c;print(c.N);\n}')
        self.reject('package main {class C{const TypeAlias N=Nat;}\n}')
        self.reject('package main {class C{TypeAlias N=Nat=Nat;}\n}')
        self.reject('package main {class F{}static func F.bad(){TypeAlias N=Nat;N=Bool;}\n}')
        self.reject('package main {class C{TypeDef N:Nat;}\n}')
        self.reject('package main {TypeDef N:Nat;\n}')

    def test_complete_assets_and_explicit_generated_evidence(self):
        result = run_source(Path(__file__).with_name("proposition_example.nod").read_text())
        self.assertEqual(result["output"], [
            "logic.AnyBuilder(a=sys.numbers.Nat, b=always)", "sys.numbers.Nat", "logic.Truth",
            "<proof logic.AnyBuilder(a=sys.numbers.Nat, b=always)>", "true",
            "logic.AnyBuilder(a=sys.numbers.Nat, b=never)",
            "logic.ExistsBuilder(a=logic.Packed.pair@logic.Packed, b=project)",
            "<proof logic.ExistsBuilder(a=logic.Packed.pair@logic.Packed, b=project)>",
        ])
        self.assertIsNone(result["variableViews"]["erased"]["layout"])
        self.assertEqual(result["variableViews"]["logic.P"]["layout"], "logic.AnyBuilder")
        source = Path(__file__).with_name("layout_example.nod").read_text()
        self.assertEqual(run_source(source)["output"],
                         ["numbers.Nat{}", "numbers.Nat{}", "false", "<proof choice.Choice>", "3"])

    def test_generated_metadata_requires_a_known_static_layout(self):
        source = Path(__file__).with_name("proposition_example.nod").read_text()
        for suffix in (
            "const @@Prop P=logic.P;print(P.a);",
            "const @@Prop P=logic.P;P.B predicate=logic.Functions.always;",
            "print(logic.universal.h);",
            "print((logic.P:@@Prop).a);",
            "logic.P.a=Bool;",
            "class Foreign{}constructor func Foreign() Foreign@logic.P{}",
        ):
            self.reject(source.removesuffix("}\n") + suffix + "\n}")
        result = run_source(source.removesuffix("}\n") + "logic.P.B predicate=logic.Functions.always;print(predicate(NatSuccessor(NatZero())));\n}")
        self.assertEqual(result["output"][-1], "logic.Truth")

    def test_dependent_witness_must_match_its_own_proposition(self):
        source = Path(__file__).with_name("proposition_example.nod").read_text()
        self.reject(source.removesuffix("}\n") + """
            const logic.Packed.pair@logic.Packed falsePacked=logic.Packed.pair(logic.Falsehood,logic.Truth.intro());
        \n}""", "Expected")
        self.reject(source.replace("Some.evidence(packed,Truth.intro())",
                                   "Some.evidence(packed,packed)"), "Expected")
        self.reject(source.replace("Packed.pair@Packed x", "@@Packed x"), "type-only")
        self.reject(source.replace("func evidence(witness,@@H h)", "func evidence(@@H h,witness)"),
                    "dependency order")

    def test_layouts_are_available_to_formal_checks_without_running_effects(self):
        result = run_source((NUMBERS + "check numbers.one;print(1/0);") + "\n}")
        self.assertEqual(result["steps"], 0)
        self.assertEqual(result["objects"], [])
        self.assertEqual(result["theory"]["reports"][0]["type"], "numbers.Successor@numbers.Nat")
        result = run_source('package p{Define T:Type;check T;print(1/0);}\npackage main {import p;}')
        self.assertEqual(result["steps"], 0)
        self.assertEqual(result["output"], ["T : Sort(1)"])


if __name__ == "__main__":
    unittest.main()
