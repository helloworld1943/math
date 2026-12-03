import json
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

from nod.language import LanguageError

from .language import BridgesError
from .nod_adapter import translate
from .relations import RelationGraph, SCHEMAS, parse_relations
from .server import Handler


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "bridges" / "translation_example.nod"


class RelationTests(unittest.TestCase):
    def test_exact_anybuilder_relationships_and_no_redundant_classifications(self):
        result = translate(SAMPLE.read_text())
        text = result["text"]
        self.assertIn("Req_ClassField(main.AnyBuilder, main.AnyBuilder.a, 0);", text)
        self.assertIn("Req_HasType(main.AnyBuilder.a, builtin.Sort_1);", text)
        self.assertIn("Req_Const(main.AnyBuilder.a);", text)
        self.assertIn("Req_HasType(main.AnyBuilder.b, main.AnyBuilder.B);", text)
        self.assertIn("Req_FunctionType(", text)
        self.assertIn(", main.AnyBuilder.a, builtin.Sort_0);", text)
        self.assertIn("Req_TypeAlias(main.AnyBuilder.B,", text)
        self.assertNotIn("Req_IsTypeAlias", text)
        self.assertNotIn("Req_IsType(", text)
        self.assertNotIn("Req_ClassField(main.AnyBuilder, main.AnyBuilder.B", text)
        self.assertEqual(text.count("Req_TypeAlias(main.AnyBuilder.B,"), 1)
        self.assertEqual(text.count('Req_Builtin(builtin.Sort_1, "Sort", "1");'), 1)
        self.assertTrue(result["checked"])
        self.assertEqual(result["externalSymbols"], [])

    def test_constructor_context_inputs_body_and_result_are_explicit(self):
        result = translate(SAMPLE.read_text())
        self.assertIn("Req_Constructor(main.AnyBuilder.constructor, main.AnyBuilder);", result["text"])
        self.assertIn("Req_SchemaParameter(main.AnyBuilder.constructor, main.AnyBuilder.constructor.a, 0, main.AnyBuilder.a);", result["text"])
        self.assertIn("Req_SchemaParameter(main.AnyBuilder.constructor, main.AnyBuilder.constructor.b, 1, main.AnyBuilder.b);", result["text"])
        self.assertIn("Req_Result(main.AnyBuilder.constructor,", result["text"])
        self.assertEqual(result["text"].count("Req_Assign("), 2)
        self.assertEqual(result["text"].count("Req_Statement("), 2)
        self.assertIn("Req_Receiver(", result["text"])
        self.assertNotIn("external.this", result["text"])

    def test_generated_source_is_reparsed_not_a_handwritten_view(self):
        result = translate(SAMPLE.read_text())
        reparsed = parse_relations(result["text"])
        self.assertEqual(reparsed["text"], result["text"])
        self.assertEqual(len(reparsed["graph"]["nodes"]), len(result["graph"]["nodes"]))
        for left, right in zip(reparsed["graph"]["nodes"], result["graph"]["nodes"]):
            self.assertEqual(left["outputs"], right["outputs"])
            self.assertEqual(left["argumentSlots"], right["argumentSlots"])
            self.assertEqual(left["value"], right["value"])

    def test_requirement_graph_is_bound_acyclic_and_reachable(self):
        result = translate(SAMPLE.read_text())
        graph = result["graph"]
        nodes = {node["id"]: node for node in graph["nodes"]}
        pending, reached = [graph["final"]], set()
        while pending:
            number = pending.pop()
            if number in reached:
                continue
            reached.add(number)
            pending.extend(nodes[number]["outputs"])
        self.assertEqual(reached, set(nodes))
        for node in nodes.values():
            self.assertEqual(len(node["outputs"]), len(set(node["outputs"])))
            for target in node["outputs"]:
                self.assertIsNotNone(target)
                self.assertLess(nodes[target]["position"], node["position"])
            if node["kind"] == "Requirement":
                for target, slot in zip(node["argumentNodes"], node["argumentSlots"]):
                    self.assertEqual(node["outputs"][slot], target)

    def test_source_rows_reference_actual_nod_locations(self):
        source = SAMPLE.read_text()
        result = translate(source)
        field_row = next(row for row in result["rows"] if row["text"] == "Req_Const(main.AnyBuilder.a);")
        origin = field_row["source"]
        self.assertEqual(origin["kind"], "public_const_field")
        self.assertIn("Type a", source[origin["start"]:origin["end"]])
        self.assertEqual(result["text"].splitlines()[field_row["line"] - 1], field_row["text"])
        graph_node = next(node for node in result["graph"]["nodes"] if node["id"] == field_row["node"])
        self.assertEqual(graph_node["source"], origin)

    def test_dependent_arrow_has_scoped_binder_without_duplicate_typing(self):
        result = translate("""package main {
            class Contracts:Sort(2){TypeAlias H=((T:Type)->(x:T)->T);}
            static func H Contracts.identity{return x;}
        }""")
        self.assertEqual(result["text"].count("Req_DependentFunctionType("), 2)
        self.assertEqual(result["text"].count("Req_ContractParameter("), 2)
        self.assertEqual(result["externalSymbols"], [])
        self.assertNotIn("Req_IsContext(", result["text"])
        schema = result["schemas"]["Req_DependentFunctionType"]
        self.assertIn("HasType(binder,domain)", schema["implies"])
        for node in result["graph"]["nodes"]:
            if node.get("predicate") == "Req_DependentFunctionType":
                binder = node["arguments"][1]
                self.assertNotIn(f"Req_HasType({binder},", result["text"])

    def test_abstract_requirements_are_not_mistaken_for_fields(self):
        result = translate((ROOT / "nod" / "abstract_example.nod").read_text())
        self.assertIn("Req_Abstract(main.Display);", result["text"])
        self.assertEqual(result["text"].count("Req_RequiredMethod("), 2)
        self.assertNotIn("Req_ClassField(main.Display", result["text"])
        self.assertIn("Req_NoResult(main.Display.set);", result["text"])

    def test_repeated_logical_arguments_share_physical_slots(self):
        result = translate("package main{Int x=1;Int z=x+x;}")
        operation = next(node for node in result["graph"]["nodes"] if node.get("predicate") == "Req_Operation")
        self.assertEqual(operation["argumentNodes"][1], operation["argumentNodes"][2])
        self.assertEqual(operation["argumentSlots"][1], operation["argumentSlots"][2])
        self.assertEqual(len(operation["outputs"]), len(set(operation["outputs"])))

    def test_output_is_deterministic(self):
        source = SAMPLE.read_text()
        self.assertEqual(translate(source), translate(source))

    def test_checked_translation_does_not_execute_prints_or_requirements(self):
        result = translate("package main{Int n=1;print(1/0);require(false);}")
        self.assertTrue(result["checked"])
        self.assertIn("Req_Print(", result["text"])
        self.assertIn("Req_Require(", result["text"])
        self.assertNotIn("output", result)

    def test_description_only_mode_is_explicit_and_never_looks_semantically_checked(self):
        source = "package main{Int n=true;print(unknown);}"
        with self.assertRaises(LanguageError):
            translate(source)
        result = translate(source, check=False)
        self.assertFalse(result["checked"])
        self.assertIn("not validated", result["validation"])
        self.assertIn("external.unknown", result["text"])
        self.assertIn("Req_ExternalReference(", result["text"])

    def test_all_current_nod_examples_have_explicit_lowering_coverage(self):
        for path in (ROOT / "nod").glob("*.nod"):
            with self.subTest(path=path.name):
                result = translate(path.read_text(), check=False)
                self.assertEqual(parse_relations(result["text"])["text"], result["text"])

    def test_blocks_and_ordered_control_flow_are_described(self):
        source = """package main{
            Int n=0;
            while(n<2){if(n==0){print(n);}else{print(1);}n=n+1;}
        }"""
        result = translate(source)
        for relation in ("Req_While", "Req_If", "Req_Operation", "Req_Print", "Req_Assign", "Req_Statement"):
            self.assertIn(relation, result["text"])

    def test_invalid_or_empty_input_is_not_silently_translated(self):
        for source in ("", "class X{}", "package main{Int x=;}", "package main{Int x=true;}"):
            with self.subTest(source=source):
                with self.assertRaises(LanguageError):
                    translate(source)
        with self.assertRaises(BridgesError):
            translate("package main{}", check="yes")

    def test_relation_schemas_validate_arity_declarations_and_arguments(self):
        for text in (
            "Req_Const(x);", "node x;\nnode x;", "node x;\nReq_Unknown(x);",
            "node x;\nReq_HasType(x);", 'node x;\nReq_Const("x");',
            "node x;\nReq_ClassField(x,x,-1);",
            'node x;\nReq_Literal(x,"Int" "1");',
            'node x;\nReq_Literal(x,"Int","1",);',
        ):
            with self.subTest(text=text):
                with self.assertRaises(BridgesError):
                    parse_relations(text)

    def test_duplicate_facts_are_not_emitted_twice(self):
        graph = RelationGraph()
        graph.symbol("x")
        graph.require("Req_Const", "x")
        graph.require("Req_Const", "x")
        result = graph.export()
        self.assertEqual(result["text"].count("Req_Const(x);"), 1)

    def test_public_const_global_retains_both_independent_requirements(self):
        result = translate("package main{public const Int x=1;}")
        self.assertIn("Req_Const(main.x);", result["text"])
        self.assertIn("Req_Public(main.x);", result["text"])
        self.assertEqual(result["text"].count("Req_Public(main.x);"), 1)

    def test_parameter_type_is_resolved_before_parameter_shadows_it(self):
        result = translate("package main{class Value{}class F{}static func F.use(Value Value){print(Value);}}")
        self.assertIn("Req_Parameter(main.F.use, main.F.use.Value, 0, main.Value);", result["text"])
        self.assertNotIn("Req_Parameter(main.F.use, main.F.use.Value, 0, main.F.use.Value);", result["text"])

    def test_field_and_constructor_sources_are_not_replaced_by_synthetic_context_claims(self):
        result = translate("package main{class C{const Int n;}constructor func C(Int n) C{this.n=n;}}")
        self.assertIn("Req_Parameter(", result["text"])
        self.assertNotIn("Req_IsParam", result["text"])
        self.assertIn("Req_Constructor", SCHEMAS)


