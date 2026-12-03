from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread
import unittest

from .server import Handler, describe, demonstrate


class DemonstrationTests(unittest.TestCase):
    def test_graph_reports_actual_shared_links_and_logical_arguments(self):
        result = describe("let x=10\nprint x+x")
        self.assertEqual(result["output"], (20,))
        operation = next(node for node in result["nodes"] if node["kind"] == "+")
        self.assertEqual(len(operation["arguments"]), 2)
        self.assertEqual(operation["arguments"][0], operation["arguments"][1])
        self.assertEqual(operation["physicalTargets"], [operation["arguments"][0]])
        known = {0}
        for node in result["nodes"]:
            self.assertTrue(set(node["physicalTargets"]) <= known)
            known.add(node["id"])

    def test_standalone_demonstrations(self):
        self.assertEqual(demonstrate("number")["result"], 42)
        self.assertEqual(demonstrate("type")["result"]["type"], "Token")
        self.assertEqual(demonstrate("function")["result"], "hello")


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

    def test_allowlisted_assets(self):
        for path, mime in (("/", "text/html"), ("/app.js", "text/javascript"),
                           ("/style.css", "text/css")):
            with self.subTest(path=path):
                status, headers, body = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertIn(mime, headers["Content-Type"])
                self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
                self.assertTrue(body)
        for path in ("/../nod/runtime.py", "/bridge.py", "/missing"):
            self.assertEqual(self.request("GET", path)[0], 404)

    def test_actual_component_source_and_example(self):
        status, _, body = self.request("GET", "/api/components")
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertEqual(len(result["components"]), 6)
        for component in result["components"]:
            path = Path(__file__).parent / component["file"]
            self.assertEqual(component["source"], path.read_text())
        self.assertEqual(describe(result["example"])["output"], (26, 20, -3))

    def test_run_returns_graph_and_trace_not_only_output(self):
        status, _, body = self.request("POST", "/api/run", {
            "source": "fn f(x:Int)->Int=x*2\nprint f(3)"})
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertTrue(result["ok"])
        self.assertEqual(result["output"], [6])
        self.assertEqual({node["system"] for node in result["nodes"]},
                         {"number", "type", "function", "bridge"})
        self.assertTrue(any(line.startswith("function/number:") for line in result["trace"]))

    def test_type_rejection_has_no_success_shaped_result(self):
        status, _, body = self.request("POST", "/api/run", {
            "source": "type Token\nfn f(x:Token)->Token=x\nprint f(3)"})
        self.assertEqual(status, 400)
        result = json.loads(body)
        self.assertFalse(result["ok"])
        self.assertIn("expected Token", result["error"])
        self.assertNotIn("output", result)
        self.assertNotIn("nodes", result)

    def test_demo_endpoint_and_unknown_system(self):
        for system in ("number", "type", "function"):
            status, _, body = self.request("POST", "/api/demo", {"system": system})
            self.assertEqual(status, 200)
            self.assertIn("not the composition Bridge", json.loads(body)["boundary"])
        self.assertEqual(self.request("POST", "/api/demo", {"system": "other"})[0], 400)

    def test_input_transport_checks(self):
        for payload in ({}, [], {"source": 3}, {"source": "print 1", "extra": True},
                        {"source": " " * 32001}):
            with self.subTest(payload=type(payload)):
                self.assertEqual(self.request("POST", "/api/run", payload)[0], 400)
        self.assertEqual(self.request("POST", "/api/run", raw=b"{")[0], 400)
        self.assertEqual(self.request("POST", "/api/run", raw=b"\xff")[0], 400)
        self.assertEqual(self.request("POST", "/api/run", raw=b"x",
                                      headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.request("POST", "/api/run", raw=b"x" * 200001)[0], 413)
        self.assertEqual(self.request("POST", "/api/missing", {"source": ""})[0], 404)

    def test_host_and_origin_checks(self):
        self.assertEqual(self.request("GET", "/", headers={"Host": "evil.invalid"})[0], 403)
        self.assertEqual(self.request("POST", "/api/run", {"source": "print 1"},
                                      headers={"Origin": "https://evil.invalid"})[0], 403)


if __name__ == "__main__":
    unittest.main()
