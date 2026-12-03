import json
from pathlib import Path
import subprocess
import sys
import unittest

from nod.language import run_source
from .independent import check, program_catalog
from .semantic_x import translate

ROOT = Path(__file__).parent.parent


class ObjectLayerTests(unittest.TestCase):
    def compare(self, source, sources=None):
        x = translate(source, sources)["text"]
        actual = check(x, check_only=False)
        self.assertTrue(actual["accepted"], actual["error"])
        expected = run_source(source, sources=sources)
        self.assertEqual(actual["summary"]["output"], expected["output"])
        return actual, expected

    def reject(self, source, *, stage="semantic", message=None):
        result = check(translate(source)["text"], check_only=False)
        self.assertFalse(result["accepted"])
        self.assertEqual(result["execution"]["status"], "not-run")
        self.assertEqual(result["error"]["stage"], stage)
        if message:
            self.assertIn(message, result["error"]["message"])
        return result

    def test_literal_alias_identity_and_field_mutation(self):
        source = """package main {class Box {Int n;}
Box original=Box{n:2};Box alias=original;
alias.n=9;print(original.n);print(original==alias);print(original);}"""
        actual, expected = self.compare(source)
        self.assertEqual(actual["summary"]["variables"], expected["variables"])
        self.assertEqual(actual["summary"]["objects"], expected["objects"])

    def test_straight_line_constructor_and_instance_procedure(self):
        self.compare("""package main {class Counter {const String label;Int n;}
constructor func Counter(String label,Int n) Counter {this.label=label;this.n=n;}
func Counter.add(Int amount) {this.n=this.n+amount;}
Counter counter=Counter("shared",3);Counter alias=counter;
alias.add(4);print(counter.n);print(counter==alias);print(counter);}""")

    def test_named_constructor_and_instance_value_method(self):
        self.compare("""package main {class Box {Int n;}
constructor func Box.make(Int n) Box {this.n=n;}
func Box.get() Int {return this.n;}
Box b=Box.make(8);print(b.get());}""")

    def test_temporary_receivers_are_evaluated_once(self):
        self.compare("""package main {class Box {Int n;}class F {} Int calls=0;
static func F.make() Box {calls=calls+1;return Box{n:5};}
func Box.get() Int {return this.n;}
print(F.make().get());print(calls);print(F.make().Copy().n);print(calls);}""")

    def test_rhs_is_evaluated_before_complex_assignment_receiver(self):
        self.compare("""package main {class Box {Int n;}class F {} Box b=Box{n:0};Int order=0;
static func F.target() Box {order=order*10+2;return b;}
static func F.value() Int {order=order*10+1;return 7;}
F.target().n=F.value();print(order);print(b.n);}""")

    def test_shared_typed_nil_and_copy_are_distinct(self):
        actual, expected = self.compare("""package main {class Box {Int n;}
Box a=Box(nil);Box b=Box(nil);Box copied=a.Copy();
a.n=4;print(b.n);print(a==b);print(copied==a);print(a);print(copied);}""")
        self.assertEqual(actual["summary"]["objects"], expected["objects"])

    def test_default_declarations_are_fresh_but_nested_nil_defaults_share(self):
        actual, expected = self.compare("""package main {class Box {Int n;}class Holder {Box b;}
Holder a;Holder b;a.b.n=7;
print(a==b);print(a.b==b.b);print(b.b.n);print(a);}""")
        self.assertEqual(actual["summary"]["objects"], expected["objects"])

    def test_shallow_copy_duplicates_cells_not_nested_objects(self):
        self.compare("""package main {class Inner {Int n;}class Outer {Int n;Inner child;}
Outer a=Outer{n:1,child:Inner{n:2}};Outer copied;
copied=a.Copy();copied.n=5;copied.child.n=8;
print(a.n);print(a.child.n);print(a==copied);print(a.child==copied.child);}""")

    def test_recursive_nil_defaults_and_serialization(self):
        actual, expected = self.compare("""package main {class Link {Int n;Link next;}
Link a;Link b;a.next.n=3;print(b.next.n);print(a);print(a.next==a.next.next);}""")
        self.assertEqual(actual["summary"]["objects"], expected["objects"])

    def test_const_reference_is_shallow_but_const_field_cannot_be_reassigned(self):
        self.compare("""package main {class Box {Int n;}class Holder {const Box child;}
const Holder h=Holder{child:Box{n:1}};h.child.n=3;print(h.child.n);}""")
        self.reject("""package main {class Box {Int n;}class Holder {const Box child;}
Holder h=Holder{child:Box{n:1}};h.child=Box{n:3};}""", message="const field")

    def test_const_constructor_field_introduction_and_reassignment_rejection(self):
        self.compare("""package main {class Box {const Int n;}
constructor func Box(Int n) Box {this.n=n;}Box b=Box(3);print(b.n);}""")
        self.reject("""package main {class Box {const Int n;}
constructor func Box(Int n) Box {this.n=n;}Box b=Box(3);b.n=4;}""", message="const field")

    def test_class_aliases_in_fields_parameters_and_results(self):
        self.compare("""package main {class Box {TypeAlias A=Int;A value;}
constructor func Box(A value) Box {this.value=value;}
func Box.get() A {return this.value;}Box b=Box(4);print(b.get());}""")

    def test_type_only_erasure_does_not_restore_layout(self):
        self.compare("""package main {class Box {Int n;}Box b=Box{n:3};@@Box e=b;print(e==b);}""")
        self.reject("""package main {class Box {Int n;}Box b=Box{n:3};@@Box e=b;print(e.n);}""",
                    message="type-only")
        self.reject("""package main {class Box {Int n;}Box b=Box{n:3};@@Box e=b;Box again=e;}""",
                    message="Type mismatch")

    def test_match_can_explicitly_narrow_a_nominal_type_only_view(self):
        self.compare("""package main {class Box {Int n;}Box b=Box{n:3};@@Box e=b;
match e {case Box value {value.n=7;}}print(b.n);}""")

    def test_match_checked_return_paths(self):
        self.compare("""package main {class Box {Int n;}class F {}
static func F.read(@@Box b) Int {match b {case Box value {return value.n;}}}
print(F.read(Box{n:5}));}""")
        self.reject("""package main {class A {}class B {}A a;
match a {case B wrong {print(1);}}}""", message="does not belong")

    def test_duplicate_and_unknown_literal_fields_reject(self):
        self.reject("package main {class Box {Int n;}Box b=Box{n:1,n:2};}", message="Duplicate field")
        self.reject("package main {class Box {Int n;}Box b=Box{bad:1};}", message="Unknown field")

    def test_constructor_authority_cannot_be_bypassed(self):
        prefix = "class Box {Int n;}constructor func Box(Int n) Box {this.n=n;}"
        for expression in ("Box b;", "Box b=Box{n:3};", "Box b=nil;", "Box b=Box(nil);",
                           "Box b=Box(3);Box c=b.Copy();"):
            with self.subTest(expression=expression):
                self.reject("package main {" + prefix + expression + "}",
                            message=None if expression == "Box b=Box(nil);" else "constructor")

    def test_constructor_order_completeness_and_escape_checks(self):
        self.reject("""package main {class Box {Int a;Int b;}
constructor func Box(Int n) Box {this.b=n;this.a=n;}}""", message="declaration order")
        self.reject("""package main {class Box {Int a;Int b;}
constructor func Box(Int n) Box {this.a=n;}}""", message="uninitialized")
        self.reject("""package main {class Box {Int a;Int b;}
constructor func Box(Int n) Box {this.a=this.b;this.b=n;}}""", message="uninitialized")
        self.reject("""package main {class Box {Int n;}class F {}
static func F.consume(Box b) Int {return 1;}
constructor func Box() Box {this.n=F.consume(this);}}""", message="cannot escape")

    def test_constructor_control_flow_remains_explicitly_unsupported(self):
        self.reject("""package main {class Box {Int n;}
constructor func Box(Int n) Box {if(n>0){this.n=n;}else{this.n=0;}}}""",
                    stage="unsupported", message="control flow")

    def test_field_visibility_and_public_instance_methods(self):
        sources = {"lib.nod": """package lib {public class Box {Int n;}
public constructor func Box(Int n) Box {this.n=n;}
public func Box.get() Int {return this.n;}}"""}
        self.compare("package main {import lib;lib.Box b=lib.Box(4);print(b.get());}", sources)
        result = check(translate("package main {import lib;lib.Box b=lib.Box(4);print(b.n);}", sources)["text"])
        self.assertFalse(result["accepted"])
        self.assertIn("Private", result["error"]["message"])

    def test_record_initializer_reads_participate_in_global_order(self):
        self.compare("package main {class Box {Int n;}Box b=Box{n:value};Int value=7;print(b.n);}")

    def test_existing_full_string_example_now_runs_independently(self):
        self.compare((ROOT / "nod/string_example.nod").read_text())

    def test_no_type_checking_is_reentered_during_object_runtime(self):
        source = """package main {class Box {Int n;}constructor func Box(Int n) Box {this.n=n;}
func Box.get() Int {return this.n;}Box b=Box(3);print(b.get());}"""
        text = translate(source)["text"]
        checked, executed = check(text), check(text, check_only=False)
        self.assertTrue(executed["accepted"], executed["error"])
        self.assertEqual(len(checked["events"]), len(executed["events"]))

    def test_object_execution_works_with_nod_and_backend_imports_blocked(self):
        source = """package main {class Box {Int n;}constructor func Box(Int n) Box {this.n=n;}
func Box.add(Int n) {this.n=this.n+n;}Box b=Box(3);b.add(4);print(b.n);}"""
        script = """
import importlib.abc,json,sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        forbidden=('nod','bridges_layers.nod_rules','bridges_layers.semantic_backend','bridges_layers.semantic_x')
        if any(fullname==p or fullname.startswith(p+'.') for p in forbidden):
            raise ImportError('Forbidden dependency: '+fullname)
sys.meta_path.insert(0,Block())
from bridges_layers.independent import check
r=check(sys.stdin.read(),check_only=False)
assert r['accepted'],r['error']
print(json.dumps(r['summary']['output']))
"""
        result = subprocess.run([sys.executable, "-c", script], input=translate(source)["text"],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), ["7"])

    def test_object_rule_catalog_contains_real_programs_not_stubs(self):
        catalog = program_catalog()
        for name in ("Req_ClassValue", "Req_InitializerField", "Req_Member", "Req_Nil",
                     "Req_Constructor", "Req_TypeOnly", "Req_LayoutType", "Req_Match", "Req_Case",
                     "Req_Anonymous", "Req_Required", "Req_Abstract"):
            entry = next(rule for rule in catalog["rules"] if rule["name"] == name)
            self.assertTrue(entry["supported"], name)
            self.assertIn("x_object_rules.py", entry["file"])
            self.assertNotIn("def unsupported", entry["source"])

    def test_inferred_constructor_field_input_and_unused_ordinary_input(self):
        self.compare("""package main {class Box {const Int value;}
constructor func Box(value) Box {this.value=value;}
class F {}static func F.ignore(Int) Int {return 7;}
Box b=Box(8);print(b.value);print(F.ignore(3));}""")

    def test_numeric_conversions_remain_numeric_only(self):
        self.compare("package main {print(Float(3));print(Int(-3.7));}")
        self.reject("package main {print(Int(true));}", message="numeric")

    def test_explicit_copy_can_construct_a_constructor_controlled_object(self):
        self.compare("""package main {class Box {const Int n;}
constructor func Box(Int n) Box {this.n=n;}
func Box.Copy() Box {return Box(this.n);}
Box b=Box(3);Box copied=b.Copy();print(b==copied);print(copied.n);}""")

    def test_duplicate_cases_and_private_exported_nominal_types_reject(self):
        self.reject("""package main {class Box {}Box b;
match b {case Box x {print(1);}case Box y {print(2);}}}""", message="Duplicate")
        self.reject("""package main {class Hidden {}public class F {}
public static func F.expose() Hidden {return Hidden{};}}""", message="private")

    def test_existing_full_abstract_example_runs_independently(self):
        actual, expected = self.compare((ROOT / "nod/abstract_example.nod").read_text())
        self.assertEqual(actual["summary"]["variables"], expected["variables"])
        self.assertEqual(actual["summary"]["objects"], expected["objects"])

    def test_structural_methods_do_not_need_matching_parameter_names(self):
        self.compare("""package main {
class abstract Display {func set(Int value);func get() Int;}
class Box {Int n;}
func Box.set(Int differentlyNamed) {this.n=differentlyNamed;}
func Box.get() Int {return this.n;}
Box b=Box{n:2};Display view=b;view.set(9);print(view.get());print(b.n);print(view==b);
}""")

    def test_abstract_values_cannot_be_constructed_or_inspected_as_records(self):
        for expression in ("Display d;", "Display d=Display{};", "Display d=nil;",
                           "Display d=Display(nil);"):
            with self.subTest(expression=expression):
                self.reject("package main {class abstract Display {func get() Int;}" + expression + "}",
                            message="Abstract")
        self.reject("""package main {class abstract Display {func get() Int;}
class Box {Int n;}func Box.get() Int {return this.n;}Box b;Display d=b;print(d.n);}""",
                    message="type-only")

    def test_missing_and_incompatible_structural_methods_reject(self):
        self.reject("""package main {class abstract Display {func get() Int;}
class Box {}Box b;Display d=b;}""", message="Missing instance")
        self.reject("""package main {class abstract Display {func set(Int n);}
class Box {}func Box.set(Bool n) {}Box b;Display d=b;}""", message="Type mismatch")
        self.reject("""package main {class abstract Display {public func get() Int;}
class Box {}func Box.get() Int {return 1;}Box b;Display d=b;}""", message="public")

    def test_abstract_initializer_dispatch_requires_a_sequential_assignment(self):
        source = """package main {class abstract Display {func get() Int;}
class Box {}func Box.get() Int {return offset;}
Box b;Display d=b;Int result=d.get();Int offset=7;print(result);}"""
        self.reject(source, message="sequential assignment")
        self.compare(source.replace("Int result=d.get();", "Int result;result=d.get();"))

    def test_public_signatures_cannot_hide_private_transparent_aliases(self):
        self.reject("""package main {public class F {}TypeAlias Hidden=Int;
public static func F.expose(Hidden n) Int {return n;}}""", message="private type alias")


if __name__ == "__main__":
    unittest.main()