class QuietHandler(Handler):
    def log_message(self, format, *args):
        pass


class TranslatorServerTests(unittest.TestCase):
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

    def request(self, method, path, body=None, headers=None):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            connection.request(method, path, body, headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_assets_and_two_column_editor_controls(self):
        for path in ("/", "/translator.css", "/translator.js", "/graph.js", "/example.nod", "/dependent.nod", "/abstract.nod"):
            with self.subTest(path=path):
                status, headers, body = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertTrue(body)
                self.assertEqual(headers["Cache-Control"], "no-store")
        _, _, html = self.request("GET", "/")
        for text in (b'id="source"', b'id="output"', b'id="schemas"', b'id="graph"', b'id="check"'):
            self.assertIn(text, html)

    def test_exact_source_translates_via_api(self):
        status, _, body = self.request("POST", "/api/translate", json.dumps({"source": SAMPLE.read_text()}),
                                       {"Content-Type": "application/json"})
        result = json.loads(body)
        self.assertEqual(status, 200, result)
        self.assertTrue(result["ok"])
        self.assertTrue(result["checked"])
        self.assertIn("Req_TypeAlias", result["text"])
        self.assertIn("graph", result)

    def test_rejections_return_neither_partial_relations_nor_graph(self):
        for payload in ({"source": "package main{Int n=true;}"}, {"source": "package main{"},
                        {"source": "package main{}", "check": "yes"},
                        {"source": "package main{}", "extra": 1}):
            status, _, body = self.request("POST", "/api/translate", json.dumps(payload),
                                           {"Content-Type": "application/json"})
            result = json.loads(body)
            self.assertEqual(status, 400, result)
            self.assertFalse(result["ok"])
            self.assertTrue({"text", "rows", "graph"}.isdisjoint(result))

    def test_description_only_api_option_stays_explicit(self):
        status, _, body = self.request("POST", "/api/translate", json.dumps({
            "source": "package main{Int n=true;}", "check": False,
        }), {"Content-Type": "application/json"})
        result = json.loads(body)
        self.assertEqual(status, 200, result)
        self.assertFalse(result["checked"])

    def test_unknown_paths_origins_and_content_types_are_rejected(self):
        self.assertEqual(self.request("GET", "/../nod/runtime.py")[0], 404)
        self.assertEqual(self.request("GET", "/", headers={"Host": "example.com"})[0], 403)
        self.assertEqual(self.request("POST", "/api/translate", "{}", {
            "Content-Type": "application/json", "Origin": "https://example.com",
        })[0], 403)
        self.assertEqual(self.request("POST", "/api/translate", "{}")[0], 415)
        self.assertEqual(self.request("POST", "/api/run", "{}", {"Content-Type": "application/json"})[0], 404)
        status, _, body = self.request("POST", "/api/translate", b"\xff", {"Content-Type": "application/json"})
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["stage"], "input")
