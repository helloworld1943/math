import unittest

from .language import LanguageError, parse, run_source
from .runtime import World


SCHEMA = """
public class Functions{}

class Truth:Prop {}
constructor func Truth.intro() Truth {}
class Impossible:Prop {}
class Any:Sort(2) {
    const A:Type;
    TypeAlias B =A->Prop;const b:B;
}
constructor func Any.intro(A a,B b) Any@Prop {
    this.A=a;
    this.b=b;
}
static func Functions.always(Int n) Prop { return Truth; }
static func Functions.never(Int n) Prop { return Impossible; }
"""

EVIDENCE = """
const Any@Prop P=Any.intro(Int,Functions.always);
class Evidence:P {
    TypeAlias H =((x:P.A)->P.b(x));const h:H;
}
constructor func Evidence.intro(h) Evidence { this.h=h; }
static func Functions.proof(Int n) Truth { return Truth.intro(); }
"""

QUANTIFIERS = """
public class Functions{}

class Truth:Prop{}
constructor func Truth() Truth {}
class Another:Prop{}
constructor func Another() Another {}
class Falsehood:Prop{}
class Any:Sort(2){const A:Type;TypeAlias B =A->Prop;const b:B;}
constructor func Any(A a,B b) Any@Prop{this.A=a;this.b=b;}
class Exists:Sort(2){const A:Type;TypeAlias B =A->Prop;const b:B;}
constructor func Exists(A a,B b) Exists@Prop{this.A=a;this.b=b;}
static func Functions.always(Int n) Prop{return Truth;}
static func Functions.never(Int n) Prop{return Falsehood;}
static func Functions.proof(Int n) Truth{return Truth();}
static func Functions.boolProof(Bool b) Truth{return Truth();}
"""

UNIVERSAL = """
const Any@Prop All=Any(Int,Functions.always);
class AllEvidence:All{TypeAlias H =((x:All.A)->All.b(x));const h:H;}
constructor func AllEvidence(H h) AllEvidence {this.h=h;}
static func H AllEvidence.prove{return Truth();}
"""

EXISTENTIAL = """
const Exists@Prop Some=Exists(Int,Functions.always);
class SomeEvidence:Some{const witness:Some.A;TypeAlias H =Some.b(witness);const h:H;}
constructor func SomeEvidence(Some.A witness,H h) SomeEvidence@Some {this.witness=witness;this.h=h;}
"""


