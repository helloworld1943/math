from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread
import unittest

from .composition import COMPOSITION, Composition, PATH
from .executor import execute
from .independent import program_catalog
from .semantic_model import Model, SCHEMAS
from .semantic_x import translate
from .server import Handler
from .x_syntax import XError

EXAMPLE = Path(__file__).with_name("direct_example.x").read_text()


class CompositionTests(unittest.TestCase):
    def test_file_is_the_only_schema_source_and_covers_all_written_rules(self):
        self.assertIs(SCHEMAS, COMPOSITION.schemas)
        self.assertEqual(set(SCHEMAS), set(COMPOSITION.groups) | set(COMPOSITION.templates))
        catalog = program_catalog()
        self.assertEqual({rule["name"] for rule in catalog["rules"] if rule["writtenInX"]}, set(SCHEMAS))
        self.assertEqual(len(COMPOSITION.groups), 7)
        self.assertEqual(len(COMPOSITION.templates), 59)

    def test_explicit_assertion_has_real_earlier_support_on_the_same_entity(self):
        result = execute(EXAMPLE)
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["15"])
        assertion = next(event for event in result["events"] if event["rule"] == "Req_PackageItem"
                         and event["origin"]["symbol"] == "x")
        support = next(result["events"][child] for child in assertion["children"]
                       if result["events"][child]["rule"] == "Req_CompositionSupport")
        self.assertEqual(support["result"]["predicate"], "Req_IsVar")
        self.assertEqual(support["result"]["entity"], "x")
        self.assertLess(support["result"]["line"], assertion["origin"]["line"])

    def test_later_support_is_not_accepted(self):
        lines = EXAMPLE.splitlines()
        lines.remove("Req_IsVar(x);")
        lines.insert(lines.index("Req_PackageItem(x);") + 1, "Req_IsVar(x);")
        result = execute("\n".join(lines))
        self.assertFalse(result["accepted"])
        self.assertIn("earlier supporting fact", result["error"]["message"])
        self.assertEqual(result["error"]["stage"], "composition")
        self.assertEqual(result["runtimeTrace"], [])

    def test_other_entity_and_wrong_kind_cannot_justify_assertion(self):
        text = EXAMPLE.replace("Req_PackageItem(x);", "Req_PackageItem(ten);")
        result = execute(text)
        self.assertFalse(result["accepted"])
        self.assertIn("Req_PackageItem(ten)", result["error"]["message"])
        self.assertEqual(result["execution"]["status"], "not-run")

    def test_assertion_is_not_a_new_entity_definition(self):
        bad = EXAMPLE.replace("Req_IsVar(x);", "")
        with self.assertRaisesRegex(XError, "exactly one semantic classification"):
            execute(bad)

    def test_duplicate_assertions_are_explicit_errors(self):
        with self.assertRaisesRegex(XError, "Repeated Req_PackageItem"):
            execute(EXAMPLE.replace("Req_PackageItem(x);", "Req_PackageItem(x);\nReq_PackageItem(x);"))

    def test_entity_identity_stays_the_target_not_the_internal_fact_node(self):
        model = Model(EXAMPLE)
        is_var = next(row for row in model.records if row.name == "Req_IsVar")
        asserted = next(row for row in model.records if row.name == "Req_PackageItem"
                        and row.arguments[0].name == "x")
        assertion_node = model.fact_nodes[asserted.id]
        self.assertIs(model.snapshot.get_output(assertion_node, 0), model.nodes["x"])
        self.assertIsNot(model.snapshot.get_output(assertion_node, 0), model.fact_nodes[is_var.id])

    def test_alternatives_are_whole_tuples_not_a_cartesian_product(self):
        source = "package main {class Box {Int value;}Box box=Box{value:3};print(box.value);}"
        x = translate(source)["text"]
        # A print statement is a package/block item, not a class member.
        model = Model(x)
        box = next(symbol for symbol, row in model.definitions.items() if row.name == "Req_IsClass")
        output = next(symbol for symbol, row in model.definitions.items() if row.name == "Req_Print")
        extra = f"Req_Item({box}, 1, {output});"
        line = x.splitlines()[model.definitions[output].line - 1]
        result = execute(x.replace(line, line + "\n" + extra))
        self.assertFalse(result["accepted"])
        self.assertIn("Composition mismatch for Req_Item", result["error"]["message"])

    def test_initializer_structure_is_checked_before_type_compatibility(self):
        source = "package main {class Box {}Int x=3;print(x);}"
        x = translate(source)["text"]
        x = x.replace("Req_Initialize(x, integer);", "Req_Initialize(x, Box);")
        result = execute(x)
        self.assertFalse(result["accepted"])
        self.assertIn("Composition mismatch for Req_Initialize", result["error"]["message"])
        self.assertFalse(any(event["rule"] == "Req_TypeCompatible" for event in result["events"]))

    def test_structure_does_not_make_an_initializer_type_correct(self):
        x = translate("package main {Int x=true;}")["text"]
        result = execute(x)
        self.assertFalse(result["accepted"])
        self.assertIn("Type mismatch", result["error"]["message"])
        self.assertTrue(any(event["rule"] == "Req_CompositionTemplate" and event["status"] == "returned"
                            for event in result["events"]))

    def test_translation_emits_explicit_package_block_and_class_assertions(self):
        source = """package main {class Box {Int value;}
class F {}static func F.f(Int n) Int {Int x=n;return x;}
Box b=Box{value:3};print(F.f(b.value));}"""
        x = translate(source)
        self.assertIn("Req_PackageItem(", x["text"])
        self.assertIn("Req_StatementItem(", x["text"])
        self.assertIn("Req_ClassMember(", x["text"])
        result = execute(x["text"])
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["3"])

    def test_backward_compatible_templates_match_concrete_facts_without_assertions(self):
        text = "\n".join(line for line in EXAMPLE.splitlines() if not line.startswith("Req_PackageItem("))
        result = execute(text)
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["15"])

    def test_named_groups_are_explicitly_expandable_and_may_be_asserted(self):
        text = EXAMPLE.replace("Req_IntegerLiteral(ten, 10);",
                               "Req_IntegerLiteral(ten, 10);\nReq_ValueNode(ten);")
        self.assertTrue(execute(text)["accepted"])
        self.assertIn("Req_IntegerLiteral", COMPOSITION.expand("Req_ValueNode"))
        self.assertIn("Req_ValueNode", COMPOSITION.excerpt("Req_Initialize"))

    def test_lark_style_recursion_in_aliases_is_rejected_if_cyclic(self):
        source = "%entity Req_IsVar var n\n%group Req_A\n%group Req_B\n" \
                 "Req_IsVar: (node)\nReq_A: Req_B\nReq_B: Req_A\n"
        with self.assertRaisesRegex(ValueError, "Cyclic composition group"):
            Composition(source)

    def test_bad_schema_definitions_fail_instead_of_silently_disabling_checks(self):
        for source in (
            "%entity Req_IsVar var n\n",  # No template.
            "%entity Req_IsVar var n\nReq_IsVar: (Missing)\n",
            "%entity Req_IsVar var n\nReq_IsVar: (node*, node)\n",
            "%entity Req_IsVar var n\n%entity Req_IsVar var n\nReq_IsVar: (node)\n",
        ):
            with self.subTest(source=source), self.assertRaises(ValueError):
                Composition(source)

    def test_argument_markers_are_space_separated_without_changing_their_meaning(self):
        source = """%entity Req_IntegerLiteral integer n i
%relation Req_Test n i s n* repeat
Req_IntegerLiteral: (node, integer)
Req_Test: (node, integer, text, node*)
"""
        schema = Composition(source).schemas
        self.assertEqual(schema["Req_IntegerLiteral"].arguments, "ni")
        self.assertEqual(schema["Req_Test"].arguments, "nis")
        self.assertEqual(schema["Req_Test"].rest, "n")
        self.assertTrue(schema["Req_Test"].repeat)
        self.assertIn("%entity Req_IntegerLiteral integer n i", PATH.read_text())

    def test_joined_markers_and_misplaced_variadic_flags_reject(self):
        for shape in ("ni", "n ii", "n* i", "n n* i", "n repeat i", "n repeat repeat"):
            source = f"%entity Req_Test test {shape}\nReq_Test: (node)\n"
            with self.subTest(shape=shape), self.assertRaisesRegex(ValueError, "Invalid argument shape"):
                Composition(source)

    def test_schema_source_and_runtime_no_action_policy_are_inspectable(self):
        entry = next(rule for rule in program_catalog()["rules"] if rule["name"] == "Req_PackageItem")
        self.assertIn("Req_IsVar", entry["composition"])
        self.assertIn("def composition_assertion", entry["source"])
        self.assertEqual(entry["runtime"]["handlers"], [])


class QuietHandler(Handler):
    def log_message(self, format, *args):
        pass


class CompositionTransportTests(unittest.TestCase):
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

    def get(self, path):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=20)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_page_and_download_show_the_actual_validation_schema(self):
        status, body = self.get("/composition.lark")
        self.assertEqual(status, 200)
        self.assertEqual(body.decode(), PATH.read_text())
        status, body = self.get("/api/x/catalog")
        self.assertEqual(status, 200)
        composition = json.loads(body)["composition"]
        self.assertEqual(composition["source"], PATH.read_text())
        self.assertEqual(len(composition["groups"]), 7)
        self.assertEqual(len(composition["templates"]), 59)
        status, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn(b'id="composition-source"', body)
        self.assertIn(b'/composition.lark', body)


if __name__ == "__main__":
    unittest.main()
