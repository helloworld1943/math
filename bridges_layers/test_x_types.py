import json
import subprocess
import sys
import unittest

from nod.language import run_source
from .independent import check, program_catalog
from .semantic_x import translate
from .semantic_model import Model
from .semantic_model import SCHEMAS


class TypeLayerTests(unittest.TestCase):
    def run_x(self, source, sources=None, *, check_only=False):
        return check(translate(source, sources)["text"], check_only=check_only)

    def compare(self, source):
        actual = self.run_x(source)
        self.assertTrue(actual["accepted"], actual["error"])
        expected = run_source(source)
        self.assertEqual(actual["summary"].get("output", []), expected["output"])
        return actual

    def reject(self, source, message=None, *, stage="semantic", sources=None):
        result = self.run_x(source, sources)
        self.assertFalse(result["accepted"])
        self.assertEqual(result["error"]["stage"], stage)
        if message:
            self.assertIn(message, result["error"]["message"])
        return result

    def test_all_five_relations_have_real_independent_programs(self):
        catalog = program_catalog()
        self.assertEqual(catalog["implementedWrittenRules"], len(SCHEMAS))
        for name in ("Req_Define", "Req_FunctionType", "Req_DependentFunctionType", "Req_Contract", "Req_Check"):
            rule = next(rule for rule in catalog["rules"] if rule["name"] == name)
            self.assertTrue(rule["supported"])
            self.assertIn("x_type_rules.py", rule["file"])
            self.assertNotIn("def unsupported", rule["source"])

    def test_function_value_call_and_named_static_body(self):
        self.compare("""package main {class F {}
static func F.inc(Int n) Int {return n+1;}
TypeAlias H=Int->Int;H h=F.inc;print(h(3));}""")

    def test_higher_order_function_parameter(self):
        self.compare("""package main {class F {}TypeAlias H=Int->Int;
static func F.inc(Int n) Int {return n+1;}
static func F.twice(H h,Int n) Int {return h(h(n));}
print(F.twice(F.inc,3));}""")

    def test_stored_function_field(self):
        self.compare("""package main {class F {}TypeAlias H=Int->Int;
static func F.inc(Int n) Int {return n+1;}
class Box {H apply;}Box b=Box{apply:F.inc};print(b.apply(3));}""")

    def test_function_returning_a_function(self):
        self.compare("""package main {class F {}TypeAlias H=Int->Int;
static func F.inc(Int n) Int {return n+1;}
static func F.make() H {return F.inc;}
H h=F.make();print(h(3));}""")

    def test_function_signature_mismatch_and_noncallable_values_reject(self):
        self.reject("""package main {class F {}TypeAlias H=Int->Int;
static func F.wrong(Bool n) Int {return 1;}H h=F.wrong;}""", "Type mismatch")
        self.reject("package main {Int x=3;print(x(4));}", "not callable")

    def test_function_result_view_can_erase_layout_covariantly(self):
        self.compare("""package main {class Box {Int n;}class F {}
TypeAlias H=Box->@@Box;
static func F.id(Box b) Box {return b;}
H h=F.id;Box b=Box{n:3};@@Box result;result=h(b);print(result==b);}""")

    def test_function_values_require_explicit_initialization(self):
        self.reject("package main {TypeAlias H=Int->Int;H h;}", "No default")

    def test_generic_identity_with_type_valued_arguments(self):
        self.compare("""package main {class F:Sort(2) {TypeAlias H=((A:Type)->(x:A)->A);}
static func H F.id {return x;}
print(F.id(Int,3));print(F.id(Float,2));print(F.id(String,"hello"));}""")

    def test_generic_type_argument_restricts_the_following_value(self):
        self.reject("""package main {class F:Sort(2) {TypeAlias H=((A:Type)->(x:A)->A);}
static func H F.id {return x;}print(F.id(Int,true));}""", "expected Int")

    def test_dependent_interfaces_use_explicit_class_contracts(self):
        self.reject("""package main {class F {}
static func F.id(Type A,A x) A {return x;}}""", "whole-function contract")
        self.reject("""package main {class F {}TypeAlias H=((x:Int)->Int);
static func H F.f {return x;}}""", "class-owned")

    def test_generic_signature_uses_explicit_symbolic_assumptions(self):
        result = self.compare("""package main {class F:Sort(2) {TypeAlias H=((A:Type)->(x:A)->A);}
static func H F.id {return x;}print(F.id(Int,3));}""")
        rules = {event["rule"] for event in result["events"]}
        self.assertTrue({"Req_BinderAssumption", "Req_Contract", "Req_InstantiateCall"} <= rules)

    def test_named_complete_contract_supplies_body_parameters(self):
        self.compare("""package main {class F:Sort(2) {TypeAlias H=((T:Type)->(x:T)->T);}
static func H F.id {return x;}
print(F.id(Int,3));print(F.id(String,"hello"));}""")

    def test_contract_partial_application(self):
        self.compare("""package main {class F:Sort(2) {TypeAlias H=((T:Type)->(x:T)->T);}
static func H F.id {return x;}
TypeAlias N=Int->Int;N h=F.id(Int);print(h(4));}""")

    def test_contract_body_cannot_ignore_its_declared_result(self):
        self.reject("""package main {class F:Sort(2) {TypeAlias H=((T:Type)->(x:T)->T);}
static func H F.bad {return true;}}""", "Type mismatch")

    def test_alpha_equivalent_binders_do_not_change_a_contract(self):
        self.compare("""package main {class F:Sort(2) {TypeAlias H=((T:Type)->(x:T)->T);}
TypeAlias K=((A:Type)->(value:A)->A);
static func H F.id {return x;}const K h=F.id;print(h(Int,3));}""")

    def test_universe_successor_and_function_formation_levels(self):
        result = self.run_x("""package main {
TypeAlias H=((T:Type)->(x:T)->T);
check H:Sort(2);print(999);
}""")
        self.assertTrue(result["accepted"], result["error"])
        self.assertTrue(result["checkOnly"])
        self.assertEqual(result["execution"]["status"], "not-run")
        self.assertIn("formalReports", result["summary"])
        self.assertNotIn("output", result["summary"])

    def test_higher_universe_record_can_store_a_type_value(self):
        self.compare("""package main {class Holder:Sort(2) {const Type a;}
Holder h=Holder{a:Int};print(h.a);}""")

    def test_wrong_universe_and_self_typed_universes_reject(self):
        self.reject("package main {const Type T=Type;}", "Universe mismatch")
        self.reject("package main {TypeAlias H=((T:Type)->T);check H:Type;}", "Universe mismatch")
        self.reject("package main {Define Bad:Bool;}", "concrete Sort")

    def test_type_value_computation_is_independent_and_effect_free(self):
        self.compare("""package main {class F {}
static func F.typeId(Type A) Type {return A;}
TypeAlias A=F.typeId(Int);A x=3;print(x);}""")

    def test_mutable_type_dependencies_and_effectful_type_evaluation_reject(self):
        self.reject("package main {Type A=Int;A x=3;}", "mutable storage")
        self.reject("""package main {class F {}static func F.choose() Type {print(1);return Int;}
TypeAlias A=F.choose();A x=3;}""", "effect-free")
        self.reject("""package main {class F:Sort(2) {TypeAlias H=((A:Type)->(x:A)->A);}
static func H F.id {A=Bool;return x;}}""",
                    "dependency invalidation", stage="unsupported")

    def test_direct_variable_identity_cannot_bypass_type_binding_stability(self):
        source = """package main {class F:Sort(2) {TypeAlias H=((A:Type)->(x:A)->A);}
static func H F.id {A=Bool;return x;}}"""
        text = translate(source)["text"]
        # Exercise the semantic stability guard independently of opaque source
        # boundaries, which already prevent this cross-context identity access.
        text = "\n".join(f"node {line.split()[1]};" if line.startswith("context ") else line
                         for raw in text.splitlines() if (line := raw.strip()) != "}")
        model = Model(text)
        assignment = next(row for row in model.records if row.name == "Req_Assign")
        target = assignment.arguments[1].name
        binder = next(row.arguments[0].name for row in model.records
                      if row.name == "Req_Name" and row.arguments[1] == "A")
        rows = text.splitlines()
        rows[assignment.line - 1] = rows[assignment.line - 1].replace(", " + target + ",", ", " + binder + ",")
        rows = [line for line in rows if line != f"node {target};" and not line.startswith(f"Req_Reference({target},")]
        result = check("\n".join(rows))
        self.assertFalse(result["accepted"])
        self.assertEqual(result["error"]["stage"], "unsupported")
        self.assertIn("dependency invalidation", result["error"]["message"])

    def test_define_does_not_create_an_inhabitant(self):
        self.reject("package main {Define A:Type;A x=3;}", "Type mismatch")
        self.reject("package main {Define A:Type;A x;}", "explicit constructor")

    def test_owned_layout_can_construct_a_defined_nominal_type(self):
        self.compare("""package main {Define A:Type;class Mk {Int value;}
constructor func Mk(Int value) Mk@A {this.value=value;}
Mk@A a=Mk(3);print(a.value);}""")

    def test_defined_data_type_can_have_multiple_constructor_layouts(self):
        self.compare("""package main {Define Nat:Type;
class Zero {}constructor func Zero() Zero@Nat {}
class Succ {const Nat previous;}constructor func Succ(Nat previous) Succ@Nat {this.previous=previous;}
class N {}static func N.toInt(Nat n) Int {
match n {case Zero z {return 0;}case Succ s {return 1+N.toInt(s.previous);}}}
Nat three=Succ(Succ(Succ(Zero())));print(N.toInt(three));}""")

    def test_foreign_layout_cannot_introduce_someone_elses_type(self):
        source = "package main {import lib;class Forged {}constructor func Forged() Forged@lib.A {}}"
        result = self.run_x(source, {"lib.nod": "package lib {public Define A:Type;}"})
        self.assertFalse(result["accepted"])
        self.assertIn("foreign semantic type", result["error"]["message"])

    def test_primitive_proof_constructor_and_opacity(self):
        self.compare("""package main {Define P:Prop;class Intro {Int hidden;}
constructor func Intro(Int hidden) Intro@P {this.hidden=hidden;}
@@P h=Intro(3);print(h);}""")
        self.reject("""package main {Define P:Prop;class Intro {Int hidden;}
constructor func Intro(Int hidden) Intro@P {this.hidden=hidden;}
Intro@P h=Intro(3);print(h.hidden);}""", "opaque")
        self.compare("""package main {class P:Prop {const Int hidden;}
constructor func P(Int hidden) P {this.hidden=hidden;}
P h=P(3);print(h);}""")

    def test_boolean_and_default_values_are_not_proof_evidence(self):
        self.reject("package main {Define P:Prop;P h=true;}", "Type mismatch")
        self.reject("package main {Define P:Prop;P h;}", "explicit constructor")

    def test_recursive_and_runtime_requirement_proofs_reject(self):
        self.reject("""package main {Define P:Prop;class F {}
static func F.bad() P {return F.bad();}}""", "Recursive definitions")
        self.reject("""package main {Define P:Prop;class Intro {}
constructor func Intro() Intro@P {}class F {}
static func F.bad() P {require(true);return Intro();}}""", "runtime control")

    def test_partial_data_cannot_be_smuggled_into_a_proof_constructor(self):
        self.reject("""package main {Define Empty:Type;Define P:Prop;
class Intro {Empty value;}constructor func Intro(Empty value) Intro@P {this.value=value;}
class F {}static func F.loop() Empty {return F.loop();}
@@P evidence=Intro(F.loop());check evidence:P;}""", "Recursive definitions")
        self.reject("""package main {Define P:Prop;class Intro {Int value;}
constructor func Intro(Int value) Intro@P {this.value=value;}
@@P evidence=Intro(1/0);check evidence:P;}""", "division by zero")
        self.reject("""package main {Define Empty:Type;Define P:Prop;
class Intro {Empty value;}constructor func Intro(Empty value) Intro@P {this.value=value;}
class Holder {Empty value;}class F {}static func F.loop() Empty {return F.loop();}
const Holder data=Holder{value:F.loop()};
@@P evidence=Intro(data.value);check evidence:P;}""", "Recursive definitions")

    def test_dependent_proof_identity_does_not_manufacture_evidence(self):
        self.compare("""package main {class Truth:Prop {}constructor func Truth() Truth {}
class F {TypeAlias H=((p:Prop)->(h:p)->p);}static func H F.id {return h;}
Truth h=F.id(Truth,Truth());print(h);}""")

    def test_prop_valued_pi_is_impredicative(self):
        result = self.run_x("""package main {
TypeAlias H=((p:Prop)->(h:p)->p);
check H:Prop;
}""")
        self.assertTrue(result["accepted"], result["error"])

    def test_pure_predicate_application_can_form_a_pi_codomain(self):
        result = self.run_x("""package main {
class Truth:Prop {}constructor func Truth() Truth {}
class F {}static func F.truth(Int n) Prop {return Truth;}
TypeAlias H=((n:Int)->F.truth(n));check H:Prop;
}""")
        self.assertTrue(result["accepted"], result["error"])

    def test_formal_check_records_real_type_judgment_without_execution(self):
        result = self.run_x("package main {Int value=3;check value:Int;print(999);}")
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["execution"]["status"], "not-run")
        self.assertEqual(len(result["summary"]["formalReports"]), 1)
        self.reject("package main {Int value=3;check value:Bool;}", "Type mismatch")

    def test_all_new_type_rules_execute_with_nod_and_backends_blocked(self):
        source = """package main {class F:Sort(2) {TypeAlias H=((T:Type)->(x:T)->T);}
static func H F.id {return x;}
print(F.id(Int,3));}"""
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
        self.assertEqual(json.loads(result.stdout), ["3"])


if __name__ == "__main__":
    unittest.main()
