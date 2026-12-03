from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread
import unittest

from .executor import execute
from .frozen_graph import build_graph
from .semantic_x import translate
from .server import Handler

EXAMPLE = Path(__file__).with_name("direct_example.x").read_text()


class GrammarGraphTests(unittest.TestCase):
    def test_export_contains_every_actual_frozen_node_and_output_slot(self):
        graph = build_graph(EXAMPLE)
        exported = graph.export()
        self.assertEqual(exported["fingerprint"], graph.fingerprint)
        self.assertEqual(len(exported["nodes"]), len(graph.snapshot.node_order))
        for item, actual in zip(exported["nodes"], graph.snapshot.node_order):
            self.assertEqual(item["id"], actual.number)
            self.assertEqual(item["outputs"], [
                graph.snapshot.get_output(actual, slot).number
                for slot in range(graph.snapshot.get_output_count(actual))])
        self.assertEqual(exported["edges"], sum(len(item["outputs"]) for item in exported["nodes"]))
        self.assertEqual({item["kind"] for item in exported["nodes"]}, {"root", "entity", "requirement"})

    def test_repeated_logical_arguments_share_one_physical_slot(self):
        text = EXAMPLE.replace('Req_Operation(sum, "+", x, five);', 'Req_Operation(sum, "+", x, x);')
        text = text.replace("node five;\n", "").replace("Req_IntegerLiteral(five, 5);\n", "")
        graph = build_graph(text)
        item = next(item for item in graph.export()["nodes"] if item.get("predicate") == "Req_Operation")
        self.assertEqual(item["argumentSlots"][-1], item["argumentSlots"][-2])
        self.assertEqual(len(item["outputs"]), 2)  # Subject sum and shared x.
        self.assertEqual(item["arguments"][1], {"value": "+"})

    def test_export_is_detached_and_cannot_mutate_the_graph(self):
        graph = build_graph(EXAMPLE)
        exported = graph.export()
        exported["nodes"][1]["outputs"].clear()
        exported["nodes"].clear()
        self.assertEqual(len(graph.export()["nodes"]), graph.describe()["graphNodes"])
        self.assertTrue(graph.export()["nodes"][1]["outputs"])

    def test_graph_is_available_after_grammar_only_and_semantic_rejection(self):
        text = translate("package main {Int x=true;}")["text"]
        structure = execute(text, composition_only=True)
        semantics = execute(text)
        self.assertTrue(structure["accepted"])
        self.assertFalse(semantics["accepted"])
        self.assertEqual(structure["grammarGraph"], semantics["grammarGraph"])
        self.assertIsNotNone(semantics["grammarGraph"])

    def test_grammar_failure_does_not_export_an_invalid_or_old_graph(self):
        result = execute(EXAMPLE.replace("Req_DeclaredType(x, Int);", ""))
        self.assertFalse(result["compositionAccepted"])
        self.assertIsNone(result["grammarGraph"])

    def test_execution_does_not_add_trace_nodes_to_exported_graph(self):
        checked = execute(EXAMPLE, composition_only=True)
        executed = execute(EXAMPLE)
        self.assertTrue(executed["runtimeTrace"])
        self.assertEqual(checked["grammarGraph"], executed["grammarGraph"])
        self.assertFalse(any(node.get("predicate", "").endswith("_RT")
                             for node in executed["grammarGraph"]["nodes"]))


class QuietHandler(Handler):
    def log_message(self, format, *args):
        pass


class GraphTransportTests(unittest.TestCase):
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

    def test_zoomable_viewer_is_an_allowlisted_local_asset(self):
        status, body = self.request("GET", "/grammar_graph.js")
        self.assertEqual(status, 200)
        self.assertIn(b"class FrozenGraphViewer", body)
        status, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        for marker in (b'id="grammar-graph"', b'id="graph-zoom-in"', b'id="graph-fit"', b'id="graph-search"'):
            self.assertIn(marker, body)

    def test_grammar_only_http_response_contains_the_actual_frozen_graph(self):
        status, body = self.request("POST", "/api/x/check",
                                    {"text": EXAMPLE, "composition_only": True})
        self.assertEqual(status, 200)
        result = json.loads(body)
        graph = result["grammarGraph"]
        self.assertEqual(len(graph["nodes"]), result["programGraph"]["graphNodes"])
        self.assertEqual(graph["fingerprint"], result["programGraph"]["fingerprint"])
        self.assertIsNone(result["staticAccepted"])
        self.assertEqual(result["runtimeTrace"], [])


if __name__ == "__main__":
    unittest.main()
