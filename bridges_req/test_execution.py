"""Source-free execution and differential acceptance/state tests."""

import importlib.abc
import json
import subprocess
import sys
import unittest
from pathlib import Path

from .execution import compare_nod, program_catalog, run_relations
from .language import BridgesError
from .nod_adapter import translate
from .relations import SCHEMAS, parse_relations


ROOT = Path(__file__).resolve().parents[1]


class ExecutionTests(unittest.TestCase):
    def lower(self, source, sources=None):
        return translate(source, sources=sources, check=False)["text"]

    def equivalent(self, source, sources=None):
        result = compare_nod(source, sources=sources)
        self.assertTrue(result["equivalent"], str({
            "differences": result["differences"],
            "reqError": result["requirementRun"].get("error"),
            "nodError": result["originalRun"].get("error"),
            "reqOutput": result["requirementRun"].get("output"),
            "nodOutput": result["originalRun"].get("output"),
        }))
        self.assertTrue(result["requirementRun"]["ok"], result["requirementRun"].get("error"))
        return result["requirementRun"]

    def test_scalars_and_exact_numeric_operators(self):
        result = self.equivalent("""package main{
          Int a=-7/3;Int b=-7%3;Bool ok=true&&!false;Float x=3.5;
          String s="hello"+" 世界";print(a);print(b);print(ok);print(x/2.0);print(s);
        }""")
        self.assertEqual(result["output"], ["-2", "-1", "true", "1.75", "hello 世界"])

    def test_contextual_numeric_literals_without_bool_or_variable_coercion(self):
        self.equivalent("""package main{
          class F{}static func F.half(Float x) Float{return x/2;}
          Float a=1;Float b=-2;Float c=(1+2)*3;Float d=F.half(7);
          print(a);print(b);print(c);print(d);print(1+1.5);print(1.5+1);print(1==1.0);
        }""")

    def test_ordered_stateful_blocks_and_lexical_shadowing(self):
        result = self.equivalent("""package main{
          Int n=0;Int total=0;
          while(n<5){Int total=10;n=n+1;print(total+n);}
          if(n==5){total=n*2;}else{total=100;}print(total);
        }""")
        self.assertEqual(result["variables"], {"n": 5, "total": 10})

    def test_recursive_ordinary_function_and_returns(self):
        self.equivalent("""package main{class F{}
          static func F.fact(Int n) Int{if(n<=1){return 1;}else{return n*F.fact(n-1);}}
          Int answer=F.fact(6);print(answer);
        }""")

    def test_function_dependency_initialization_before_statements(self):
        result = self.equivalent("""package main{
          class F{}Int result=F.read();Int later=7;
          static func F.read() Int{return F.next();}
          static func F.next() Int{return later+1;}
          print(result);later=3;print(F.read());
        }""")
        self.assertEqual(result["output"], ["8", "4"])
        self.assertEqual(result["initializationOrder"], ["main.later", "main.result"])

    def test_initialization_reads_through_literals_locals_and_constructors(self):
        self.equivalent("""package main{
          class P{Int n;}class F{}
          static func F.read() Int{Int local=later;return local;}
          P p=P{n:F.read()};Int later=9;print(p.n);
        }""")
        self.equivalent("""package main{
          class P{Int n;}constructor func P() P{this.n=later;}
          P p=P();Int later=7;print(p.n);
        }""")

    def test_aliases_are_storage_free(self):
        self.equivalent("package main{TypeAlias N=Int;@@N n=4;print(n+3);}")

    def test_class_alias_field_order_and_state_aliasing(self):
        self.equivalent("""package main{
          class P{public TypeAlias N=Int;public N x;const Int tag;}
          P p=P{x:2,tag:8};P q=p;q.x=6;print(p);print(p==q);
        }""")

    def test_shallow_copy_preserves_nested_identity(self):
        result = self.equivalent("""package main{
          class Leaf{Int n;}class Box{Leaf leaf;Int n;}
          Leaf leaf=Leaf{n:2};Box first=Box{leaf:leaf,n:1};Box second=first;
          second=first.Copy();second.n=9;second.leaf.n=4;print(first);print(second);
        }""")
        self.assertEqual(len(result["objects"]), 3)

    def test_nil_is_stable_mutable_type_singleton_and_copy_is_not_nil(self):
        self.equivalent("""package main{
          class P{Int n;}P a=nil;P b=nil;P c=P{};
          a.n=7;print(b.n);print(a==b);print(c==a);c=a.Copy();print(c==nil);print(c);
        }""")

    def test_default_nested_fields_share_nil(self):
        self.equivalent("""package main{class P{Int n;}class B{P p;}
          B a;B b;a.p.n=8;print(b.p.n);print(a==b);print(a.p==b.p);
        }""")

    def test_recursive_default_record_graph(self):
        self.equivalent("""package main{class Link{Link next;Int n;}Link a;Link b;
          a.next.n=3;print(b.next.n);print(a.next==b.next);print(a);
        }""")

    def test_literal_initializers_execute_in_source_order_not_field_order(self):
        result = self.equivalent("""package main{class P{Int a;Int b;}class F{}
          static func F.first() Int{print(1);return 1;}
          static func F.second() Int{print(2);return 2;}
          P p=P{b:F.second(),a:F.first()};print(p);
        }""")
        self.assertEqual(result["output"], ["2", "1", "P{a: 1, b: 2}"])

    def test_instance_methods_and_procedure(self):
        self.equivalent("""package main{class P{Int n;}
          func P.bump(Int d){this.n=this.n+d;}
          func P.get() Int{return this.n;}
          P p=P{n:1};p.bump(4);print(p.get());
        }""")

    def test_const_reference_does_not_deep_freeze_object(self):
        self.equivalent("package main{class P{Int n;}const P p=P{n:1};p.n=2;print(p.n);}")

    def test_explicit_constructor_order_and_result(self):
        self.equivalent("""package main{class P{const Int x;Int y;}
          constructor func P(Int x,Int y) P{this.x=x;this.y=y;}
          P p=P(2,3);print(p);
        }""")

    def test_named_constructor(self):
        self.equivalent("""package main{class P{Int x;}
          constructor func P.make(Int n) P{this.x=n;}
          P p=P.make(5);print(p.x);
        }""")

    def test_forward_constructor_owner_is_not_lost_during_lowering(self):
        self.equivalent("""package main{
          constructor func P(Int n) P{this.n=n;}class P{Int n;}P p=P(4);print(p.n);
        }""")

    def test_duplicate_and_invalid_owner_sources_are_lowered_then_independently_rejected(self):
        for source in (
            "package main{Int x=1;Int x=2;}",
            "package main{class P{Int x;Int x;}}",
            "package main{constructor func Missing() Missing{}}",
        ):
            with self.subTest(source=source):
                text = self.lower(source)
                with self.assertRaises(BridgesError):
                    run_relations(text)

    def test_multifile_exact_import_and_merged_package_order(self):
        self.equivalent("""package main{import library;Int n=F.read();print(n);}""", {
            "a.nod": "package library{public class F{}public static func F.read() Int{return last;}Int first=2;}",
            "b.nod": "package library{Int last=first+3;}",
        })

    def test_multiple_packages_in_one_file_and_ancestor_private(self):
        self.equivalent("""package parent{Int hidden=7;}
          package parent.child{public Int exposed=hidden+2;}
          package main{import parent.child;Int result=exposed;print(result);}
        """)

    def test_source_free_subprocess_blocks_all_nod_imports(self):
        text = self.lower("package main{Int x=5;print(x*2);}")
        script = """
import importlib.abc,json,sys
class DenyNod(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname=='nod' or fullname.startswith('nod.'):
   raise AssertionError('Forbidden Nod dependency: '+fullname)
sys.meta_path.insert(0,DenyNod())
from bridges.execution import run_relations
print(json.dumps(run_relations(sys.stdin.read())))
"""
        result = subprocess.run([sys.executable, "-c", script], input=text, text=True,
                                capture_output=True, cwd=ROOT, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["output"], ["10"])

    def test_reparsed_ir_is_the_only_execution_input(self):
        text = self.lower("package main{Int x=2;print(x);}")
        self.assertEqual(run_relations(text), run_relations(parse_relations(text)["text"]))
        self.assertEqual(run_relations(text.replace('"2"', '"9"'))["output"], ["9"])

    def test_provenance_is_optional_and_never_semantic(self):
        text = self.lower("package main{Int x=2;print(x);}")
        stripped = "\n".join(line for line in text.splitlines() if not line.startswith("Req_DeclarationFile("))
        self.assertEqual(run_relations(stripped)["variables"], {"x": 2})

    def test_check_only_checks_but_does_not_run(self):
        text = self.lower("package main{Int x=1;print(1/0);require(false);}")
        result = run_relations(text, check_only=True)
        self.assertTrue(result["checked"])
        self.assertEqual(result["output"], [])
        self.assertEqual(result["variables"], {})
        with self.assertRaises(BridgesError) as caught:
            run_relations(text)
        self.assertEqual(caught.exception.stage, "runtime")

    def test_unknown_and_old_description_only_ir_are_rejected(self):
        for text in ("Req_Unknown();", "node main;\nReq_Package(main,\"main\");"):
            with self.subTest(text=text), self.assertRaises(BridgesError):
                run_relations(text)

    def test_conflicting_multiple_type_facts_are_rejected(self):
        text = self.lower("package main{Int x=2;Bool b=true;}")
        with self.assertRaises(BridgesError):
            run_relations(text + "Req_HasType(main.x, builtin.Bool);\n")

    def test_raw_ir_const_and_wrong_type_mutations_are_semantically_checked(self):
        text = self.lower("package main{const Int fixed=1;Int mutable=2;Bool b=true;mutable=3;}")
        assignment = next(line for line in text.splitlines() if line.startswith("Req_Assign("))
        with self.assertRaises(BridgesError):
            run_relations(text.replace(assignment, assignment.replace("main.mutable,", "main.fixed,")))
        with self.assertRaises(BridgesError):
            run_relations(text.replace("Req_HasType(main.mutable, builtin.Int);",
                                       "Req_HasType(main.mutable, builtin.Bool);"))

    def test_resource_guards_fail_explicitly(self):
        with self.assertRaises(BridgesError) as caught:
            run_relations(self.lower("package main{Float x=1e309;}"))
        self.assertEqual(caught.exception.stage, "limit")
        with self.assertRaises(BridgesError) as caught:
            run_relations(self.lower("package main{while(true){print(1);}}"))
        self.assertEqual(caught.exception.stage, "runtime")
        self.assertIn("Print", caught.exception.message)

    def test_raw_ir_mutations_do_not_bypass_language_checks(self):
        text = self.lower("""package main{class P{const Int x;}
          constructor func P(Int n) P{this.x=n;}P p=P(3);print(p.x);}""")
        mutations = [
            lambda t: "\n".join(line for line in t.splitlines() if not line.startswith("Req_Parameter(")),
            lambda t: "\n".join(line for line in t.splitlines() if not line.startswith("Req_Body(")),
            lambda t: "\n".join(line for line in t.splitlines() if not line.startswith("Req_Receiver(")),
            lambda t: "\n".join(line for line in t.splitlines() if not line.startswith("Req_ClassField(")),
            lambda t: "\n".join(line for line in t.splitlines() if not line.startswith("Req_MemberOrder(")),
            lambda t: "\n".join(line for line in t.splitlines() if not line.startswith("Req_Statement(")),
            lambda t: "\n".join(line for line in t.splitlines() if not line.startswith("Req_TopLevel(")),
            lambda t: t.replace("Req_Result(main.P.constructor, main.P);",
                                 "Req_Result(main.P.constructor, builtin.Int);"),
        ]
        for mutate in mutations:
            with self.subTest(mutation=mutate(text)), self.assertRaises(BridgesError):
                run_relations(mutate(text))

    def test_static_rejections(self):
        bad = [
            "package main{Int n=true;}",
            "package main{Int n=unknown;}",
            "package main{const Int n=1;n=2;}",
            "package main{if(false){Int n=true;}}",
            "package main{require(1);}",
            "package main{Int a=b;Int b=a;}",
            "package main{Int n=1+true;}",
            'package main{print("a"<"b");}',
            "package main{func f(Int n) Int{return n;}}",
            "package main{class F{}static func F.f(Int n) Int{if(n>0){return n;}}}",
            "package main{class P{const Int n;}P p=P{n:1};p.n=2;}",
            "package main{class P{Int n;}constructor func P(Int n) P{}P p=P(2);}",
            "package main{class P{Int a;Int b;}constructor func P(Int n) P{this.b=n;this.a=n;}}",
            "package main{class P{Int n;}constructor func P(Int n) P{this.n=this.n;}}",
            "package main{class P{Int n;}constructor func P(Int n) P{this.n=n;}P p;}",
            "package main{class F{}static func F.f(Int n) Int{return n;}Int n=F.f();}",
            "package main{class P{}func P.f() Int{return 1;}Int n=P.f();}",
            "package main{class P{}P p=P{};print(p.Copy);}",
            "package main{class P{}func P.f() Int{return 1;}P p=P{};print(p.f);}",
            "package main{class P{Int x;}func P.f() Int{return x;}}",
            "package main{class P{Int Copy;}}",
            "package main{class P{N n;TypeAlias N=Int;}}",
            "package main{class P{TypeAlias N=M;TypeAlias M=Int;}}",
            "package main{class P{TypeAlias N=Int;public N n;}}",
            "package main{class P{TypeAlias U=Type;}}",
            "package main{}package main{}",
        ]
        for source in bad:
            with self.subTest(source=source):
                text = self.lower(source)
                with self.assertRaises(BridgesError):
                    run_relations(text)
                result = compare_nod(source)
                self.assertFalse(result["originalRun"]["ok"], source)

    def test_unresolved_private_imports_are_not_native_values(self):
        source = "package main{import other;Int n=secret;}"
        sources = {"other.nod": "package other{Int secret=7;}"}
        with self.assertRaises(BridgesError):
            run_relations(self.lower(source, sources))

    def test_exact_import_required_even_for_qualified_public_type(self):
        source = "package main{other.P p;}"
        sources = {"other.nod": "package other{public class P{}}"}
        with self.assertRaises(BridgesError):
            run_relations(self.lower(source, sources))

    def test_graph_symbol_ids_are_not_source_or_semantic_names(self):
        import re
        text = self.lower("""package parent{Int secret=7;}
          package parent.child{public Int shown=secret;}
          package main{import parent.child;Int result=shown;print(result);}
        """)
        symbols = [node["label"] for node in parse_relations(text)["graph"]["nodes"] if node["kind"] == "Symbol"]
        renamed = {name: f"symbol_{index}" for index, name in enumerate(reversed(symbols))}
        token = re.compile(r'"(?:[^"\\]|\\.)*"|[A-Za-z_][A-Za-z0-9_.]*')
        changed = token.sub(lambda match: renamed.get(match[0], match[0]), text)
        first, second = run_relations(text), run_relations(changed)
        self.assertEqual(first["output"], second["output"])
        self.assertEqual(first["variables"], second["variables"])

    def test_all_ten_full_nod_examples_have_honest_execution_status(self):
        examples = sorted((ROOT / "nod").glob("*.nod"))
        self.assertGreaterEqual(len(examples), 10)
        for path in examples:
            with self.subTest(path=path.name):
                result = compare_nod(path.read_text())
                if path.name == "string_example.nod":
                    self.assertTrue(result["equivalent"])
                else:
                    self.assertFalse(result["equivalent"])
                    self.assertEqual(result["requirementRun"]["error"]["stage"], "unsupported")

    def test_unsupported_features_are_hard_errors_not_false_proofs(self):
        sources = [
            "package main{Define T:Type;}",
            "package main{class P:Prop{}}",
            "package main{class abstract A{func f() Int;}}",
            "package main{import sys.numbers;@@Nat n=Numbers.fromInt(2);}",
        ]
        for source in sources:
            with self.subTest(source=source), self.assertRaises(BridgesError) as caught:
                run_relations(self.lower(source))
            self.assertEqual(caught.exception.stage, "unsupported")

    def test_explicit_comparison_reports_unsupported_as_difference(self):
        result = compare_nod("package main{Define T:Type;}")
        self.assertFalse(result["equivalent"])
        self.assertEqual(result["requirementRun"]["error"]["stage"], "unsupported")

    def test_catalog_accounts_for_grouped_code_and_services(self):
        catalog = program_catalog()
        self.assertEqual({row["name"] for row in catalog["programs"]}, set(SCHEMAS))
        self.assertFalse(catalog["fullNodEquivalence"])
        self.assertGreater(catalog["metrics"]["uniqueProgramImplementationLines"], 200)
        self.assertTrue(catalog["sharedServices"])
        for row in catalog["programs"]:
            self.assertEqual((ROOT / row["file"]).read_text(), row["source"])
            self.assertIn(row["name"], row["groupedWith"])
            for dependency in row["dependsOn"]:
                self.assertIn(dependency, SCHEMAS)


if __name__ == "__main__":
    unittest.main()
