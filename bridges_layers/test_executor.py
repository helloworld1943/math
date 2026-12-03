from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
import unittest

from .executor import execute
from .server import Handler
from .x_syntax import XError

EXAMPLE = Path(__file__).with_name("direct_example.x")


class ExecutorTests(unittest.TestCase):
    def command(self, *args, text=None):
        return subprocess.run([sys.executable, "-m", "bridges_layers", *map(str, args)],
                              input=text, capture_output=True, text=True, timeout=20)

    def test_handwritten_example_runs_from_the_default_package_command(self):
        result = self.command(EXAMPLE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "15\n")
        self.assertEqual(result.stderr, "")

    def test_stdin_does_not_need_a_saved_file_or_original_source(self):
        result = self.command("-", text=EXAMPLE.read_text())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "15\n")

    def test_check_only_has_no_program_output(self):
        result = self.command(EXAMPLE, "--check-only")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn("not executed", result.stderr)

    def test_json_and_trace_modes_are_explicit(self):
        result = self.command(EXAMPLE, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["summary"]["output"], ["15"])
        self.assertNotIn("events", report)
        self.assertNotIn("runtimeTrace", report)
        traced = self.command(EXAMPLE, "--trace")
        self.assertEqual(traced.returncode, 0, traced.stderr)
        self.assertTrue(json.loads(traced.stdout)["events"])
        self.assertTrue(json.loads(traced.stdout)["runtimeTrace"])

    def test_execute_api_uses_the_same_checker_and_runtime(self):
        result = execute(EXAMPLE.read_text())
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["15"])
        self.assertEqual(result["execution"]["status"], "completed")
        checked = execute(EXAMPLE.read_text(), check_only=True)
        self.assertEqual(checked["execution"]["status"], "not-run")

    def test_rejected_programs_do_not_print_success_or_partial_output(self):
        wrong_type = EXAMPLE.read_text().replace('Req_BuiltinType(Int, "Int");', 'Req_BuiltinType(Int, "Bool");')
        result = self.command("-", text=wrong_type)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("semantic", result.stderr)
        self.assertIn("Type mismatch", result.stderr)

    def test_runtime_failure_is_nonzero_and_never_looks_like_execution_success(self):
        text = EXAMPLE.read_text().replace('Req_Operation(sum, "+", x, five);',
                                          'Req_Operation(sum, "/", x, five);')
        text = text.replace("Req_IntegerLiteral(five, 5);", "Req_IntegerLiteral(five, 0);")
        result = self.command("-", text=text)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("Division by zero", result.stderr)

    def test_formal_checks_suppress_runtime_even_in_executor_mode(self):
        text = EXAMPLE.read_text().replace("node output;", "node output;\nnode request;")
        text = text.replace("Req_CheckProgram(program);",
                            "Req_Check(request, x);\nReq_InContext(main, request);\n"
                            "Req_Item(main, 2, request);\nReq_CheckProgram(program);")
        result = self.command("-", text=text)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn("not executed", result.stderr)
        report = self.command("-", "--json", text=text)
        self.assertTrue(json.loads(report.stdout)["summary"]["formalReports"])

    def test_nod_like_draft_is_rejected_not_silently_translated(self):
        for text in ("package main {print(1);}", "// draft\npackage logic {program {P*=v1*;}}"):
            result = self.command("-", text=text)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            self.assertIn("Nod-like source, not Language X", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        with self.assertRaises(XError):
            execute("package main {}")

    def test_missing_and_invalid_utf8_files_fail_explicitly(self):
        with tempfile.TemporaryDirectory(prefix="x-executor-") as directory:
            path = Path(directory) / "missing.x"
            self.assertEqual(self.command(path).returncode, 1)
            path.write_bytes(b"\xff")
            invalid = self.command(path)
            self.assertEqual(invalid.returncode, 1)
            self.assertNotIn("Traceback", invalid.stderr)

    def test_default_command_needs_no_site_packages(self):
        result = subprocess.run([sys.executable, "-S", "-m", "bridges_layers", str(EXAMPLE)],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "15\n")

    def test_executor_runs_with_nod_and_translators_blocked(self):
        script = """
import importlib.abc,json,sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        forbidden=('nod','bridges_layers.nod_rules','bridges_layers.semantic_backend',
                   'bridges_layers.semantic_x','bridges_layers.x_language')
        if any(fullname==p or fullname.startswith(p+'.') for p in forbidden):
            raise ImportError('Unexpected executor dependency: '+fullname)
sys.meta_path.insert(0,Block())
from bridges_layers.executor import execute
result=execute(sys.stdin.read())
assert result['accepted'],result['error']
assert not any(name=='nod' or name.startswith('nod.') for name in sys.modules)
print(json.dumps(result['summary']['output']))
"""
        result = subprocess.run([sys.executable, "-c", script], input=EXAMPLE.read_text(),
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), ["15"])


class QuietHandler(Handler):
    def log_message(self, format, *args):
        pass


class DirectModeTransportTests(unittest.TestCase):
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
            return response.status, response.read()
        finally:
            connection.close()

    def test_direct_mode_page_exposes_file_opening_and_execution(self):
        status, body = self.request("GET", "/?mode=x")
        self.assertEqual(status, 200)
        for marker in (b'id="standalone"', b'id="open-x"', b'id="x-file"', b'id="run-x"'):
            self.assertIn(marker, body)

    def test_catalog_supplies_handwritten_x_not_a_nod_translation_request(self):
        status, body = self.request("GET", "/api/x/catalog")
        self.assertEqual(status, 200)
        example = json.loads(body)["standaloneExample"]
        self.assertEqual(example, EXAMPLE.read_text())
        self.assertTrue(execute(example)["accepted"])

    def test_primary_http_runner_accepts_x_without_nod_source(self):
        status, body = self.request("POST", "/api/x/check",
                                    {"text": EXAMPLE.read_text(), "check_only": False})
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertEqual(result["summary"]["output"], ["15"])

    def test_http_draft_rejection_has_the_same_actionable_error(self):
        status, body = self.request("POST", "/api/x/check", {"text": "package main {}"})
        self.assertEqual(status, 400)
        self.assertIn("Nod-like source, not Language X", json.loads(body)["error"])


if __name__ == "__main__":
    unittest.main()
