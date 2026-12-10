import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer

from .server import Handler
from .test_converter import MINIMAL


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join()

    def request(self, path, payload=None, headers=None, raw=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        body = json.dumps(payload).encode() if payload is not None else raw
        method = "POST" if body is not None else "GET"
        request_headers = {"Content-Type": "application/json", **(headers or {})}
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        status, response_headers, data = response.status, dict(response.getheaders()), response.read()
        connection.close()
        return status, response_headers, data

    def test_assets_and_no_path_traversal(self):
        for path in ("/", "/app.js", "/graph-viewer.js", "/style.css", "/grammar-rules-nod.text", "/grammar-meta.txt", "/grammar-meta.md", "/grammar-computation.txt"):
            with self.subTest(path=path):
                status, headers, body = self.request(path)
                self.assertEqual(status, 200)
                self.assertTrue(body)
                self.assertIn("Content-Security-Policy", headers)
        self.assertEqual(self.request("/../../nod/runtime.py")[0], 404)

    def test_page_explains_compact_returns_and_current_world_syntax(self):
        status, _, body = self.request("/")
        self.assertEqual(status, 200)
        html = body.decode()
        self.assertIn('value="returns"', html)
        self.assertIn('@Core_ReturnType("Int")', html)
        self.assertIn("import Core;", html)
        self.assertIn('href="/grammar-meta.md"', html)
        self.assertNotIn("(Rel_Class)", html)
        self.assertNotIn("(Rel_Int)", html)
        source = "package main{class Functions{}static func Functions.identity(Int value) Int{return value;}print(Functions.identity(7));}"
        status, _, body = self.request("/api/compile", {"source": source})
        self.assertEqual(status, 200)
        text = json.loads(body)["rel"]
        self.assertIn('@Core_ReturnType("Int")', text)
        self.assertNotIn("node result", text)
        status, _, body = self.request("/api/execute", {"rel": text})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["output"], ["7"])

    def test_conversion_and_reference_routes(self):
        source = "package main {print(7);}"
        status, _, body = self.request("/api/compile", {"source": source})
        self.assertEqual(status, 200)
        rel = json.loads(body)["rel"]
        status, _, body = self.request("/api/check", {"rel": rel})
        self.assertEqual(status, 200)
        self.assertNotIn("source", json.loads(body))
        status, _, body = self.request("/api/execute", {"rel": rel})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["output"], ["7"])
        status, _, body = self.request("/api/compare", {"source": source, "rel": rel})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["matches"])

    def test_api_exposes_semantic_graph_and_real_inference_results(self):
        status, _, body = self.request("/api/compile", {"source": "class Counter {Int value;}"})
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertEqual(result["rel"], MINIMAL)
        self.assertNotIn("source", result)
        self.assertTrue(any(row["production"] == "class_decl" and row["meaning"] == "class"
                            for row in result["reductions"]))
        self.assertTrue(any(row["relation"] == "Core_ViewDescription" for row in result["inferences"]))
        self.assertIn("Core_Class(Counter)", result["expanded"])
        self.assertIn("Core_Class(global|global.Counter)", result["explicitU"])
        status, _, body = self.request("/api/check", {"rel": MINIMAL})
        self.assertEqual(status, 200)
        inverse = json.loads(body)
        self.assertNotIn("source", inverse)
        self.assertIn("Core_ViewDescription", inverse["decorated"])
        self.assertGreater(inverse["stats"]["physicalNodes"], 0)
        self.assertEqual(len(result["diagram"]["nodes"]), result["baseStats"]["physicalNodes"])

    def test_graph_route_is_composition_only_and_requires_no_kernel_execution(self):
        from unittest.mock import patch
        # Structurally valid but not a type-correct Nod program.
        text = "import Core; global{node x@Core_Int@Core_Bool;}"
        with patch("AI.nod_lan.server.execute_rel", side_effect=AssertionError("kernel called")):
            status, _, body = self.request("/api/graph", {"rel": text})
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertIn("composition only", result["validation"])
        self.assertEqual(len(result["diagram"]["nodes"]), 4)
        self.assertNotIn("output", result)
        status, _, body = self.request("/api/graph", {"rel": "import Core; global{node x@Core_Missing;}"})
        self.assertEqual(status, 400)
        self.assertNotIn("diagram", json.loads(body))

    def test_execution_endpoint_does_not_accept_original_source_or_reverse_it(self):
        status, _, body = self.request("/api/compile", {"source": "package main{print(7);}"})
        self.assertEqual(status, 200)
        rel = json.loads(body)["rel"].replace('@Core_Integer("7")', '@Core_Integer("8")')
        status, _, body = self.request("/api/execute", {"rel": rel})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["output"], ["8"])
        self.assertEqual(self.request("/api/execute", {"rel": rel, "source": "anything"})[0], 400)
        self.assertEqual(self.request("/api/from-req", {"rel": rel})[0], 404)
        self.assertEqual(self.request("/api/execute", {"req": rel})[0], 400)
        status, _, body = self.request("/api/compare", {"source": "package main{print(7);}", "rel": rel})
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(body)["matches"])

    def test_failed_runtime_does_not_publish_buffered_output_or_objects(self):
        status, _, body = self.request("/api/compile", {"source": "package main{print(1);require(false);}"})
        self.assertEqual(status, 200)
        rel = json.loads(body)["rel"]
        status, _, body = self.request("/api/execute", {"rel": rel})
        self.assertEqual(status, 400)
        result = json.loads(body)
        self.assertFalse(result["ok"])
        self.assertNotIn("output", result)
        self.assertNotIn("objects", result)

    def test_explicit_error_responses(self):
        for path, payload in (
            ("/api/compile", {"source": "not Nod"}),
            ("/api/compile", {"source": 3}),
            ("/api/compile", {"source": "", "sources": []}),
            ("/api/compile", {"source": "", "packages": {}}),
            ("/api/check", {"rel": "bad graph"}),
            ("/api/check", {"rel": None}),
            ("/api/execute", {"rel": ""}),
            ("/api/check", {"rel": "import Core; global{node x;Req_IsClass(x);}"}),
            ("/api/compile", []),
        ):
            with self.subTest(payload=payload):
                status, _, body = self.request(path, payload)
                self.assertEqual(status, 400)
                result = json.loads(body)
                self.assertFalse(result["ok"])
                self.assertIn("message", result["error"])
                self.assertNotIn("source", result)

    def test_local_origin_and_content_type(self):
        self.assertEqual(self.request("/", headers={"Host": "foreign.example"})[0], 403)
        self.assertEqual(self.request("/api/compile", {"source": ""},
                                      {"Origin": "https://foreign.example"})[0], 403)
        self.assertEqual(self.request("/api/compile", raw=b"{}", headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.request("/api/compile", raw=b"{")[0], 400)
        self.assertEqual(self.request("/api/missing", {"source": ""})[0], 404)


if __name__ == "__main__":
    unittest.main()
