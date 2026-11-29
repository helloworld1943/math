"""Merged sources, schema-directed introductions, and structural method views."""

import unittest
import json
from pathlib import Path

from .language import LanguageError, inspect_stage, run_source


DEPENDENT = """
public class Truth:Prop {}
public constructor func Truth() Truth {}
public class Other:Prop {}
public constructor func Other() Other {}
public class Functions {}
public static func Functions.always(Int x) Prop {return Truth;}
public static func Functions.other(Bool x) Prop {return Other;}
public class AnyBuilder:Sort(2) {
    public const Type a;
    public TypeAlias B=a->Prop;
    public const B b;
}
public constructor func AnyBuilder(a,b) AnyBuilder@Prop {this.a=a;this.b=b;}
public constructor func AnyBuilder.again(a,b) AnyBuilder@Prop {this.a=a;this.b=b;}
public class AnyEvidence {
    public const AnyBuilder@Prop p;
    public TypeAlias H=((x:p.a)->p.b(x));
    const @@H h;
}
public constructor func AnyEvidence(AnyBuilder@Prop p,@@H h) AnyEvidence@p {
    this.p=p;this.h=h;
}
public const AnyBuilder@Prop P1=AnyBuilder(Int,Functions.always);
public const AnyBuilder@Prop P2=AnyBuilder(Bool,Functions.other);
public class IntProofs {public TypeAlias H=((x:P1.a)->P1.b(x));}
public class BoolProofs {public TypeAlias H=((x:P2.a)->P2.b(x));}
public static func H IntProofs.prove {return Truth();}
public static func H BoolProofs.prove {return Other();}
"""


DISPLAY = """
class abstract Display {func text() String;func set(Int value);}
class Box {Int value;}
func Box.text() String {return "box";}
func Box.set(Int differentlyNamed) {this.value=differentlyNamed;}
"""


