"""HTTP and UI contracts; semantic equivalence is tested by the engine's tests."""

import json
import sys
import threading
import types
import unittest
import subprocess
import tempfile
from pathlib import Path
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from . import server
from .language import BridgesError


class QuietHandler(server.Handler):
    def log_message(self, format, *args):
        pass


class ExecutionTransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def request(self, method, path, payload=None):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            connection.request(method, path, json.dumps(payload) if payload is not None else None,
                               {"Content-Type": "application/json"} if payload is not None else {})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_requirements_endpoint_passes_only_ir_and_check_flag(self):
        calls = []

        def run(text, *, check_only=False):
            calls.append((text, check_only))
            return {"output": ["3"], "variables": {}, "objects": [], "steps": 2}

        fake = types.ModuleType("bridges.execution")
        fake.run_relations = run
        with patch.dict(sys.modules, {"bridges.execution": fake}):
            status, body = self.request("POST", "/api/run-requirements", {
                "text": "node example;", "check_only": True,
            })
        self.assertEqual(status, 200, body)
        self.assertEqual(calls, [("node example;", True)])
        self.assertEqual(json.loads(body)["output"], ["3"])

    def test_comparison_is_explicitly_a_separate_endpoint(self):
        calls = []

        def compare(source, sources):
            calls.append((source, sources))
            return {"equivalent": True, "differences": [],
                    "requirementRun": {"output": ["3"]}, "originalRun": {"output": ["3"]}}

        fake = types.ModuleType("bridges.execution")
        fake.compare_nod = compare
        with patch.dict(sys.modules, {"bridges.execution": fake}):
            status, body = self.request("POST", "/api/compare", {
                "source": "package main{}", "sources": {"extra.nod": "package extra{}"},
            })
        self.assertEqual(status, 200, body)
        self.assertEqual(calls, [("package main{}", {"extra.nod": "package extra{}"})])
        self.assertTrue(json.loads(body)["equivalent"])

    def test_catalog_comes_from_registered_implementations(self):
        fake = types.ModuleType("bridges.execution")
        fake.program_catalog = lambda: {"programs": [{"name": "Req_Example"}], "sharedServices": []}
        with patch.dict(sys.modules, {"bridges.execution": fake}):
            status, body = self.request("GET", "/api/programs")
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["programs"], [{"name": "Req_Example"}])

    def test_run_rejects_source_or_truthy_non_boolean_options(self):
        for endpoint, payload in (
            ("/api/run-requirements", {"source": "package main{}"}),
            ("/api/run-requirements", {"text": "node n;", "source": "hidden source"}),
            ("/api/run-requirements", {"text": "node n;", "check_only": "yes"}),
            ("/api/run-requirements", {"text": 4}),
            ("/api/compare", {"source": "package main{}", "sources": []}),
            ("/api/compare", {"source": "package main{}", "check": False}),
        ):
            with self.subTest(endpoint=endpoint, payload=payload):
                status, body = self.request("POST", endpoint, payload)
                self.assertEqual(status, 400, body)
                data = json.loads(body)
                self.assertFalse(data["ok"])
                self.assertEqual(data["error"]["stage"], "input")
                self.assertTrue({"output", "variables", "objects", "text", "graph"}.isdisjoint(data))

    def test_requirement_rejection_does_not_return_partial_output(self):
        fake = types.ModuleType("bridges.execution")

        def reject(*args, **kwargs):
            raise BridgesError("type", "An invalid input view was supplied", 2, 4)

        fake.run_relations = reject
        with patch.dict(sys.modules, {"bridges.execution": fake}):
            status, body = self.request("POST", "/api/run-requirements", {"text": "node n;"})
        self.assertEqual(status, 400)
        data = json.loads(body)
        self.assertEqual(data["error"]["stage"], "type")
        self.assertEqual((data["error"]["line"], data["error"]["column"]), (2, 4))
        self.assertNotIn("output", data)

    def test_web_page_exposes_execution_and_actual_implementation_views(self):
        status, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        for element in (
            "run-requirements", "validate-requirements", "compare", "requirement-source",
            "edit-requirements", "req-result", "nod-result", "equivalence", "program-picker",
            "program-source", "program-dependencies", "rule-trace",
        ):
            self.assertEqual(body.count(f'id="{element}"'.encode()), 1)
        self.assertIn(b"comparison only", body)
        self.assertIn(b"shared semantic services", body)

    def test_execution_example_is_a_real_allowlisted_source(self):
        status, body = self.request("GET", "/execution.nod")
        self.assertEqual(status, 200)
        self.assertIn(b"package main", body)
        self.assertIn(b"counter.value", body)
        self.assertEqual(self.request("GET", "/../nod/runtime.py")[0], 404)

    def test_saved_requirement_program_runs_from_cli_without_source_text(self):
        from .nod_adapter import translate

        text = translate("package main{Int x=5;print(x*2);}", check=False)["text"]
        with tempfile.TemporaryDirectory(prefix="bridges-req-cli-") as directory:
            path = Path(directory) / "program.bridge"
            path.write_text(text)
            run = subprocess.run([sys.executable, "-m", "bridges.execution", str(path)],
                                 capture_output=True, text=True, timeout=20)
            self.assertEqual(run.returncode, 0, run.stderr)
            result = json.loads(run.stdout)
            self.assertEqual(result["output"], ["10"])
            self.assertNotIn("ruleTrace", result)
            checked = subprocess.run([sys.executable, "-m", "bridges.execution", str(path), "--check-only"],
                                     capture_output=True, text=True, timeout=20)
            self.assertEqual(checked.returncode, 0, checked.stderr)
            self.assertEqual(json.loads(checked.stdout)["output"], [])
            path.write_text("node x;\nReq_Unknown(x);\n")
            invalid = subprocess.run([sys.executable, "-m", "bridges.execution", str(path)],
                                     capture_output=True, text=True, timeout=20)
            self.assertEqual(invalid.returncode, 1)
            self.assertNotIn("Traceback", invalid.stderr)


if __name__ == "__main__":
    unittest.main()
