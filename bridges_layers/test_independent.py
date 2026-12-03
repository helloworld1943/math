from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Thread
import unittest
from unittest.mock import patch

from nod.language import run_source
from .independent import check, program_catalog
from .semantic_model import SCHEMAS
from .semantic_x import translate
from .server import Handler
from .test_semantic_x import MANUAL


def run(source, *, check_only=False):
    return check(translate(source)["text"], check_only=check_only)


class IndependentTests(unittest.TestCase):
    def test_imports_and_runs_with_nod_and_all_backends_blocked(self):
        script = """
import importlib.abc,json,sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        blocked=('nod','bridges_layers.nod_rules','bridges_layers.semantic_backend',
                 'bridges_layers.semantic_x','bridges_layers.x_language')
        if any(fullname==p or fullname.startswith(p+'.') for p in blocked):
            raise ImportError('Forbidden checker dependency: '+fullname)
sys.meta_path.insert(0,Block())
from bridges_layers.independent import check
r=check(sys.stdin.read(),check_only=False)
assert r['accepted'],r['error']
assert not any(name=='nod' or name.startswith('nod.') for name in sys.modules)
print(json.dumps(r['summary']['output']))
"""
        result = subprocess.run([sys.executable, "-c", script], input=MANUAL,
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), ["6"])

    def test_every_written_relation_has_its_own_catalog_entry(self):
        catalog = program_catalog()
        written = [item for item in catalog["rules"] if item["writtenInX"]]
        self.assertEqual({item["name"] for item in written}, set(SCHEMAS))
        function = next(item for item in written if item["name"] == "Req_IsFunction")
        self.assertIn("def is_function", function["source"])
        self.assertNotIn("def function_owner", function["source"])
        self.assertTrue(function["supported"])
        self.assertEqual(catalog["writtenRules"], len(SCHEMAS))
        self.assertTrue(all(item["supported"] for item in written))
        self.assertTrue(all(item["file"].startswith("bridges_layers/x_") for item in written))

    def test_function_classification_and_body_are_explicit_separate_obligations(self):
        result = run("package main {class F {} static func F.f(Int n) Int {return n+1;}print(F.f(3));}")
        self.assertTrue(result["accepted"], result["error"])
        names = {event["rule"] for event in result["events"]}
        self.assertTrue({"Req_IsFunction", "Req_FunctionSignature", "Req_Body", "Req_FunctionValid"} <= names)
        self.assertEqual(result["summary"]["output"], ["4"])

    def test_call_expansion_uses_shared_compatibility_and_arity(self):
        result = run("package main {class F {} static func F.f(Int n) Int {return n+n;}print(F.f(3));}")
        call = next(event for event in result["events"] if event["rule"] == "Req_Apply")
        children = [result["events"][child]["rule"] for child in call["children"]]
        self.assertEqual(children, ["Req_Callable", "Req_InstantiateCall", "Req_ArgumentsFit"])
        self.assertTrue(any(event["rule"] == "Req_TypeCompatible" for event in result["events"]))
        wrong = run("package main {class F {} static func F.f(Int n) Int {return n;}print(F.f());}")
        self.assertFalse(wrong["staticAccepted"])
        self.assertTrue(any(event["rule"] == "Req_SameArity" and event["status"] == "raised"
                            for event in wrong["events"]))

    def test_failure_does_not_execute_or_get_repaired_by_nod(self):
        source = "package main {class F {} static func F.f(Int n) Int {return n;}print(F.f(true));}"
        with patch("nod.runtime.World.run", side_effect=AssertionError("Nod oracle called")):
            result = run(source)
        self.assertFalse(result["accepted"])
        self.assertEqual(result["execution"]["status"], "not-run")
        self.assertIn("expected Int, got Bool", result["error"]["message"])

    def test_unsupported_relations_have_real_explicit_rejection_programs(self):
        source = "package main {class Box {Int n;}constructor func Box(Int n) Box {if(n>0){this.n=n;}else{this.n=0;}}}"
        result = run(source)
        self.assertFalse(result["accepted"])
        self.assertEqual(result["error"]["stage"], "unsupported")
        self.assertTrue(any(event["rule"] == "Req_Constructor" and event["status"] == "raised"
                            for event in result["events"]))
        self.assertEqual(result["execution"]["status"], "not-run")

    def test_all_nod_reference_imports_are_only_in_tests_not_checker(self):
        result = check(MANUAL, check_only=False)
        self.assertTrue(result["accepted"])
        self.assertNotIn("Nod", " ".join(event["rule"] for event in result["events"]))
        self.assertFalse(result["support"]["fullNodEquivalence"])

    def test_ordinary_recursion_has_checked_interface_assumptions(self):
        source = """package main {class F {}
static func F.fact(Int n) Int {if(n<=1){return 1;}else{return n*F.fact(n-1);}}
print(F.fact(6));}"""
        result = run(source)
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["720"])
        self.assertEqual(len([event for event in result["events"] if event["rule"] == "Req_FunctionSignature"]), 1)

    def test_mutation_local_shadowing_and_loops(self):
        source = """package main {class F {} Int x=10;
static func F.f(Int x) Int {Int total=0;Int i=0;while(i<x){total=total+i;i=i+1;}return total;}
print(F.f(4));print(x);}"""
        actual = run(source)
        self.assertEqual(actual["summary"]["output"], ["6", "10"])
        self.assertEqual(actual["summary"]["output"], run_source(source)["output"])

    def test_scalar_aliases_annotations_and_contextual_float_literals(self):
        sources = [
            "package main {class F {} TypeAlias A=Int;static func F.f(A n) A {TypeAlias B=Int;B x=n+1;return x:B;}print(F.f(3));}",
            "package main {class F {} static func F.f(Float n) Float {return n+1;}Float x=F.f(2);print(x);}",
            'package main {String message="hello";print(message+" λ");print(true==false);}',
            "package main {Int n;Float f;Bool b;String s;print(n);print(f);print(b);print(s);}",
        ]
        for source in sources:
            with self.subTest(source=source):
                result = run(source)
                self.assertTrue(result["accepted"], result["error"])
                self.assertEqual(result["summary"]["output"], run_source(source)["output"])

    def test_global_initializer_tracks_function_reads_and_forward_globals(self):
        source = """package main {class F {} Int result=F.value();Int offset=10;
static func F.value() Int {return offset+3;}print(result);}"""
        result = run(source)
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["13"])
        self.assertEqual(result["summary"]["initializationOrder"], ["offset", "result"])

    def test_cyclic_global_initialization_rejects(self):
        result = run("package main {Int x=y;Int y=x;print(x);}")
        self.assertFalse(result["accepted"])
        self.assertIn("Cyclic global initialization", result["error"]["message"])

    def test_const_writes_wrong_returns_and_bad_scope_reject(self):
        sources = [
            "package main {const Int x=3;x=4;}",
            "package main {const Int x;}",
            "package main {class F {} static func F.f(Int x) Int {return true;}}",
            "package main {class F {} static func F.f(Int x) Int {if(x>0){return x;}}}",
            "package main {if(true){Int x=1;}print(x);}",
        ]
        for source in sources:
            with self.subTest(source=source):
                result = run(source)
                self.assertFalse(result["accepted"])
                self.assertNotEqual(result["error"]["stage"], "unsupported")

    def test_runtime_failure_and_check_only_are_not_confused(self):
        text = translate("package main {print(1/0);}")["text"]
        checked = check(text)
        self.assertTrue(checked["accepted"])
        self.assertEqual(checked["execution"]["status"], "not-run")
        executed = check(text, check_only=False)
        self.assertTrue(executed["staticAccepted"])
        self.assertFalse(executed["accepted"])
        self.assertEqual(executed["execution"]["status"], "failed")
        self.assertEqual(executed["error"]["stage"], "runtime")
        self.assertEqual(executed["summary"], {})

    def test_integer_division_modulo_and_short_circuit(self):
        source = "package main {print(-7/3);print(-7%3);print(false && (1/0==0));}"
        result = run(source)
        self.assertEqual(result["summary"]["output"], ["-2", "-1", "false"])
        self.assertEqual(result["summary"]["output"], run_source(source)["output"])

    def test_user_packages_public_variables_and_static_methods(self):
        source = "package main {import lib;Int value=lib.F.twice(lib.value);print(value);}"
        sources = {"lib.nod": "package lib {public class F {} public Int value=3;public static func F.twice(Int n) Int {return n+n;}}"}
        result = check(translate(source, sources)["text"], check_only=False)
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["6"])
        private = {name: text.replace("public Int value", "Int value") for name, text in sources.items()}
        rejected = check(translate(source, private)["text"])
        self.assertFalse(rejected["accepted"])
        self.assertIn("Private", rejected["error"]["message"])

    def test_dynamic_nontermination_is_a_resource_error_not_static_success_fallback(self):
        result = run("package main {while(true){}}")
        self.assertTrue(result["staticAccepted"])
        self.assertFalse(result["accepted"])
        self.assertEqual(result["error"]["stage"], "limit")

    def test_graph_ownership_errors_have_actual_x_obligation_paths(self):
        text = MANUAL.replace("Req_InContext(p,u);", "Req_InContext(main,u);")
        result = check(text)
        self.assertFalse(result["accepted"])
        self.assertTrue(any(event["rule"] in ("Req_CompositionConstraint", "Req_CompositionTopology",
                                             "Req_CompositionOwnership")
                            and event["status"] == "raised"
                            for event in result["events"]))

    def test_runtime_uses_checked_bindings_without_running_the_type_checker_again(self):
        source = "package main {class F {} Int offset=3;static func F.f(Int n) Int {return n+offset;}print(F.f(4));}"
        text = translate(source)["text"]
        checked, executed = check(text), check(text, check_only=False)
        self.assertEqual(len(checked["events"]), len(executed["events"]))
        self.assertEqual(executed["summary"]["output"], ["7"])
        self.assertTrue(any(event["rule"] == "Req_Resolve" for event in executed["events"]))
        self.assertTrue(any(event["rule"] == "Req_PackageLookup" for event in executed["events"]))

    def test_default_cli_also_runs_with_nod_imports_denied(self):
        script = """
import importlib.abc,sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if fullname=='nod' or fullname.startswith('nod.'):
            raise ImportError('CLI imported Nod: '+fullname)
sys.meta_path.insert(0,Block())
from bridges_layers.x_cli import main
sys.argv=['x_cli',sys.argv[1],'--run']
raise SystemExit(main())
"""
        with tempfile.TemporaryDirectory(prefix="independent-x-cli-") as directory:
            path = Path(directory) / "program.x"
            path.write_text(MANUAL)
            result = subprocess.run([sys.executable, "-c", script, str(path)],
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["summary"]["output"], ["6"])

    def test_local_prefix_cannot_be_ignored_to_reach_a_package_function(self):
        source = """package main {class F {}
static func F.f() Int {return 1;}
static func F.g(Int F) Int {return F.f();}
print(F.g(3));}"""
        result = run(source)
        self.assertFalse(result["accepted"])
        self.assertEqual(result["error"]["stage"], "semantic")
        self.assertIn("instance type", result["error"]["message"])