class FeatureTests(unittest.TestCase):
    def reject(self, source, message=None, sources=None, check_only=False):
        with self.assertRaises(LanguageError) as caught:
            run_source(source, sources, check_only=check_only)
        if message is not None:
            self.assertIn(message, caught.exception.message)
        return caught.exception

    def test_dependent_results_specialize_runtime_types_and_proof_opacity(self):
        result = run_source("package main {" + DEPENDENT + """
            AnyEvidence@P1 first=AnyEvidence(P1,IntProofs.prove);
            AnyEvidence@P2 second=AnyEvidence(P2,BoolProofs.prove);
            @@P1 erased=first;print(first);print(second);print(first==erased);
        }""")
        self.assertEqual(result["output"], [
            "<proof AnyBuilder(a=Int, b=always)>",
            "<proof AnyBuilder(a=Bool, b=other)>", "true",
        ])
        objects = result["objects"]
        self.assertEqual({obj["type"] for obj in objects}, {
            "AnyBuilder(a=Int, b=always)", "AnyBuilder(a=Bool, b=other)",
        })
        self.assertTrue(all(obj["prop"] and obj["fields"] == {} and obj["layout"] == "AnyEvidence"
                            for obj in objects))
        constructor = next(fn for fn in result["functions"] if fn["name"] == "AnyEvidence")
        self.assertEqual(constructor["returns"], "AnyEvidence@p")
        self.assertEqual(constructor["parameters"][1][1], "@@((x:p.a) -> p.b(x))")
        self.assertEqual(next(cls for cls in result["classes"] if cls["name"] == "AnyEvidence")["resultContract"], "p")
        self.assertTrue(all("AnyEvidence" in proposition["evidenceSpecifications"]
                            for proposition in result["generatedPropositions"]))

    def test_dependent_proof_mismatches_are_rejected(self):
        for suffix in (
            "P1 bad=AnyEvidence(P2,BoolProofs.prove);",
            "P1 bad=AnyEvidence(P1,BoolProofs.prove);",
            "P1 bad=AnyEvidence(P1,Truth());",
            "P1 proof=AnyEvidence(P1,IntProofs.prove);print(proof.p);",
            "AnyEvidence@P1 proof=AnyEvidence(P1,IntProofs.prove);print(proof.h);",
            "AnyEvidence@P1 proof=AnyEvidence(P1,IntProofs.prove);proof.Copy();",
            "AnyEvidence@P1 proof=nil;",
            "AnyEvidence@P1 proof=AnyEvidence{};",
            "AnyEvidence@P1 proof;",
            "AnyBuilder@Prop mutable=P1;P1 proof=AnyEvidence(mutable,IntProofs.prove);",
        ):
            with self.subTest(suffix=suffix):
                self.reject("package main {" + DEPENDENT + suffix + "}")

    def test_dependent_field_initialization_is_ordered_complete_and_pure(self):
        for old, new, message in (
            ("this.p=p;this.h=h;", "this.h=h;this.p=p;", "before"),
            ("this.p=p;this.h=h;", "this.p=p;", "uninitialized"),
            ("this.p=p;this.h=h;", "this.p=p;this.h=h;print(1);", "print"),
            ("this.p=p;this.h=h;", "this.p=p;this.h=h;while(true){}", "loop"),
            ("AnyBuilder@Prop p,@@H h", "@@H h,AnyBuilder@Prop p", "dependency order"),
            ("public const AnyBuilder@Prop p", "public AnyBuilder@Prop p", None),
        ):
            source = DEPENDENT.replace(old, new) + "P1 proof=AnyEvidence(P1,IntProofs.prove);"
            with self.subTest(new=new):
                self.reject("package main {" + source + "}", message)

    def test_dependent_result_cannot_use_an_arbitrary_sort_parameter(self):
        self.reject("""package main {
            class Unchecked {public const Int marker;}
            class Evidence {const Unchecked@Prop p;}
            constructor func Evidence(Unchecked@Prop p) Evidence@p {this.p=p;}
        }""", "known immutable generator")
        self.reject("""package main {
            class Evidence {const Prop p;}
            constructor func Evidence(Prop p) Evidence@p {this.p=p;}
        }""", "stable schema-directed")

    def test_evidence_rule_ownership_comes_from_schema_not_binding_site(self):
        library = "package proof {" + DEPENDENT + "}"
        result = run_source("""package main {import proof;
            const proof.AnyBuilder@Prop Local=proof.P1;
            @@Local h=proof.AnyEvidence(Local,proof.IntProofs.prove);print(h);
        }""", {"proof.nod": library})
        self.assertEqual(result["output"], ["<proof proof.AnyBuilder(a=Int, b=always)>"])
        self.reject("""package main {import proof;
            class Foreign {const proof.AnyBuilder@Prop p;}
            constructor func Foreign(proof.AnyBuilder@Prop p) Foreign@p {this.p=p;}
        }""", "schema's package", {"proof.nod": library})

    def test_result_contract_alpha_conversion_and_irrelevant_arguments(self):
        source = DEPENDENT + """
            public constructor func AnyEvidence.again(Int unused,AnyBuilder@Prop q,@@H h) AnyEvidence@q {
                this.p=q;this.h=h;
            }
            public constructor func AnyEvidence.extra(AnyBuilder@Prop irrelevant,AnyBuilder@Prop q,@@H h) AnyEvidence@q {
                this.p=q;this.h=h;
            }
            P1 first=AnyEvidence(P1,IntProofs.prove);
            P2 second=AnyEvidence.again(7,P2,BoolProofs.prove);print(first);print(second);
        """
        result = run_source("package main {" + source + "}")
        self.assertEqual(len(result["output"]), 2)
        evidence = next(cls for cls in result["classes"] if cls["name"] == "AnyEvidence")
        self.assertEqual(evidence["resultContract"], "p")
        self.assertEqual(evidence["semanticResults"], ["p"])

    def test_fixed_result_contracts_use_conversion_not_constructor_parameter_lists(self):
        result = run_source("""package main {
            Define T:Type;TypeAlias Alias=T;class Layout {}
            constructor func Layout() Layout@T {}
            constructor func Layout.alternative(Int unused) Layout@Alias {}
            @@T first=Layout();@@Alias second=Layout.alternative(9);print(first==second);
        }""")
        self.assertEqual(result["output"], ["false"])
        self.assertEqual(result["classes"][0]["resultContract"], "T")
        self.reject("""package main {
            Define A:Type;Define B:Type;class Layout {}
            constructor func Layout() Layout@A {}
            constructor func Layout.other(Int unused) Layout@B {}
        }""", "one result contract")
        self.reject("package main {" + DEPENDENT + """
            class Fixed {}
            constructor func Fixed() Fixed@P1 {}
            constructor func Fixed.other() Fixed@P2 {}
        }""", "one result contract")

    def test_dependent_contracts_cannot_change_the_relevant_schema_field(self):
        source = DEPENDENT.replace("public const AnyBuilder@Prop p;",
                                   "public const AnyBuilder@Prop p;public const AnyBuilder@Prop other;")
        source = source.replace("this.p=p;this.h=h;", "this.p=p;this.other=p;this.h=h;")
        source += """
            public constructor func AnyEvidence.different(AnyBuilder@Prop p,AnyBuilder@Prop other,@@H h) AnyEvidence@other {
                this.p=p;this.other=other;this.h=h;
            }
        """
        self.reject("package main {" + source + "}", "one result contract")

    def test_structural_method_dispatch_storage_arguments_returns_and_aliases(self):
        result = run_source("package main {" + DISPLAY + """
            class Holder {Display value;}
            class Functions {}
            static func Functions.pass(Display value) Display {return value;}
            Box box=Box{value:1};
            Display first=box;@@Display second=Functions.pass(box);
            Holder holder=Holder{value:box};
            first.set(9);print(second.text());print(box.value);
            print(first==box);print(box==second);print(holder.value==first);
        }""")
        self.assertEqual(result["output"], ["box", "9", "true", "true", "true"])
        self.assertEqual(result["variables"]["box"]["object"], result["variables"]["first"]["object"])
        required = next(cls for cls in result["classes"] if cls["name"] == "Display")
        self.assertTrue(required["abstract"])
        self.assertEqual(required["fields"], [])
        setter = next(method for method in required["requiredMethods"] if method["name"] == "set")
        self.assertIsNone(setter["returns"])

    def test_abstract_receiver_is_evaluated_once_before_arguments(self):
        result = run_source("package main {" + DISPLAY + """
            Box original=Box{value:1};Box current=original;Int calls=0;
            class Functions {}
            static func Functions.receiver() Display {calls=calls+1;return current;}
            static func Functions.argument() Int {current=Box{value:5};return 8;}
            Functions.receiver().set(Functions.argument());
            print(calls);print(original.value);print(current.value);
        }""")
        self.assertEqual(result["output"], ["1", "8", "5"])

    def test_structural_method_errors_and_view_abstraction(self):
        for body, message in (
            ("class X{}X x=X{};Display d=x;", "text"),
            ('class X{}func X.text(Int x) String{return "x";}X x=X{};Display d=x;', "text"),
            ('class X{}func X.text() Int{return 1;}X x=X{};Display d=x;', "text"),
            ('class X{}static func X.text() String{return "x";}X x=X{};Display d=x;', "text"),
            ("Box x=Box{value:1};Display d=x;print(d.value);", "field"),
            ("Box x=Box{value:1};Display d=x;d.Copy();", "method"),
            ("Display d;", "Abstract"),
            ("@@Display d=nil;", "Abstract"),
            ("Display d=Display{};", "Abstract"),
            ("Display d=Display(nil);", "Abstract"),
            ("constructor func Display() Display{}", "abstract"),
            ("class Holder{Display d;}Holder h;", "Abstract"),
        ):
            with self.subTest(body=body):
                self.reject("package main {" + DISPLAY + body + "}", message)

    def test_abstract_body_and_parameter_signatures_are_checked(self):
        for member in ("Int field;", "constructor func Display() Display{}", "func text() String{}",
                       "TypeAlias N=Missing;", "func bad(Int->Int f);"):
            self.reject("package main {class abstract Display{" + member + "}}")
        self.reject("""package main {
            class abstract Contract {func take(Int value) Bool;}
            class X{}func X.take(Bool value) Bool{return value;}
            Contract c=X{};
        }""", "take")
        self.reject("package main {public class abstract Display{TypeAlias Hidden=String;public func text() Hidden;}}",
                    "private")
        self.reject("package main {class abstract Display{}class X{}X@Display value=X{};}", "not @")
        self.reject('package main {class abstract Display{func text() String;}func Display.text() String{return "x";}}',
                    "not instance implementations")

    def test_structural_method_variance_checks_actual_types(self):
        result = run_source("""package main {
            class abstract Read {func text() String;}
            class Value{}func Value.text() String{return "value";}
            class abstract Transform {func apply(Value input) Read;}
            class Worker{}func Worker.apply(Read input) Value{return Value{};}
            Transform view=Worker{};Value input=Value{};
            print(view.apply(input).text());
        }""")
        self.assertEqual(result["output"], ["value"])
        self.reject("""package main {
            class abstract Read {func text() String;}
            class Value{}func Value.text() String{return "value";}
            class abstract Transform {func apply(Read input) Read;}
            class Worker{}func Worker.apply(Value input) Value{return Value{};}
            Transform view=Worker{};
        }""", "apply")

    def test_public_structural_requirements_need_public_implementations(self):
        sources = {"types.nod": """package types {
            public class abstract Display {public func text() String;}
            public class X {}
            func X.text() String{return "hidden";}
        }"""}
        self.reject("package main {import types;types.Display d=types.X{};}", "text", sources)
        sources["types.nod"] = sources["types.nod"].replace("func X.text", "public func X.text")
        self.assertEqual(run_source("package main {import types;types.Display d=types.X{};print(d.text());}",
                                    sources)["output"], ["hidden"])
        self.reject("""package main {
            class abstract Public {public func text() String;}
            class X{}func X.text() String{return "hidden";}Public d=X{};
        }""", "public method")

    def test_interfaces_can_be_structurally_related_and_recursive(self):
        result = run_source("""package main {
            class abstract A {func text() String;}
            class abstract B {func text() String;}
            class X{}func X.text() String{return "x";}
            A a=X{};B b=a;print(b.text());print(a==b);
            class abstract Chain {func next() Chain;}
            class Link{}func Link.next() Link{return this;}
            Chain c=Link{};print(c==c.next());
        }""")
        self.assertEqual(result["output"], ["x", "true", "true"])

    def test_empty_interface_only_accepts_ordinary_objects_not_scalars_or_proofs(self):
        result = run_source("package main {class abstract Object{}class X{}X x=X{};Object view=x;print(view==x);}")
        self.assertEqual(result["output"], ["true"])
        for value in ("1", "true", '"text"', "Truth()"):
            self.reject("package main {class abstract Object{}class Truth:Prop{}constructor func Truth() Truth{}"
                        "Object view=" + value + ";}")
        self.reject("package main {" + DEPENDENT + "class abstract Object{}Object view=P1;}", "ordinary object")
        self.reject("package main {" + DEPENDENT + """
            class abstract Display{func text() String;}
            func AnyBuilder.text() String{return "metadata";}
            Display view=P1;
        }""", "ordinary object")
        result = run_source("""package main {
            class abstract Object{}Define T:Type;class Layout{}
            constructor func Layout() Layout@T{}
            @@T value=Layout();Object view=value;print(value==view);
        }""")
        self.assertEqual(result["output"], ["true"])
        self.reject("""package main {
            Define T:Type;class Layout{}constructor func Layout() Layout@T{}
            func Layout.self() Layout{return this;}
            class abstract View{func self() Layout;}
            View view=Layout();
        }""", "own semantic type")

    def test_initialization_dependencies_are_merged_and_filename_order_is_stable(self):
        sources = {
            "z.nod": "package chain {Int g=Functions.q();Int c=b+1;}",
            "a.nod": """package chain {
                public Int z=Functions.g();Int q=Functions.c();Int b=1;
                class Functions {}
                static func Functions.c() Int{return c+1;}
                static func Functions.q() Int{return q+1;}
                static func Functions.g() Int{return g+1;}
            }""",
        }
        for supplied in (sources, dict(reversed(list(sources.items())))):
            result = run_source("package main {import chain;print(chain.z);}", supplied)
            self.assertEqual([entry["name"] for entry in result["initializationOrder"]], ["b", "c", "q", "g", "z"])
            self.assertEqual(result["output"], ["5"])
            self.assertEqual(set(result["fileGraphs"]), {"main.nod", "a.nod", "z.nod"})
            self.assertEqual(set(result["packageGraphs"]), {"main", "chain"})
            ids = set()
            for filename, graph in result["fileGraphs"].items():
                current = {node["id"] for node in graph["nodes"] if node["id"] != 0}
                self.assertTrue(ids.isdisjoint(current))
                ids.update(current)
                positions = {node["id"]: node["position"] for node in graph["nodes"]}
                for node in graph["nodes"]:
                    self.assertTrue(all(positions[target] < node["position"] for target in node["outputs"]))
                    if node["id"]:
                        self.assertEqual(node["file"], filename)
                    if node["token"]:
                        self.assertEqual(node["package"], "main" if filename == "main.nod" else "chain")
            self.assertTrue(all(entry["file"] in sources for entry in result["initializationOrder"]))
            self.assertEqual([entry["phase"] for entry in result["executionOrder"]], ["initialize"] * 5 + ["execute"])

    def test_initializers_run_before_sequential_statements_and_mutation_is_shared(self):
        result = run_source("""package main {
            Int first=1;print(first);Int second=first;first=9;print(second);print(first);
            class Functions{}static func Functions.read() Int{return first;}
            print(Functions.read());
        }""")
        self.assertEqual(result["output"], ["1", "1", "9", "9"])
        result = run_source("package main {Int a=b;Int b;print(a);print(b);}")
        self.assertEqual([entry["name"] for entry in result["initializationOrder"]], ["b", "a"])
        self.assertEqual(result["output"], ["0", "0"])

    def test_constructor_bodies_and_declared_types_supply_initialization_dependencies(self):
        result = run_source("""package main {
            class Cell{const Int value;}
            constructor func Cell() Cell{this.value=Functions.read();}
            class Functions{}static func Functions.read() Int{return b;}
            Cell object=Cell();Int b=2;print(object.value);
        }""")
        self.assertEqual([entry["name"] for entry in result["initializationOrder"]], ["b", "object"])
        self.assertEqual(result["output"], ["2"])
        result = run_source("""package main {
            class Cell{T value;}Cell object=Cell{value:3};const Type T=Int;print(object.value);
        }""")
        self.assertEqual([entry["name"] for entry in result["initializationOrder"]], ["T", "object"])
        self.assertEqual(result["output"], ["3"])

    def test_imported_initialization_once_and_orphans_only_typechecked(self):
        sources = {
            "shared.nod": 'package shared{public Int n=1;print("shared");}',
            "left.nod": 'package left{import shared;print("left");}',
            "right.nod": 'package right{import shared;print("right");}',
            "orphan.nod": 'package orphan{print("orphan");}',
        }
        result = run_source('package main{import left;import right;print("main");}', sources)
        self.assertEqual(result["output"], ["shared", "left", "right", "main"])
        self.assertIn("orphan", result["packageGraphs"])
        sources["orphan.nod"] = "package orphan{Int bad=true;}"
        error = self.reject("package main{import left;}", sources=sources)
        self.assertEqual(error.as_dict()["file"], "orphan.nod")

    def test_true_initialization_cycles_and_import_cycles_report_sources(self):
        for source in (
            "package main{Int a=a;}",
            "package main{Int a=b;Int b=a;}",
            "package main{Int a=F.read();Int b=a;class F{}static func F.read() Int{return b;}}",
        ):
            self.reject(source, "Cyclic variable initialization")
        error = self.reject("package main{import p;}", "Cyclic variable initialization", {
            "a.nod": "package p{Int a=b;}",
            "b.nod": "package p{Int b=a;}",
        })
        self.assertIn("a.nod", error.message)
        self.assertIn("b.nod", error.message)
        self.reject("package main{import a;}", "Cyclic package", {
            "a.nod": "package a{import b;Int x=b.y;}",
            "b.nod": "package b{import a;public Int y=a.x;}",
        })
        self.reject("package main{import a.child;}", "Cyclic package", {
            "parent.nod": "package a{import a.child;}",
            "child.nod": "package a.child{}",
        })

    def test_recursive_functions_are_not_initialization_cycles(self):
        result = run_source("""package main {
            Int result=Functions.even(6);
            class Functions{}
            static func Functions.even(Int n) Int{if(n==0){return 1;}else{return Functions.odd(n-1);}}
            static func Functions.odd(Int n) Int{if(n==0){return 0;}else{return Functions.even(n-1);}}
            print(result);
        }""")
        self.assertEqual(result["output"], ["1"])

    def test_main_ownership_and_mandatory_blocks_are_separate_from_package_merge(self):
        for source, sources in (
            ("", {}),
            ("package library{}", {}),
            ("package main{}package main{}", {}),
            ("package main{}", {"other.nod": "package main{}"}),
            ("package lib{}", {"other.nod": "package main{}"}),
        ):
            self.reject(source, "package main", sources)
        for source in ("Int n=1;", "package main;Int n=1;", "package p{}print(1);"):
            self.assertEqual(self.reject(source).stage, "syntax")
        self.assertEqual(run_source("package main{}")["output"], [])
        self.assertIn("nodes", inspect_stage("package library{}", syntax=True))
        result = run_source("package library{public class A{}}", {"second.nod": "package library{public class B{}}"},
                            check_only=True)
        self.assertEqual(result["output"], [])
        self.assertEqual(len(result["classes"]), 2)
        self.reject("package main{import p;}", "Duplicate", {
            "one.nod": "package p{class A{}}", "two.nod": "package p{class A{}}",
        })
        self.reject("package main{import p;}", "missing exact import")
        self.reject("package main{}", sources={"../file.nod": "package p{}"})
        self.reject("package main{}", sources={"sys.nod": "package sys.numbers{}"})

    def test_unknown_callbacks_and_abstract_initializer_dispatch_are_explicit(self):
        self.reject("""package main {
            class F{TypeAlias Callback=Int->Int;}
            static func F.dynamic(Bool b) Callback{if(b){return F.one;}else{return F.two;}}
            static func F.one(Int x) Int{return x;}static func F.two(Int x) Int{return x+1;}
            F.Callback f=F.dynamic(true);Int n=f(1);
        }""", "unknown callback")
        self.reject("package main {" + DISPLAY + 'Display d=Box{value:1};String s=d.text();}', "abstract dispatch")

    def test_combined_features_share_the_same_checker(self):
        source = "package main {" + DEPENDENT + DISPLAY + """
            import_value:Missing;
        }"""
        # Imports occur at the beginning of their package block; no hidden source loading.
        self.reject(source)
        result = run_source("package main {import values;" + DEPENDENT + DISPLAY + """
            P1 proof=AnyEvidence(P1,IntProofs.prove);
            Display view=Box{value:values.n};view.set(7);print(view.text());print(proof);
        }""", {
            "first.nod": "package values{public Int n=next+1;}",
            "second.nod": "package values{Int next=2;}",
        })
        self.assertEqual(result["output"], ["box", "<proof AnyBuilder(a=Int, b=always)>"])
        self.assertEqual([entry["name"] for entry in result["initializationOrder"][:2]], ["next", "n"])

    def test_complete_feature_assets(self):
        root = Path(__file__).parent
        dependent = run_source((root / "any_evidence_example.nod").read_text())
        self.assertEqual(dependent["output"], [
            "<proof AnyBuilder(a=Int, b=truth)>", "<proof AnyBuilder(a=Bool, b=another)>",
        ])
        abstract = run_source((root / "abstract_example.nod").read_text())
        self.assertEqual(abstract["output"], ["box", "9", "true"])
        example = json.loads((root / "package_dependency_example.json").read_text())
        merged = run_source(example["source"], example["sources"])
        self.assertEqual(merged["output"], ["merged", "5", "<proof evidence.AnyBuilder(a=Int, b=always)>",
                                          "<proof evidence.AnyBuilder(a=Bool, b=other)>"])
        self.assertEqual([entry["name"] for entry in merged["initializationOrder"] if entry["package"] == "chain"],
                         ["b", "c", "q", "g", "z"])


if __name__ == "__main__":
    unittest.main()
