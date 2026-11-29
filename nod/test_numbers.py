from pathlib import Path
import unittest
from unittest.mock import patch

from .language import LanguageError, inspect_stage, parse, run_source
from .runtime import BUILTINS, NUMBERS, World


IMPORT = "import sys.numbers;"
CHOICE = """
Define Choice:Type;
class Left{public const Int value;}
class Right{public const Bool value;}
constructor func Left(Int value) Left@Choice{this.value=value;}
constructor func Right(Bool value) Right@Choice{this.value=value;}
"""


class NumbersTests(unittest.TestCase):
    def reject(self, source, text=None, stage="type", packages=None):
        with self.assertRaises(LanguageError) as caught:
            run_source(source, packages)
        self.assertEqual(caught.exception.stage, stage)
        if text:
            self.assertIn(text, caught.exception.message)
        return caught.exception

    def test_shipped_source_is_checked_normal_code_and_graph(self):
        self.assertNotIn("Nat", BUILTINS | NUMBERS)
        self.assertEqual(run_source('package main {Int Nat=7;print(Nat);\n}')["output"], ["7"])
        result = run_source("package main {" + (IMPORT + "const @@Nat n=Numbers.fromInt(3);print(Numbers.toInt(n));") + "\n}")
        self.assertEqual(result["output"], ["3"])
        self.assertEqual(result["semanticTypes"], [{
            "name": "sys.numbers.Nat", "sort": 1, "public": True,
            "builders": ["sys.numbers.NatZero", "sys.numbers.NatSuccessor"],
        }])
        self.assertIn("sys.numbers", result["packageGraphs"])
        self.assertEqual(result["variableViews"]["n"]["layout"], None)
        self.assertEqual({obj["layout"] for obj in result["objects"]},
                         {"sys.numbers.NatZero", "sys.numbers.NatSuccessor"})
        self.assertEqual(len(result["objects"]), 4)
        self.assertTrue(all(obj["type"] == "sys.numbers.Nat" for obj in result["objects"]))
        self.assertTrue(all(set(obj["fields"]) in (set(), {"previous"}) for obj in result["objects"]))
        self.assertTrue(any(node.get("exhaustive") for node in result["packageGraphs"]["sys.numbers"]["nodes"]))
        for node in result["packageGraphs"]["sys.numbers"]["nodes"]:
            if node.get("caseLayout"):
                self.assertEqual(node["layout"], node["caseLayout"])
                self.assertEqual(node["semanticType"], "sys.numbers.Nat")

    def test_library_is_not_loaded_or_imported_implicitly(self):
        self.assertNotIn("sys.numbers", run_source('package main {print(0);\n}')["packageGraphs"])
        for source in ('package main {Nat n=0;\n}', 'package main {print(Nat(3));\n}', 'package main {print(sys.numbers.Numbers.zero());\n}',
                       'package main {import sys;print(sys.numbers.Numbers.zero());\n}'):
            self.reject(source, stage="package" if "import sys;" in source else "type")
        self.reject('package main {import sys.numbers.child;print(1);\n}', stage="package")
        packages = {"bridge": 'package bridge {import sys.numbers;public class Bridge{}\n}'}
        self.reject('package main {import bridge;print(Numbers.zero());\n}', packages=packages)
        self.reject('package main {import bridge;print(sys.numbers.Numbers.zero());\n}', packages=packages)
        result = run_source('package main {import bridge;import sys.numbers;print(Numbers.toInt(Numbers.zero()));\n}', packages)
        self.assertEqual(result["output"], ["0"])

    def test_protected_namespace_cannot_be_spoofed(self):
        for source in ('package sys.numbers {public Define Nat:Type;\n}\npackage main {import sys.numbers;}',
                       'package sys.numbers{public Define Nat:Type;}\npackage main {import sys.numbers;}',
                       'package sys.numbers.attacker {class Numbers{}\n}\npackage main {import sys.numbers.attacker;}'):
            self.reject(source, "Protected", "package")
        self.reject("package main {"+IMPORT+"}", "Protected", "package",
                    {"sys.numbers": 'package sys.numbers {public class Numbers{}\n}'})
        self.reject("package main {" + (IMPORT + "class Evil{}constructor func Evil() Evil@Nat{}") + "\n}", "semantic type's package")
        self.reject("package main {" + (IMPORT + "constructor func NatZero.hijack() NatZero@Nat{}") + "\n}", "class's package")
        self.reject('package main {import sys.numbers;import ../../secret;\n}', stage="syntax")

    def test_standard_provider_verifies_module_declaration(self):
        with patch("nod.standard.source", return_value='package foreign {public class X{}\n}'):
            self.reject("package main {"+IMPORT+"}", "Standard source must declare", "package")

    def test_named_arithmetic_all_small_pairs_and_zero_edges(self):
        for a in range(5):
            for b in range(4):
                with self.subTest(a=a, b=b):
                    source = "package main {" + IMPORT + f"@@Nat a=Numbers.fromInt({a});@@Nat b=Numbers.fromInt({b});"
                    for operation in ("add", "sub", "mul"):
                        source += f"print(Numbers.toInt(Numbers.{operation}(a,b)));"
                    for operation in ("compare", "equal", "lt", "le", "gt", "ge"):
                        source += f"print(Numbers.{operation}(a,b));"
                    expected = [
                        str(a+b), str(max(0, a-b)), str(a*b), str((a>b)-(a<b)),
                        *(str(value).lower() for value in (a==b, a<b, a<=b, a>b, a>=b)),
                    ]
                    if b:
                        source += "print(Numbers.toInt(Numbers.div(a,b)));print(Numbers.toInt(Numbers.mod(a,b)));"
                        expected += [str(a//b), str(a%b)]
                    self.assertEqual(run_source(source + "\n}")["output"], expected)

    def test_explicit_from_int_and_validation_have_no_native_shortcuts(self):
        self.reject("package main {" + (IMPORT + "print(Numbers.fromInt(-1));") + "\n}", "Requirement failed", "runtime")
        self.reject("package main {" + (IMPORT + "print(Numbers.fromInt(1.5));") + "\n}", "Expected Int")
        self.reject("package main {" + (IMPORT + "print(Numbers.fromInt(true));") + "\n}", "Expected Int")
        self.reject("package main {" + (IMPORT + "print(Nat(3));") + "\n}", "No unnamed constructor")
        for source in ("@@Nat n=0;", "NatZero@Nat n=0;", "print(Numbers.zero()+Numbers.zero());",
                       "print(-Numbers.zero());", "print(Int(Numbers.zero()));",
                       "print(Float(Numbers.zero()));", "@@Nat n=Numbers.zero();Int i=n;"):
            self.reject("package main {" + (IMPORT + source) + "\n}")
        for operation in ("div", "mod"):
            self.reject("package main {" + (IMPORT + f"print(Numbers.{operation}(Numbers.fromInt(2),Numbers.zero()));") + "\n}",
                        "Requirement failed", "runtime")
        self.assertEqual(run_source("package main {" + (IMPORT + "print(Numbers.toInt(Numbers.successor(Numbers.zero())));") + "\n}")["output"], ["1"])
        self.assertEqual(run_source('package main {Int calls=0;class F{}static func F.ok() Bool{calls=calls+1;return true;}require(F.ok());print(calls);\n}')["output"], ["1"])
        self.reject('package main {print(1);require(false);\n}', "Requirement failed", "runtime")
        self.reject('package main {require(1);\n}', "Expected Bool")

    def test_identity_equality_remains_distinct_from_numeric_equality(self):
        result = run_source("package main {" + (IMPORT + "@@Nat a=Numbers.fromInt(2);@@Nat b=Numbers.fromInt(2);"
                            "print(a==b);print(Numbers.equal(a,b));") + "\n}")
        self.assertEqual(result["output"], ["false", "true"])

    def test_custom_data_match_has_payload_refinement_return_and_single_evaluation(self):
        result = run_source("package main {" + (CHOICE + """
            class F{}Int calls=0;
            static func F.make() @@Choice{calls=calls+1;return Left(7);}
            static func F.read(@@Choice c) Int{
                match c {
                    case Left c {return c.value;}
                    case Right r {if(r.value){return 1;}else{return 0;}}
                }
            }
            Int outside=8;
            match F.make() {
                case Left l {Int outside=l.value;print(outside);}
                case Right r {print(r.value);}
            }
            print(calls);print(outside);print(F.read(Right(true)));
        """) + "\n}")
        self.assertEqual(result["output"], ["7", "1", "8", "1"])
        self.assertTrue(any(node.get("caseLayout") == "Left" for node in result["nodes"]))

    def test_match_exhaustiveness_is_final_registry_not_just_known_layout(self):
        self.reject("package main {" + (CHOICE + "Left@Choice c=Left(1);match c{case Left l{print(l.value);}}") + "\n}", "Nonexhaustive")
        self.reject("package main {" + (CHOICE + "class Third{}constructor func Third() Third@Choice{}"
                    "@@Choice c=Left(1);match c{case Left l{}case Right r{}}") + "\n}", "Third")
        self.reject("package main {" + (CHOICE + "@@Choice c=Left(1);match c{case Left l{}case Left other{}case Right r{}}") + "\n}",
                    "Duplicate case")
        self.reject("package main {" + (CHOICE + "class Wrong{}@@Choice c=Left(1);match c{case Left l{}case Right r{}case Wrong w{}}") + "\n}",
                    "construction layout")
        self.reject("package main {" + (CHOICE + "@@Choice c=Left(1);match c{case Missing m{}}") + "\n}", "Unknown")
        self.reject('package main {match 1 {case Int x{}}\n}', stage="syntax")
        self.reject('package main {match (1) {case Int x{}}\n}', "nominal data")
        self.reject("package main {" + (CHOICE + "@@Choice c=Left(1);match c{}") + "\n}", stage="syntax")

    def test_later_builder_registration_is_seen_during_constructor_capture(self):
        self.reject("package main {" + (CHOICE + """
            class Box{const Int n;}
            constructor func Box(@@Choice c) Box{
                this.n=1;
                match c{case Left l{return this;}case Right r{return this;}}
            }
            const Box value=Box(Left(2));
            class Later{}
            constructor func Later() Later@Choice{}
        """) + "\n}", "Nonexhaustive")

    def test_match_does_not_narrow_subject_or_leak_case_binding(self):
        suffix = "@@Choice c=Left(1);match c{case Left l{}case Right r{}}"
        self.reject("package main {" + (CHOICE + suffix + "print(c.value);") + "\n}", "type-only")
        self.reject("package main {" + (CHOICE + suffix + "print(l.value);") + "\n}", "Unknown")
        self.reject("package main {" + (CHOICE + "@@Choice c=Left(1);match c{case Left l{l=Left(2);}case Right r{}}") + "\n}", "const")
        self.reject("package main {" + (CHOICE + "@@Choice c=Left(1);match c{case Left l{l.value=2;}case Right r{}}") + "\n}", "const")
        self.reject("package main {" + (CHOICE + "class F{}static func F.bad(@@Choice c) Int{"
                    "match c{case Left l{return l.value;}case Right r{print(r.value);}}}") + "\n}",
                    "every path")
        self.assertEqual(run_source("package main {" + (CHOICE + "@@Choice c=Right(false);match (c:@@Choice){"
                                    "case Left l{print(l.value);}case Right r{print(r.value);}}") + "\n}")["output"], ["false"])

    def test_match_preserves_visibility_private_fields_and_rules(self):
        package = 'package choice {public Define C:Type;public class L{const Int hidden;}public class R{}public constructor func L(Int x) L@C{this.hidden=x;}public constructor func R() R@C{}\n}'
        packages = {"choice": package}
        self.reject('package main {import choice;@@C c=L(1);match c{case choice.L l{print(l.hidden);}case choice.R r{}}\n}',
                    "Private field", packages=packages)
        hidden = package.replace("public class R", "class R").replace("public constructor func R", "constructor func R")
        self.reject('package main {import choice;@@C c=L(1);match c{case choice.L l{}case choice.R r{}}\n}',
                    "Inaccessible", packages={"choice": hidden})
        private_rule = package.replace("public constructor func R", "constructor func R")
        self.reject('package main {import choice;@@C c=L(1);match c{case L l{}case R r{}}\n}',
                    "visible construction rule", packages={"choice": private_rule})

    def test_mutable_data_fields_and_alias_identity_are_not_proof_effects(self):
        source = CHOICE.replace("public const Int value", "public Int value")
        result = run_source("package main {" + (source + "@@Choice c=Left(1);@@Choice alias=c;"
                            "match c{case Left l{l.value=4;print(l==alias);}case Right r{}}"
                            "match alias{case Left l{print(l.value);}case Right r{}}") + "\n}")
        self.assertEqual(result["output"], ["true", "4"])

    def test_same_layout_named_builders_need_one_case_and_raw_records_work(self):
        result = run_source("package main {" + (CHOICE + "constructor func Left.other() Left@Choice{this.value=9;}"
                            "@@Choice c=Left.other();match c{case Left l{print(l.value);}case Right r{}}"
                            "class Record{Int n;}Record record=Record{n:3};"
                            "match record{case Record r{print(r.n);}}") + "\n}")
        self.assertEqual(result["output"], ["9", "3"])

    def test_corrupt_runtime_layout_reports_explicit_invariant_failure(self):
        from .runtime import Instance

        world = World(parse("package main {" + (CHOICE + "@@Choice c=Left(1);match c{case Left l{}case Right r{}}") + "\n}"), {})
        world.check()
        statements = [node for node, _ in world.records(world.entry)
                      if world.entry.program.description(node).kind == "declaration"]
        world.execute(world.entry, statements[0], [{}], top=True)
        value = world.globals["main", "c"]
        self.assertIsInstance(value, Instance)
        value.layout = None
        match = next(node for node, _ in world.records(world.entry)
                     if world.entry.program.description(node).kind == "match_stmt")
        with self.assertRaisesRegex(LanguageError, "unregistered runtime layout"):
            world.execute(world.entry, match, [{}])

    def test_no_proof_elimination_or_partial_validation_in_proof_code(self):
        self.reject('package main {Define P:Prop;class Proof{}constructor func Proof() Proof@P{}@@P p=Proof();match p{case Proof h{}}\n}', "never a proof")
        self.reject('package main {class P:Prop{Int hidden;}constructor func P() P{this.hidden=1;}P p=P();match p{case P h{print(h.hidden);}}\n}', "never a proof")
        self.reject('package main {class P:Prop{}class F{}static func F.bad() P{require(false);return F.bad();}\n}',
                    "Recursive code")
        self.reject('package main {class P:Prop{}constructor func P() P{}class F{}static func F.bad() P{require(false);return P();}\n}', "require runtime")
        self.reject("package main {" + (IMPORT + "class P:Prop{}constructor func P() P{}class F{}"
                    "static func F.bad() P{@@Nat n=Numbers.fromInt(-1);return P();}") + "\n}",
                    "loop")

    def test_library_nominal_domain_survives_predicates_captures_and_type_aliases(self):
        result = run_source("package main {" + (IMPORT + """
            class Truth:Prop{}constructor func Truth() Truth{}
            class Any:Sort(2){const A:Type;TypeAlias B=A->Prop;const b:B;}
            constructor func Any(A a,B b) Any@Prop{this.A=a;this.b=b;}
            class F:Sort(2){TypeAlias H=((T:Type)->(x:T)->Prop);}
            static func H F.always{return Truth;}
            const Any@Prop P=Any(Nat,F.always(Nat));
            class Evidence:P{TypeAlias H=((x:P.A)->P.b(x));const h:H;}
            static func H Evidence.prove{return Truth();}
            constructor func Evidence(H h) Evidence@P{this.h=h;}
            const Evidence@P e=Evidence(Evidence.prove);
            print(P.A);print(P.b(NatZero()));print(e);
        """) + "\n}")
        self.assertEqual(result["output"], [
            "sys.numbers.Nat", "Truth", "<proof Any(A=sys.numbers.Nat, b=always(sys.numbers.Nat))>",
        ])

    def test_formal_checking_loads_library_but_never_executes_it(self):
        with patch.object(World, "execute", side_effect=AssertionError("runtime")):
            result = run_source("package main {" + (IMPORT + "check sys.numbers.Nat:Type;print(Numbers.fromInt(-1));") + "\n}", check_only=True)
        self.assertEqual(result["steps"], 0)
        self.assertEqual(result["objects"], [])
        self.assertEqual(result["variables"], {})
        self.assertEqual(result["theory"]["reports"][0]["normal"], "sys.numbers.Nat")
        self.assertIn("sys.numbers", result["packageGraphs"])

    def test_tokenizer_and_composer_use_general_case_not_nat_keywords(self):
        tokenized = inspect_stage(IMPORT + "match Numbers.zero(){case NatZero z{}case NatSuccessor s{}}", syntax=False)
        self.assertTrue(any(node["token"] and node["text"] == "NatZero" and node["kind"] == "NAME"
                            for node in tokenized["nodes"]))
        program = parse("package main {" + (IMPORT + "match Numbers.zero(){case NatZero z{}case NatSuccessor s{}}require(true);") + "\n}")
        self.assertTrue(any(info.kind == "match_stmt" for info in program.descriptions.values()))
        self.assertTrue(any(info.kind == "require_stmt" for info in program.descriptions.values()))

    def test_unary_objects_and_steps_obey_existing_resource_limits(self):
        result = run_source("package main {" + (IMPORT + "@@Nat n=Numbers.fromInt(100);print(Numbers.toInt(n));") + "\n}")
        self.assertEqual(result["output"], ["100"])
        self.assertEqual(len(result["objects"]), 101)
        self.assertGreater(result["steps"], 2000)
        self.reject("package main {" + (IMPORT + "print(Numbers.fromInt(5000));") + "\n}", "20000 steps", "runtime")
        self.reject("package main {" + (IMPORT + "class F{}static func F.loop(@@Nat n) @@Nat{return F.loop(n);}"
                    "F.loop(Numbers.zero());") + "\n}", "64", "runtime")

    def test_example_exact_outputs_and_registered_asset(self):
        from .server import ASSETS
        self.assertIn("/nat_example.nod", ASSETS)
        result = run_source(Path(__file__).with_name("nat_example.nod").read_text())
        self.assertEqual(result["output"], ["5", "0", "6", "1", "1", "true", "true", "2"])