class GeneratedPropositionTests(unittest.TestCase):
    def reject(self, source, message=None, packages=None):
        with self.assertRaises(LanguageError) as caught:
            run_source(source, packages)
        self.assertEqual(caught.exception.stage, "type")
        if message:
            self.assertIn(message, caught.exception.message)
        return caught.exception

    def test_explicit_generator_and_object_constructor_have_different_results(self):
        source = "package main {" + (SCHEMA + """
            class Pair { const Int a; const Int b; }
            constructor func Pair.make(a,b) Pair { this.a=a;this.b=b; }
            Pair object=Pair.make(1,2);
            const Any@Prop P=Any.intro(Int,Functions.always);
            print(P);print(object.a);
        """) + "\n}"
        result = run_source(source)
        generator = next(fn for fn in result["functions"] if fn["name"] == "Any.intro")
        ordinary = next(fn for fn in result["functions"] if fn["name"] == "Pair.make")
        self.assertTrue(generator["generator"])
        self.assertEqual(generator["returns"], "Any@Sort(0)")
        self.assertFalse(ordinary["generator"])
        self.assertEqual(ordinary["returns"], "Pair")
        self.assertEqual(result["output"], ["Any(A=Int, b=always)", "1"])
        self.assertNotIn("Any", [obj["type"] for obj in result["objects"]])

    def test_constructor_result_annotations_accept_own_targets_and_numeric_prop(self):
        result = run_source('package main {\n            class Truth:Prop{}constructor func Truth() Truth {}\n            class Functions{}\n            static func Functions.always(Int n) Prop{return Truth;}\n            class Any:Sort(2){const A:Type;TypeAlias B =A->Prop;const b:B;}\n            constructor func Any.intro(A a,B b) Any@Sort(0){this.A=a;this.b=b;}\n            class Cell{Int value;}\n            constructor func Cell(value) Cell{this.value=value;}\n            const Any@Prop P=Any.intro(Int,Functions.always);\n            Cell c=Cell(4);\n            print(P.b(Int(1)));print(c.value);\n        \n}')
        self.assertEqual(result["output"], ["Truth", "4"])
        program = parse('package main {\n            class Truth:Prop{}constructor func Truth() Truth{}\n            class Cell{Int value;}constructor func Cell(value) Cell{this.value=value;}\n        \n}')
        constructors = [node for node in program.items() if program.description(node).kind == "constructor"]
        self.assertTrue(all(len(program.description(node).children) == 4 for node in constructors))
        self.assertTrue(all(program.description(program.description(node).children[2]).kind == "named_type"
                            for node in constructors))
        self.assertFalse(any(node["kind"] in {"constructor_result", "constructor_name", "constructor_owner", "procedure"}
                             for node in result["nodes"]))
        self.assertTrue(any(node["kind"] == "sort_type" for node in result["nodes"]))
        self.assertTrue(any(node["kind"] == "named_type" for node in result["nodes"]))

    def test_evidence_result_accepts_explicit_generated_target_or_builder_alias(self):
        for result_type in ("Evidence@P", "Evidence"):
            with self.subTest(result_type=result_type):
                source = SCHEMA + EVIDENCE.replace("intro(h) Evidence", f"intro(h) {result_type}")
                result = run_source("package main {" + (source + "P h=Evidence.intro(Functions.proof);print(h);") + "\n}")
                self.assertEqual(result["output"], ["<proof Any(A=Int, b=always)>"])
                constructor = next(fn for fn in result["functions"] if fn["name"] == "Evidence.intro")
                self.assertEqual(constructor["returns"], "Evidence@Any(A=Int, b=always)")
        self.reject("package main {" + (SCHEMA + EVIDENCE.replace("intro(h) Evidence", "intro(h) Any")) + "\n}", "constructor result")
        self.reject("package main {" + (SCHEMA + EVIDENCE.replace("intro(h) Evidence", "intro(h) P")) + "\n}", "preserve its layout")
        self.reject("package main {" + (SCHEMA + EVIDENCE.replace("intro(h) Evidence", "intro(h) Evidence@Prop")) + "\n}", "data specification")

    def test_schema_proposition_and_proof_are_three_distinct_typing_roles(self):
        source = "package main {" + (SCHEMA + EVIDENCE + "P h=Evidence.intro(Functions.proof);print(h);") + "\n}"
        result = run_source(source)
        schema = next(class_spec for class_spec in result["classes"] if class_spec["name"] == "Any")
        builder = next(class_spec for class_spec in result["classes"] if class_spec["name"] == "Evidence")
        self.assertEqual(schema["sort"], 2)
        self.assertIsNone(schema["evidenceTarget"])
        self.assertEqual(builder["evidenceTarget"], "Any(A=Int, b=always)")
        self.assertEqual(result["variables"]["P"], {"typeValue": "Any(A=Int, b=always)"})
        self.assertEqual(result["objects"][0]["type"], "Any(A=Int, b=always)")
        self.assertTrue(result["objects"][0]["prop"])
        self.assertEqual(result["objects"][0]["fields"], {})
        self.assertEqual(result["output"], ["<proof Any(A=Int, b=always)>"])
        self.reject("package main {" + (SCHEMA + "Any object=Any.intro(Int,Functions.always);") + "\n}", "Expected Any")
        self.reject("package main {" + (SCHEMA + EVIDENCE + "Prop h=Evidence.intro(Functions.proof);") + "\n}", "Expected Sort(0)")

    def test_generator_constructs_a_statement_even_when_no_evidence_exists(self):
        result = run_source("package main {" + (SCHEMA + "const Any@Prop P=Any.intro(Int,Functions.never);print(P);") + "\n}")
        self.assertEqual(result["output"], ["Any(A=Int, b=never)"])
        self.assertEqual(result["objects"], [])
        self.assertEqual(len(result["generatedPropositions"]), 1)
        self.assertEqual(result["generatedPropositions"][0]["evidenceSpecifications"], [])

    def test_unnamed_generators_and_evidence_constructors_keep_their_distinct_results(self):
        result = run_source("package main {" + (QUANTIFIERS + UNIVERSAL + EXISTENTIAL + """
            All universal=AllEvidence(AllEvidence.prove);
            Some existential=SomeEvidence(Int(3),Truth());
            print(universal);print(existential);
        """) + "\n}")
        self.assertEqual(result["output"], [
            "<proof Any(A=Int, b=always)>", "<proof Exists(A=Int, b=always)>",
        ])
        generators = [fn for fn in result["functions"] if fn["generator"]]
        self.assertEqual({fn["name"] for fn in generators}, {"Any", "Exists"})
        self.assertTrue(all(fn["unnamed"] and fn["returns"] == fn["owner"] + "@Sort(0)" for fn in generators))
        evidence = next(fn for fn in result["functions"] if fn["name"] == "SomeEvidence")
        self.assertEqual(evidence["returns"], "SomeEvidence@Exists(A=Int, b=always)")
        self.assertEqual(evidence["parameters"], [("witness", "Int"), ("h", "Truth")])

    def test_unnamed_generator_and_named_alternative_have_equal_information(self):
        result = run_source("package main {" + (QUANTIFIERS + UNIVERSAL + """
            constructor func Any.alternative(A a,B b) Any@Prop{this.A=a;this.b=b;}
            const Any@Prop Other=Any.alternative(Int,Functions.always);
            All h=AllEvidence(AllEvidence.prove);
            Other same=h;print(All==Other);
        """) + "\n}")
        self.assertEqual(result["output"], ["true"])
        self.assertEqual(len(result["generatedPropositions"]), 1)

    def test_universal_introduction_requires_a_function_not_one_proof(self):
        self.reject("package main {" + (QUANTIFIERS + UNIVERSAL + "All wrong=AllEvidence(Truth());") + "\n}", "Expected")
        self.reject("package main {" + (QUANTIFIERS + UNIVERSAL + "All wrong=AllEvidence(Functions.boolProof);") + "\n}", "Expected")

    def test_existential_introduction_requires_both_witness_and_matching_proof(self):
        for arguments in ("", "Int(3)", "true,Truth()", "Int(3),Another()", "Int(3),Functions.proof"):
            with self.subTest(arguments=arguments):
                self.reject("package main {" + (QUANTIFIERS + EXISTENTIAL + f"Some wrong=SomeEvidence({arguments});") + "\n}")

    def test_quantifiers_can_be_formed_for_an_uninhabited_predicate(self):
        result = run_source("package main {" + (QUANTIFIERS + """
            const Any@Prop AllFalse=Any(Int,Functions.never);
            const Exists@Prop SomeFalse=Exists(Int,Functions.never);
            print(AllFalse);print(SomeFalse);
        """) + "\n}")
        self.assertEqual(result["output"], ["Any(A=Int, b=never)", "Exists(A=Int, b=never)"])
        self.assertEqual(result["objects"], [])
        self.assertTrue(all(not p["evidenceSpecifications"] for p in result["generatedPropositions"]))
        self.reject("package main {" + (QUANTIFIERS + UNIVERSAL.replace("Functions.always", "Functions.never") +
                    "All wrong=AllEvidence(AllEvidence.prove);") + "\n}", "Expected")
        self.reject("package main {" + (QUANTIFIERS + EXISTENTIAL.replace("Functions.always", "Functions.never") +
                    "Some wrong=SomeEvidence(Int(3),Truth());") + "\n}", "Expected")

    def test_any_and_exists_are_different_propositions_even_with_identical_metadata(self):
        self.reject("package main {" + (QUANTIFIERS + UNIVERSAL + EXISTENTIAL +
                    "Some e=SomeEvidence(Int(3),Truth());All wrong=e;") + "\n}", "Expected")
        self.assertEqual(run_source("package main {" + (QUANTIFIERS + UNIVERSAL + EXISTENTIAL + "print(All==Some);") + "\n}")["output"], ["false"])

    def test_existential_witnesses_do_not_change_the_target_proposition(self):
        result = run_source("package main {" + (QUANTIFIERS + EXISTENTIAL + """
            Some first=SomeEvidence(Int(3),Truth());
            Some second=SomeEvidence(Int(4),Truth());
            print(first==second);print(first);print(second);
        """) + "\n}")
        self.assertEqual(result["output"], [
            "false", "<proof Exists(A=Int, b=always)>", "<proof Exists(A=Int, b=always)>",
        ])
        self.assertEqual({obj["type"] for obj in result["objects"]}, {"Exists(A=Int, b=always)"})

    def test_quantifier_predicates_can_depend_on_the_actual_class_argument(self):
        source = QUANTIFIERS + """
            class Packed{const p:Prop;const h:p;}
            constructor func Packed(p,h) Packed {this.p=p;this.h=h;}
            static func Functions.project(Packed x) Prop{return x.p;}
            const Any@Prop All=Any(Packed,Functions.project);
            class AllEvidence:All{TypeAlias H =((x:All.A)->All.b(x));const h:H;}
            constructor func AllEvidence(H h) AllEvidence {this.h=h;}
static func H AllEvidence.prove{return x.h;}
            static func Functions.constantProof(Packed x) Truth{return Truth();}
            const Exists@Prop Some=Exists(Packed,Functions.project);
            class SomeEvidence:Some{const witness:Some.A;TypeAlias H =Some.b(witness);const h:H;}
            constructor func SomeEvidence(Some.A witness,H h) SomeEvidence@Some{this.witness=witness;this.h=h;return this;}
            const Packed first=Packed(Truth,Truth());
            const Packed second=Packed(Another,Another());
        """
        result = run_source("package main {" + (source + """
            All universal=AllEvidence(AllEvidence.prove);
            Some a=SomeEvidence(first,Truth());
            Some b=SomeEvidence(second,Another());
            print(All.b(first));print(All.b(second));
            print(Some.b(first));print(Some.b(second));
            print(universal);print(a);print(b);
        """) + "\n}")
        self.assertEqual(result["output"], [
            "Truth", "Another", "Truth", "Another", "<proof Any(A=Packed, b=project)>",
            "<proof Exists(A=Packed, b=project)>", "<proof Exists(A=Packed, b=project)>",
        ])
        self.reject("package main {" + (source + "Some wrong=SomeEvidence(second,Truth());") + "\n}", "Expected")
        colon = source.replace("Some.A witness", "witness:Some.A")
        self.assertEqual(run_source("package main {" + (colon + "Some h=SomeEvidence(second,Another());print(h);") + "\n}")["output"],
                         ["<proof Exists(A=Packed, b=project)>"])
        self.reject("package main {" + (colon + "Some wrong=SomeEvidence(second,Truth());") + "\n}", "Expected")
        self.reject("package main {"+source.replace("Some.A witness,H h", "H h,Some.A witness")+"\n}", "dependency order")
        with self.assertRaises(LanguageError) as caught:
            parse(source.replace("Some.A witness,H h", "witness Some.A,H h"))
        self.assertEqual(caught.exception.stage, "syntax")
        self.reject("package main {" + (source + "All wrong=AllEvidence(Functions.constantProof);") + "\n}", "Expected")
        self.reject("package main {" + (source + "Packed wrong=Packed(Another,Truth());") + "\n}", "Expected")

    def test_unnamed_quantifier_constructors_cannot_bypass_totality_or_proof_opacity(self):
        self.reject("package main {" + (QUANTIFIERS + UNIVERSAL +
                    "static func Functions.loop(Int n) Truth{return Functions.loop(n);}All wrong=AllEvidence(Functions.loop);") + "\n}", "Recursive")
        self.reject("package main {" + (QUANTIFIERS + UNIVERSAL +
                    "All h=AllEvidence(AllEvidence.prove);print(h.h);") + "\n}", "Unknown field")
        self.reject("package main {" + (QUANTIFIERS + EXISTENTIAL +
                    "Some h=SomeEvidence(Int(3),Truth());print(h.witness);") + "\n}", "Unknown field")
        for suffix in ("Some h;", "Some h=nil;", "Some h=SomeEvidence{};"):
            self.reject("package main {" + (QUANTIFIERS + EXISTENTIAL + suffix) + "\n}")

    def test_evidence_constructor_uses_the_particular_target_not_a_new_class_type(self):
        result = run_source("package main {" + (SCHEMA + EVIDENCE + """
            P h=Evidence.intro(Functions.proof);
            Evidence also=Evidence.intro(Functions.proof);
            print(h);print(also);
        """) + "\n}")
        constructor = next(fn for fn in result["functions"] if fn["name"] == "Evidence.intro")
        self.assertEqual(constructor["returns"], "Evidence@Any(A=Int, b=always)")
        self.assertEqual(constructor["parameters"], [("h", "((x:Int) -> Truth)")])
        self.assertEqual({obj["type"] for obj in result["objects"]}, {"Any(A=Int, b=always)"})

    def test_metadata_is_readable_on_the_proposition_not_on_its_proof(self):
        result = run_source("package main {" + (SCHEMA + EVIDENCE + """
            print(P.A);print(P.b(Int(3)));
            P h=Evidence.intro(Functions.proof);
        """) + "\n}")
        self.assertEqual(result["output"], ["Int", "Truth"])
        self.reject("package main {" + (SCHEMA + EVIDENCE + "P h=Evidence.intro(Functions.proof);print(h.A);") + "\n}", "Unknown field")
        self.reject("package main {" + (SCHEMA + EVIDENCE + "P h=Evidence.intro(Functions.proof);print(h.h);") + "\n}", "Unknown field")

    def test_evidence_is_checked_against_the_generated_predicate(self):
        self.reject("package main {" + (SCHEMA + EVIDENCE + "static func Functions.wrong(Int n) Bool{return true;}P h=Evidence.intro(Functions.wrong);") + "\n}", "Expected")
        self.reject("package main {" + (SCHEMA + """
            const Any@Prop P=Any.intro(Int,Functions.never);
            class Evidence:P { TypeAlias H =((x:P.A)->P.b(x));const h:H; }
            constructor func Evidence.intro(h) Evidence {this.h=h;}
            static func Functions.wrong(Int n) Truth{return Truth.intro();}
            P h=Evidence.intro(Functions.wrong);
        """) + "\n}", "Expected")

    def test_different_domains_or_predicates_produce_different_target_types(self):
        self.reject("package main {" + (SCHEMA + EVIDENCE + """
            const Any@Prop Other=Any.intro(Int,Functions.never);
            P h=Evidence.intro(Functions.proof);
            Other wrong=h;
        """) + "\n}", "Expected")
        result = run_source("package main {" + (SCHEMA + """
            static func Functions.onBool(Bool b) Prop{return Truth;}
            const Any@Prop Natural=Any.intro(Int,Functions.always);
            const Any@Prop Boolean=Any.intro(Bool,Functions.onBool);
            print(Natural==Boolean);
        """) + "\n}")
        self.assertEqual(result["output"], ["false"])

    def test_equal_information_from_different_constructors_is_semantically_equal(self):
        result = run_source("package main {" + (SCHEMA + EVIDENCE + """
            constructor func Any.alternative(A a,B b) Any@Prop {this.A=a;this.b=b;}
            const Any@Prop Again=Any.alternative(Int,Functions.always);
            P h=Evidence.intro(Functions.proof);
            Again reused=h;
            print(P==Again);
        """) + "\n}")
        self.assertEqual(result["output"], ["true"])
        self.assertEqual(len(result["generatedPropositions"]), 1)
        program = parse('package main {Int x=1;Int y=1;\n}')
        literals = [node for node, info in program.descriptions.items() if info.kind == "integer"]
        self.assertIsNot(literals[0], literals[1])

    def test_alpha_equivalent_predicates_do_not_require_node_identity(self):
        result = run_source("package main {" + (SCHEMA + """
            static func Functions.renamed(Int k) Prop{return Truth;}
            const Any@Prop P=Any.intro(Int,Functions.always);
            const Any@Prop Q=Any.intro(Int,Functions.renamed);
            class Evidence:P { TypeAlias H =((x:P.A)->P.b(x));const h:H; }
            constructor func Evidence.intro(h) Evidence {this.h=h;}
            static func Functions.proof(Int k) Truth{return Truth.intro();}
            P h=Evidence.intro(Functions.proof);Q same=h;print(P==Q);
        """) + "\n}")
        self.assertEqual(result["output"], ["true"])

    def test_multiple_evidence_constructors_target_the_same_proposition(self):
        result = run_source("package main {" + (SCHEMA + EVIDENCE + """
            constructor func Evidence.other(h) Evidence {this.h=h;return this;}
            P a=Evidence.intro(Functions.proof);P b=Evidence.other(Functions.proof);
            print(a==b);
        """) + "\n}")
        self.assertEqual(result["output"], ["false"])
        self.assertEqual({obj["type"] for obj in result["objects"]}, {"Any(A=Int, b=always)"})
        result = run_source("package main {" + (SCHEMA + EVIDENCE + """
            constructor func Evidence.explicit(h) Evidence@P{this.h=h;return this;}
            static func Functions.introduced() P {return Evidence.explicit(Functions.proof);}
            P h=Evidence.explicit(Functions.proof);print(h);
            P another=Functions.introduced();print(another);
        """) + "\n}")
        self.assertEqual(result["output"], ["<proof Any(A=Int, b=always)>"] * 2)

    def test_generator_input_names_infer_schema_field_types_and_order(self):
        world = World(parse("package main {"+SCHEMA+"\n}"), {})
        world.check()
        generator = next(fn for fn in world.functions if fn.name == "intro" and fn.constructor.name == "Any")
        self.assertEqual([str(kind) for _, kind, _ in generator.parameters], ["Sort(1)", "(a -> Sort(0))"])
        self.assertTrue(generator.schema_parameters)
        self.reject('package main {\n            class Any:Sort(2){const A:Type;TypeAlias B =A->Prop;const b:B;}\n            constructor func Any.intro(B b,A a) Any@Prop {this.A=a;this.b=b;}\n        \n}', "dependency order")

    def test_ordinary_func_interfaces_are_still_non_dependent(self):
        self.reject('package main {\npublic class Functions{}\nstatic func Functions.id(A:Type,x:A) A{return x;}\n}', "non-dependent")
        self.reject("package main {" + (SCHEMA + "constructor func Any.wrong(A:Type,B:A->Prop) Any@Prop {this.A=a;this.b=b;}") + "\n}", "simple names")

    def test_bad_generator_input_values_and_missing_fields(self):
        self.reject("package main {" + (SCHEMA + "const Any@Prop P=Any.intro(3,Functions.always);") + "\n}", "Sort")
        self.reject("package main {" + (SCHEMA + "const Any@Prop P=Any.intro(Bool,Functions.always);") + "\n}", "Expected")
        self.reject('package main {\n            class Any:Sort(2){const A:Type;TypeAlias B =A->Prop;const b:B;}\n            constructor func Any.intro(A a,B b) Any@Prop {this.A=a;}\n        \n}', "uninitialized")
        self.reject('package main {\n            class Any:Sort(2){const A:Type;TypeAlias B =A->Prop;const b:B;}\n            constructor func Any.intro(A a,B b) Any@Prop {this.b=b;this.A=a;}\n        \n}', "before")

    def test_generator_fields_and_inputs_must_be_stable(self):
        self.reject('package main {\n            class Any:Sort(2){A:Type;}\n            constructor func Any.intro(A) Any@Prop {this.A=a;}\n        \n}', "must be const")
        self.reject("package main {" + (SCHEMA + "Type A=Int;const Any@Prop P=Any.intro(A,Functions.always);") + "\n}", "must be const")
        self.reject("package main {" + (SCHEMA + "Int->Prop B=Functions.always;const Any@Prop P=Any.intro(Int,B);") + "\n}", "must be const")
        result = run_source("package main {" + (SCHEMA + "const Type A=Int;const Int->Prop B=Functions.always;const Any@Prop P=Any.intro(A,B);print(P.A);") + "\n}")
        self.assertEqual(result["output"], ["Int"])
        self.reject("package main {" + (SCHEMA + "const Any@Prop P=Any.intro(Int,Functions.always);P.A=Bool;") + "\n}", "immutable")
        self.reject("package main {" + (SCHEMA + EVIDENCE + "const Any@Prop P2=Any.intro(Int,Functions.always);P=P2;") + "\n}", "const")

    def test_generator_body_is_metadata_construction_not_arbitrary_effects(self):
        for suffix in ("print(1);", "while(true){}", "Int local=1;"):
            self.reject("package main {" + ("""
                class S{const Int n;}
                constructor func S.make(n) S@Prop {this.n=n;
            """ + suffix + "}") + "\n}", "generator only initializes")
        self.reject('package main {class S{const Int n;}constructor func S.make(n) S@Prop {return this;}\n}', "initialized")
        self.reject('package main {class S{const Int n;}constructor func S.make(n) S@Prop {this.n=n;return S{n:n};}\n}', "own this")

    def test_instance_or_proof_schemas_cannot_be_used_as_prop_generators(self):
        self.reject('package main {class P:Prop{}constructor func P.make() P@Prop{}\n}', "data specification")
        self.reject("package main {" + (SCHEMA + EVIDENCE + "constructor func Evidence.generate(h) Evidence@Prop{this.h=h;}") + "\n}", "data specification")

    def test_explicit_result_annotation_is_not_an_arbitrary_cast(self):
        self.reject('package main {class X{}constructor func X.make() Int{}\n}', "result must")
        self.reject('package main {class X{}constructor func X.make() Type{}\n}', "result must")
        self.reject('package main {class X{}constructor func X.make() X@Prop{return Int;}\n}', "own this")

    def test_nil_defaults_and_literals_cannot_create_generated_proofs(self):
        for suffix in ("P h;", "P h=nil;", "P h=P(nil);", "P h=P{};",
                       "Evidence h;", "Evidence h=nil;", "Evidence h=Evidence{};"):
            with self.subTest(suffix=suffix):
                self.reject("package main {" + (SCHEMA + EVIDENCE + suffix) + "\n}")

    def test_evidence_constructor_completeness_and_const_fields(self):
        prefix = SCHEMA + "const Any@Prop P=Any.intro(Int,Functions.always);class Evidence:P{TypeAlias H =((x:P.A)->P.b(x));const h:H;}"
        self.reject("package main {" + (prefix + "constructor func Evidence.intro() Evidence {}") + "\n}", "uninitialized")
        self.reject("package main {" + (prefix + "constructor func Evidence.intro(h) Evidence {this.h=h;this.h=h;}") + "\n}", "already initialized")
        self.reject("package main {" + (prefix + "constructor func Evidence.intro(h) Evidence {Evidence copy=this;this.h=h;}") + "\n}", "cannot escape")
        self.reject("package main {" + (prefix + "constructor func Evidence.intro(h) Evidence {this.h=h;Evidence copy=this;}") + "\n}", "schema object cannot escape")

    def test_target_must_be_a_particular_immutable_generated_proposition(self):
        self.reject("package main {" + (SCHEMA + "Prop P=Any.intro(Int,Functions.always);class E:P{}") + "\n}", "must be const")
        self.reject("package main {" + (SCHEMA + "Any spec;class E:spec{}") + "\n}", "must be const")
        self.reject("package main {" + (SCHEMA + "class E:Any{}") + "\n}", "particular generated")
        self.reject('package main {class E:Int{}\n}', "sort must")
        self.reject("package main {" + (SCHEMA + "class E:Any.inhabitant{}") + "\n}", "unknown")
        self.reject("package main {" + (SCHEMA + "const Prop P=Truth;class E:P{}") + "\n}", "generated proposition")

    def test_recursive_evidence_rules_do_not_bypass_positivity(self):
        self.reject("package main {" + (SCHEMA + "const Any@Prop P=Any.intro(Int,Functions.always);class E:P{const h:P;}") + "\n}", "positivity")
        self.reject("package main {" + (SCHEMA + "const Any@Prop P=Any.intro(Int,Functions.always);class E:P{const h:P->Truth;}") + "\n}", "positivity")

    def test_nonterminating_evidence_and_nil_are_not_proofs(self):
        self.reject("package main {" + (SCHEMA + EVIDENCE + "static func Functions.loop(Int n) Truth{return Functions.loop(n);}P h=Evidence.intro(Functions.loop);") + "\n}", "Recursive code")
        self.reject("package main {" + (SCHEMA + EVIDENCE + "P h=Evidence.intro(nil);") + "\n}", "class type")

    def test_universe_bound_applies_to_the_specification(self):
        self.reject('package main {\n            class Any:Type{const A:Type;TypeAlias B =A->Prop;const b:B;}\n            constructor func Any.intro(A a,B b) Any@Prop {this.A=a;this.b=b;}\n        \n}', "above class")
        self.reject("package main {" + (SCHEMA + "const Any@Prop P=Any.intro(Type,Functions.always);") + "\n}", "Expected Sort(1)")

    def test_parameter_substitution_keeps_nominal_proposition_information(self):
        result = run_source("package main {" + (SCHEMA + EVIDENCE + """
            P h=Evidence.intro(Functions.proof);
            static func Functions.use(P h) P{return h;}
            print(Functions.use(h));
        """) + "\n}")
        self.assertEqual(result["output"], ["<proof Any(A=Int, b=always)>"])

    def test_annotations_and_generators_are_separate_from_node_values(self):
        result = run_source("package main {" + (SCHEMA + EVIDENCE + "P h=Evidence.intro(Functions.proof);") + "\n}")
        constructor_nodes = [node for node in result["nodes"] if node.get("constructor") is True]
        self.assertEqual(len(constructor_nodes), 3)
        self.assertEqual(sum(node.get("generator") is True for node in result["nodes"]), 1)
        self.assertTrue(all(node["value"] is None for node in constructor_nodes))
        any_node = next(node for node in result["nodes"] if node.get("sort") == 2 and node["kind"] == "class_decl")
        self.assertEqual(any_node["type"], "Sort(2)")

    def test_generated_metadata_is_not_tied_to_the_generator_function_name(self):
        result = run_source('package main {\n            class Tagged{const Int kind;}\n            constructor func Tagged.first(kind) Tagged@Prop{this.kind=kind;}\n            constructor func Tagged.second(kind) Tagged@Prop{this.kind=kind;}\n            const Tagged@Prop A=Tagged.first(1);\n            const Tagged@Prop B=Tagged.second(1);\n            const Tagged@Prop C=Tagged.first(2);\n            print(A==B);print(A==C);print(C.kind);\n        \n}')
        self.assertEqual(result["output"], ["true", "false", "2"])

    def test_generated_type_has_no_automatic_evidence_even_with_empty_schema(self):
        result = run_source('package main {\n            class Specification{}\n            constructor func Specification.statement() Specification@Prop{}\n            const Specification@Prop P=Specification.statement();\n            print(P);\n        \n}')
        self.assertEqual(result["objects"], [])
        self.reject('package main {\n            class Specification{}\n            constructor func Specification.statement() Specification@Prop{}\n            const Specification@Prop P=Specification.statement();\n            P proof;\n        \n}', "proof")

    def test_named_contract_evidence_without_native_family(self):
        result = run_source("package main {" + (SCHEMA + """
            const Any@Prop P=Any.intro(Int,Functions.always);
            class Evidence:P{TypeAlias H =((x:P.A)->P.b(x));const h:H;}
            constructor func Evidence.intro(h) Evidence {this.h=h;}
            static func H Evidence.prove{return Truth.intro();}
            P proof=Evidence.intro(Evidence.prove);
            print(proof);print(P.b(Int(0)));
        """) + "\n}")
        self.assertTrue(result["output"][0].startswith("<proof Any("))
        self.assertEqual(result["output"][1], "Truth")

    def test_predicate_application_can_return_different_propositions(self):
        source = SCHEMA + """
            class Another:Prop{}
            constructor func Another.intro() Another {}
            class Box{const p:Prop;const h:p;}
            static func Functions.predicate(Box x) Prop{return x.p;}
            const Any@Prop P=Any.intro(Box,Functions.predicate);
            class Evidence:P{TypeAlias H =((x:P.A)->P.b(x));const h:H;}
            constructor func Evidence.intro(H h) Evidence {this.h=h;}
            static func H Evidence.prove{return x.h;}
        """
        result = run_source("package main {" + (source + """
            P witness=Evidence.intro(Evidence.prove);
            const Box first=Box{p:Truth,h:Truth.intro()};
            const Box second=Box{p:Another,h:Another.intro()};
            print(P.b(first));print(P.b(second));print(witness);
        """) + "\n}")
        self.assertEqual(result["output"], [
            "Truth", "Another", "<proof Any(A=Box, b=predicate)>",
        ])
        self.reject("package main {" + (source + "P invalid=Evidence.intro(Functions.proof);") + "\n}")

    def test_package_visibility_and_evidence_rule_ownership(self):
        source = '\n            package logic {\npublic class Functions{}\n\n            public class Truth:Prop{}\n            public constructor func Truth.intro() Truth {}\n            public class Any:Sort(2){public const A:Type;public TypeAlias B =A->Prop;public const b:B;}\n            public constructor func Any.intro(A a,B b) Any@Prop{this.A=a;this.b=b;}\n            public static func Functions.predicate(Int n) Prop{return Truth;}\n            public const Any@Prop P=Any.intro(Int,Functions.predicate);\n            public class Evidence:P{TypeAlias H =((x:P.A)->P.b(x));const h:H;}\n            public constructor func Evidence.intro(h) Evidence {this.h=h;}\n            public static func Functions.proof(Int n) Truth{return Truth.intro();}\n        \n}'
        result = run_source('package client {import logic;logic.P h=logic.Evidence.intro(logic.Functions.proof);print(logic.P.A);\n}\npackage main {import client;}', {"logic": source})
        self.assertEqual(result["output"], ["Int"])
        self.reject('package client {import logic;class NewRule:logic.P{}\n}\npackage main {import client;}', "proposition's package", {"logic": source})
        private_metadata = source.replace("public const A:Type", "const A:Type")
        self.reject('package client {import logic;print(logic.P.A);\n}\npackage main {import client;}', "private field", {"logic": private_metadata})

    def test_recursive_type_production_cannot_define_an_evidence_target(self):
        for argument in ("n", "n+1"):
            self.reject("package main {" + (f"""
                class Functions{{}}
                static func Functions.loop(Int n) Prop{{return Functions.loop({argument});}}
                const Prop P=Functions.loop(1);
                class Evidence:P{{}}
            """) + "\n}", "Cyclic type-level")

    def test_recursive_predicates_cannot_enter_generated_metadata(self):
        self.reject("package main {" + (SCHEMA + """
            static func Functions.loop(Int n) Prop{return Functions.loop(n);}
            const Any@Prop P=Any.intro(Int,Functions.loop);
            print(P);
        """) + "\n}", "Cyclic type-level")

    def test_beta_and_delta_equal_predicates_have_the_same_generated_type(self):
        result = run_source("package main {" + (SCHEMA + """
            static func Functions.again(Int n) Prop{return Truth;}
            const Any@Prop P=Any.intro(Int,Functions.always);
            const Any@Prop Q=Any.intro(Int,Functions.again);
            const Any@Prop R=Any.intro(Int,Functions.always);
            print(P==Q);print(P==R);
        """) + "\n}")
        self.assertEqual(result["output"], ["true", "true"])

    def test_nested_type_function_calls_are_not_mistaken_for_recursion(self):
        result = run_source("package main {" + (SCHEMA + """
            static func Functions.id(Type A) Type{return A;}
            const Any@Prop P=Any.intro(Functions.id(Functions.id(Int)),Functions.always);
            print(P.A);
        """) + "\n}")
        self.assertEqual(result["output"], ["Int"])

    def test_signed_static_values_normalize_without_runtime_execution(self):
        result = run_source('package main {\n            class Tagged{const Int kind;}\n            constructor func Tagged.intro(kind) Tagged@Prop{this.kind=kind;}\n            const Tagged@Prop P=Tagged.intro(+1);\n            const Tagged@Prop Q=Tagged.intro(1);\n            const Tagged@Prop R=Tagged.intro(-1);\n            print(P==Q);print(R.kind);\n        \n}')
        self.assertEqual(result["output"], ["true", "-1"])

    def test_symbolic_generator_arguments_are_explicitly_not_implemented(self):
        self.reject('package main {\npublic class Functions{}\n\n            class Tag{const Int n;}\n            constructor func Tag.intro(n) Tag@Prop{this.n=n;}\n            static func Functions.at(Int n) Prop{return Tag.intro(n);}\n            const Prop P=Functions.at(Int(1));\n        \n}', "statically established field information")

    def test_stable_object_metadata_keeps_existing_reference_semantics(self):
        result = run_source('package main {\n            class Config{Int n;}\n            class Schema{const Config config;}\n            constructor func Schema.intro(config) Schema@Prop{this.config=config;}\n            const Config config=Config{n:7};\n            const Schema@Prop P=Schema.intro(config);\n            Config alias=P.config;\n            print(alias.n);\n            config.n=8;\n            print(alias.n);print(config==alias);\n        \n}')
        self.assertEqual(result["output"], ["7", "8", "true"])

    def test_metadata_does_not_make_mutable_object_fields_stable_type_inputs(self):
        source = """
            class Config{Int n;}
            class Schema{const Config config;}
            constructor func Schema.intro(config) Schema@Prop{this.config=config;}
            class Tagged{const Int n;}
            constructor func Tagged.intro(n) Tagged@Prop{this.n=n;}
            const Config config=Config{n:7};
            const Schema@Prop P=Schema.intro(config);
        """
        for value in ("P.config.n", "(P.config).n"):
            self.reject("package main {" + (source + f"const Tagged@Prop Q=Tagged.intro({value});") + "\n}")


if __name__ == "__main__":
    unittest.main()