class QuietHandler(Handler):
    def log_message(self, format, *args):
        pass


class IndependentTransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def request(self, method, path, payload=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=20)
        try:
            connection.request(method, path, body=json.dumps(payload) if payload is not None else None,
                               headers={"Content-Type": "application/json"})
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_primary_catalog_lists_x_not_nod_methods(self):
        status, result = self.request("GET", "/api/x/catalog")
        self.assertEqual(status, 200)
        entry = next(rule for rule in result["rules"] if rule["name"] == "Req_IsFunction")
        self.assertIn("def is_function", entry["source"])
        self.assertNotIn("nod/runtime.py", entry["file"])
        self.assertEqual(result["implementedWrittenRules"], result["writtenRules"])

    def test_primary_api_never_uses_available_nod_backend(self):
        with patch("nod.runtime.World.run", side_effect=AssertionError("Reference invoked")), \
             patch("bridges_layers.nod_rules.check", side_effect=AssertionError("Fallback invoked")):
            status, result = self.request("POST", "/api/x/check", {"text": MANUAL, "check_only": False})
        self.assertEqual(status, 200)
        self.assertTrue(result["accepted"])
        self.assertEqual(result["summary"]["output"], ["6"])

    def test_nod_reference_is_a_separate_explicit_action(self):
        status, result = self.request("POST", "/api/reference-nod/check",
                                      {"source": "package main {Int x=3;}", "sources": {}})
        self.assertEqual(status, 200)
        self.assertTrue(result["accepted"])
        self.assertIn("reference", result)


if __name__ == "__main__":
    unittest.main()
