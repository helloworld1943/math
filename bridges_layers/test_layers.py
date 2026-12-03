import ast
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
import unittest

from .engine import catalog
from .language import analyze
from .model import LanguageError, Program
from .server import EXAMPLES, Handler


def instances(result, rule):
    return [item for item in result["obligations"] if item["rule"] == rule]


def children(result, item):
    return [result["obligations"][index] for index in item["premises"]]


class LayerTests(unittest.TestCase):
    def test_example_observables(self):
        result = analyze(EXAMPLES["combined"][1])
        self.assertTrue(result["accepted"])
        self.assertEqual(result["execution"]["status"], "completed")
        self.assertEqual(result["output"], [26, 8])
        self.assertEqual(result["variables"], {"offset": 10, "result": 26})
        self.assertTrue(all(item["status"] == "satisfied" for item in result["obligations"]))

    def test_call_expansion_has_exact_executable_premises(self):
        result = analyze("fn twice(x:Int)->Int=x+x\nprint twice(3)")
        call = instances(result, "Req_ValidCall")[0]
        self.assertEqual([item["rule"] for item in children(result, call)],
                         ["Req_Callable", "Req_ArgumentsFit"])
        arguments = children(result, call)[1]
        self.assertEqual([item["rule"] for item in children(result, arguments)],
                         ["Req_SameArity", "Req_ArgumentFits"])
        argument = children(result, arguments)[1]
        self.assertEqual([item["rule"] for item in children(result, argument)],
                         ["Req_ExpressionFits"])
        fit = children(result, argument)[0]
        self.assertEqual([item["rule"] for item in children(result, fit)],
                         ["Req_TypeOf", "Req_TypeCompatible"])
        self.assertEqual(call["result"], "Int")

    def test_common_compatibility_is_one_shared_judgment(self):
        result = analyze(EXAMPLES["sharing"][1])
        compatible = instances(result, "Req_TypeCompatible")
        self.assertEqual(len(compatible), 1)
        self.assertEqual(compatible[0]["arguments"], ["Int", "Int"])
        uses = sum(item["premises"].count(compatible[0]["id"]) for item in result["obligations"])
        self.assertGreaterEqual(uses, 3)
        self.assertEqual(len(instances(result, "Req_FunctionValid")), 1)
        self.assertEqual(len(instances(result, "Req_ValidCall")), 2)
        self.assertEqual(result["output"], [20, 20])

    def test_annotated_binding_is_not_assumed_true(self):
        result = analyze("let x:Int=True\nprint x")
        self.assertFalse(result["accepted"])
        failure = instances(result, "Req_TypeCompatible")[0]
        self.assertEqual(failure["status"], "violated")
        self.assertIn("expected Int, got Bool", failure["message"])
        self.assertEqual(result["runtimeSteps"], 0)
        self.assertEqual(result["variables"], {})

    def test_wrong_argument_blocks_ancestors_and_never_executes(self):
        result = analyze(EXAMPLES["mismatch"][1])
        self.assertFalse(result["accepted"])
        call = instances(result, "Req_ValidCall")[0]
        self.assertEqual(call["status"], "blocked")
        self.assertIn("Premise #", call["message"])
        self.assertNotIn("expected Int, got Bool", call["message"])
        failures = [item for item in result["obligations"] if item["status"] == "violated"]
        self.assertEqual([item["rule"] for item in failures], ["Req_TypeCompatible"])
        self.assertEqual(result["execution"]["status"], "not-run")
        self.assertEqual(result["output"], [])
        self.assertEqual(result["runtimeEvents"], [])

    def test_arity_failure_does_not_invent_unvisited_argument_checks(self):
        result = analyze(EXAMPLES["arity"][1])
        failure = instances(result, "Req_SameArity")[0]
        self.assertEqual(failure["status"], "violated")
        self.assertEqual(instances(result, "Req_ArgumentFits"), [])
        self.assertFalse(result["accepted"])
        self.assertEqual(result["runtimeSteps"], 0)

    def test_invalid_body_is_not_a_callable_contract(self):
        result = analyze(EXAMPLES["body"][1])
        self.assertFalse(result["accepted"])
        self.assertEqual(instances(result, "Req_FunctionValid")[0]["status"], "blocked")
        self.assertEqual(instances(result, "Req_Callable")[0]["status"], "blocked")
        self.assertEqual(instances(result, "Req_ArgumentsFit"), [])

    def test_runtime_failure_is_not_static_rejection(self):
        result = analyze(EXAMPLES["runtime"][1])
        self.assertTrue(result["accepted"])
        self.assertTrue(all(item["status"] == "satisfied" for item in result["obligations"]))
        self.assertEqual(result["execution"], {"status": "failed", "error": "Integer division by zero"})
        self.assertEqual(result["output"], [])
        self.assertGreater(result["runtimeSteps"], 0)

    def test_check_only_invokes_no_runtime_even_for_zero_division(self):
        result = analyze(EXAMPLES["runtime"][1], check_only=True)
        self.assertTrue(result["accepted"])
        self.assertEqual(result["execution"]["status"], "not-run")
        self.assertEqual(result["runtimeSteps"], 0)
        self.assertEqual(result["output"], [])
        with self.assertRaisesRegex(LanguageError, "Boolean"):
            analyze("", check_only=1)

    def test_nominal_parameters_are_explicit_assumptions(self):
        result = analyze(EXAMPLES["nominal"][1])
        self.assertTrue(result["accepted"])
        self.assertEqual(result["variables"], {})
        self.assertEqual(result["output"], [])
        parameter = next(node for node in result["descriptions"] if node["kind"] == "parameter")
        self.assertEqual(parameter["declaredType"], "Token")
        bad = analyze(EXAMPLES["nominal"][1] + "\nprint identity(3)")
        self.assertFalse(bad["accepted"])

    def test_booleans_have_distinct_type_and_runtime_value(self):
        result = analyze("fn identity(x:Bool)->Bool=x\nprint identity(False)")
        self.assertTrue(result["accepted"])
        self.assertIs(result["output"][0], False)
        self.assertFalse(analyze("print True+1")["accepted"])

    def test_parameter_shadowing_and_nested_calls(self):
        result = analyze("let x=10\nfn first(x:Int)->Int=x+1\n"
                         "fn second(x:Int)->Int=first(x)*x\nprint second(4)\nprint x")
        self.assertEqual(result["output"], [20, 10])

    def test_zero_arity_and_multiple_arguments(self):
        result = analyze("fn answer()->Int=42\nfn sub(x:Int,y:Int)->Int=x-y\nprint sub(answer(),2)")
        self.assertEqual(result["output"], [40])

    def test_unknown_names_types_and_noncallable_values_are_judgment_failures(self):
        for source in ("print missing", "fn f(x:Absent)->Int=1", "print 3(1)",
                       "let x=3\nprint x(1)", "fn f(x:Int)->Int=f(x)"):
            if source == "print 3(1)":
                with self.assertRaisesRegex(LanguageError, "Unsupported expression"):
                    analyze(source)
                continue
            with self.subTest(source=source):
                result = analyze(source)
                self.assertFalse(result["accepted"])
                self.assertTrue(any(item["status"] == "violated" for item in result["obligations"]))

    def test_semantic_dag_can_be_replayed_from_premises(self):
        for _, source in EXAMPLES.values():
            result = analyze(source)
            for item in result["obligations"]:
                premises = children(result, item)
                if item["status"] == "satisfied":
                    self.assertTrue(all(child["status"] == "satisfied" for child in premises))
                elif item["status"] == "blocked":
                    self.assertTrue(any(child["status"] != "satisfied" for child in premises))
            seen, visiting = set(), set()

            def visit(index):
                self.assertNotIn(index, visiting)
                if index in seen:
                    return
                visiting.add(index)
                for child in result["obligations"][index]["premises"]:
                    visit(child)
                visiting.remove(index)
                seen.add(index)

            for root in result["roots"]:
                visit(root["id"])
            self.assertEqual(len(seen), len(result["obligations"]))

    def test_descriptions_are_real_node_graph_with_shared_targets(self):
        program = Program.parse("let x=10\nprint x+x")
        snapshot = program.graph.commit()
        operation = next(node for node, item in program.descriptions.items() if item.kind == "operation")
        self.assertEqual(snapshot.get_output_count(operation), 1)
        self.assertEqual(json.loads(operation.value)["argumentSlots"], [0, 0])
        result = analyze("let x=10\nprint x+x")
        operation = next(node for node in result["descriptions"] if node["kind"] == "operation")
        self.assertEqual(operation["arguments"], operation["physicalTargets"] * 2)

    def test_rule_catalog_has_real_code_and_all_contract_fields(self):
        entries = catalog()
        self.assertEqual(len(entries), 10)
        for entry in entries:
            for key in ("meaning", "inputs", "assumptions", "conclusion", "primitive", "source", "layer"):
                self.assertTrue(entry[key], (entry["name"], key))
            module = ast.parse(entry["source"])
            self.assertTrue(any(isinstance(node, ast.FunctionDef) for node in module.body))
        compatibility = [entry for entry in entries if entry["name"] == "Req_TypeCompatible"]
        self.assertEqual(len(compatibility), 1)

    def test_no_other_language_imports(self):
        script = """
import importlib.abc, sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in ('nod','bridges','bridges_req','bridges_somestrangetry'):
            raise ImportError('Unexpected old language import: '+fullname)
sys.meta_path.insert(0,Block())
from bridges_layers.language import analyze
assert analyze('fn f(x:Int)->Int=x+x\\nprint f(3)')['output']==[6]
"""
        result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_syntax_and_limits(self):
        for source, message in (
            ("let x=(", "Invalid expression"),
            ("let x=1\nlet x=2", "Duplicate"),
            ("fn f(x:Int,x:Int)->Int=x", "Duplicate"),
            ("print (1).__class__", "Unsupported expression"),
            ("print __import__('os')", "Unsupported expression"),
            ("print 2**3", "Unsupported expression"),
            ("x=2", "Expected"),
            ("print " + "+".join(["1"] * 100), "Expression limit"),
            ("print " + "9" * 1300, "4096"),
        ):
            with self.subTest(source=source[:60]), self.assertRaisesRegex(LanguageError, message):
                analyze(source)
        with self.assertRaisesRegex(LanguageError, "32000"):
            analyze(" " * 32001)

    def test_cli_status_reflects_static_and_runtime_failure(self):
        with tempfile.TemporaryDirectory(prefix="bridges-layers-") as directory:
            path = Path(directory) / "program.bridge"
            for source, status in (("print 2+3", 0), (EXAMPLES["mismatch"][1], 1),
                                   ("print 1//0", 1), ("print (", 1)):
                path.write_text(source)
                result = subprocess.run([sys.executable, "-m", "bridges_layers.slice_cli", str(path)],
                                        capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_exact_source_expression_and_integer_boundaries(self):
        self.assertTrue(analyze(" " * 32000, check_only=True)["accepted"])
        Program.parse("print " + "+".join(["1"] * 83))  # 248 AST nodes.
        with self.assertRaisesRegex(LanguageError, "250"):
            Program.parse("print " + "+".join(["1"] * 84))  # 251 AST nodes.
        allowed = str(1 << 4095)
        result = analyze("print " + allowed)
        self.assertEqual(result["output"], [1 << 4095])
        overflow = analyze("print " + allowed + "*2")
        self.assertTrue(overflow["accepted"])
        self.assertEqual(overflow["execution"]["status"], "failed")
        self.assertIn("4096", overflow["execution"]["error"])
        self.assertEqual(overflow["output"], [])

    def test_runtime_depth_failure_does_not_change_typing_judgments(self):
        lines = ["fn f0(x:Int)->Int=x"]
        lines.extend(f"fn f{index}(x:Int)->Int=f{index-1}(x)" for index in range(1, 70))
        lines.append("print f69(1)")
        result = analyze("\n".join(lines))
        self.assertTrue(result["accepted"])
        self.assertEqual(result["execution"]["status"], "failed")
        self.assertIn("64 levels", result["execution"]["error"])
        self.assertEqual(result["output"], [])


class QuietHandler(Handler):
    def log_message(self, format, *args):
        pass


class ServerTests(unittest.TestCase):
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

    def request(self, method, path, payload=None, headers=None, raw=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        body = json.dumps(payload).encode() if raw is None and payload is not None else raw
        outgoing = {"Content-Type": "application/json"} if body else {}
        outgoing.update(headers or {})
        try:
            connection.request(method, path, body=body, headers=outgoing)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_assets_and_private_paths(self):
        for path, mime in (("/", "text/html"), ("/app.js", "text/javascript"), ("/style.css", "text/css")):
            status, headers, body = self.request("GET", path)
            self.assertEqual(status, 200)
            self.assertIn(mime, headers["Content-Type"])
            self.assertTrue(body)
            self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        for path in ("/../nod/runtime.py", "/rules.py", "/missing"):
            self.assertEqual(self.request("GET", path)[0], 404)

    def test_catalog_lists_all_rules_examples_and_actual_shared_source(self):
        status, _, body = self.request("GET", "/api/catalog")
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertEqual(len(result["rules"]), 10)
        self.assertEqual(len(result["examples"]), 7)
        for item in result["shared"]:
            self.assertEqual(item["source"], (Path(__file__).parent / item["file"]).read_text())

    def test_analyze_transport_distinguishes_valid_report_and_bad_request(self):
        for key in ("combined", "mismatch", "runtime"):
            status, _, body = self.request("POST", "/api/analyze", {"source": EXAMPLES[key][1]})
            self.assertEqual(status, 200)
            result = json.loads(body)
            self.assertTrue(result["ok"])  # Report produced, not static acceptance.
            self.assertEqual(result["accepted"], key != "mismatch")
        for payload in ({}, [], {"source": 1}, {"source": "", "check_only": "yes"},
                        {"source": "", "extra": True}, {"source": "print ("}):
            self.assertEqual(self.request("POST", "/api/analyze", payload)[0], 400)

    def test_transport_boundaries(self):
        self.assertEqual(self.request("GET", "/", headers={"Host": "evil.invalid"})[0], 403)
        self.assertEqual(self.request("POST", "/api/analyze", {"source": "print 1"},
                                      headers={"Origin": "https://evil.invalid"})[0], 403)
        self.assertEqual(self.request("POST", "/api/other", {"source": ""})[0], 404)
        self.assertEqual(self.request("POST", "/api/analyze", raw=b"\xff")[0], 400)
        self.assertEqual(self.request("POST", "/api/analyze", raw=b"{")[0], 400)
        self.assertEqual(self.request("POST", "/api/analyze", raw=b"x",
                                      headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.request("POST", "/api/analyze", raw=b"x",
                                      headers={"Content-Length": "200001"})[0], 413)


if __name__ == "__main__":
    unittest.main()
