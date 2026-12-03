import ast
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import inspect
import json
from pathlib import Path
import subprocess
import sys
from threading import Thread
import unittest
from unittest.mock import patch

from .composition import COMPOSITION, Composition
from .executor import execute
from .semantic_x import translate
from .server import Handler
from . import x_rules, x_object_rules, x_type_rules

SOURCE = """package main {class F {}
static func F.first(Int n) Int {return n+1;}
static func F.second(Int n) Int {return n+2;}
print(F.first(3));}"""


class GrammarPhaseTests(unittest.TestCase):
    def grammar_rejects(self, text):
        result = execute(text)
        self.assertFalse(result["accepted"])
        self.assertFalse(result["compositionAccepted"])
        self.assertEqual(result["error"]["stage"], "composition")
        self.assertEqual(result["runtimeTrace"], [])
        self.assertFalse(any(event["rule"] in ("Req_TypeFormed", "Req_FunctionSignature", "Req_BlockValid")
                             for event in result["events"]))
        return result

    def test_composition_only_does_not_claim_semantic_validity(self):
        text = translate("package main {Int value=true;}")["text"]
        structure = execute(text, composition_only=True)
        self.assertTrue(structure["accepted"])
        self.assertTrue(structure["compositionAccepted"])
        self.assertIsNone(structure["staticAccepted"])
        self.assertEqual(structure["execution"]["status"], "not-run")
        self.assertEqual(structure["summary"], {})
        self.assertFalse(any(event["rule"] == "Req_TypeCompatible" for event in structure["events"]))
        full = execute(text)
        self.assertTrue(full["compositionAccepted"])
        self.assertFalse(full["staticAccepted"])
        self.assertIn("Type mismatch", full["error"]["message"])

    def test_missing_body_is_a_grammar_error_before_semantic_checking(self):
        text = translate(SOURCE)["text"]
        text = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("Req_Body("))
        self.grammar_rejects(text)

    def test_missing_declared_type_is_a_grammar_error(self):
        text = translate("package main {Int x=3;}")["text"].replace("Req_DeclaredType(x, Int);", "")
        self.grammar_rejects(text)

    def test_wrong_body_kind_and_wrong_body_owner_are_grammar_errors(self):
        text = translate(SOURCE)["text"]
        from .semantic_model import Model
        model = Model(text)
        bodies = [row for row in model.records if row.name == "Req_Body"]
        first, second = bodies
        wrong_kind = text.replace(
            f"Req_Body({first.arguments[0].name}, {first.arguments[1].name});",
            f"Req_Body({first.arguments[0].name}, Int);")
        self.grammar_rejects(wrong_kind)
        wrong_owner = text.replace(
            f"Req_InContext({second.arguments[0].name}, {second.arguments[1].name});",
            f"Req_InContext({first.arguments[0].name}, {second.arguments[1].name});")
        self.grammar_rejects(wrong_owner)

    def test_result_contract_choice_is_grammar_not_a_type_rule(self):
        text = translate(SOURCE)["text"]
        function = next(line.split("(")[1].split(",")[0] for line in text.splitlines() if line.lstrip().startswith("Req_Result("))
        self.grammar_rejects(text.replace(f"Req_Result({function},", f"Req_NoResult({function});\nReq_Result({function},"))
        missing = "\n".join(line for line in text.splitlines()
                            if not line.lstrip().startswith(f"Req_Result({function},"))
        self.grammar_rejects(missing)

    def test_order_gaps_and_multiple_placements_reject_generically(self):
        text = translate("package main {Int x=3;print(x);}")["text"]
        self.grammar_rejects(text.replace("Req_Item(package_main, 1, print);", "Req_Item(package_main, 2, print);"))
        self.grammar_rejects(text.replace("Req_Item(package_main, 1, print);",
                                         "Req_Item(package_main, 1, print);\nReq_Item(package_main, 2, x);"))

    def test_parameter_ownership_is_grammar(self):
        text = translate(SOURCE)["text"]
        text = text.replace("Req_InContext(function, n);", "Req_InContext(package_main, n);")
        self.grammar_rejects(text)

    def test_field_initializer_property_is_forbidden_by_the_schema(self):
        text = translate("package main {class Box {Int n;}Box b=Box{n:3};}")["text"]
        self.grammar_rejects(text.replace("Req_IsVar(n);", """Req_IsVar(n);
node field_initializer;
Req_IntegerLiteral(field_initializer, 3);
Req_Initialize(n, field_initializer);"""))

    def test_const_storage_requires_an_initializer_but_parameter_assumptions_do_not(self):
        text = translate("package main {const Int x;}")["text"]
        rejected = self.grammar_rejects(text)
        self.assertIn("Missing Req_Initialize", rejected["error"]["message"])
        valid = translate("package main {class F {}static func F.f(const Int n) Int {return n;}print(F.f(3));}")["text"]
        result = execute(valid)
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["3"])

    def test_statement_targets_and_operand_count_are_grammar_constraints(self):
        source = "package main {Int x=1;x=x+1;print(x);}"
        text = translate(source)["text"]
        from .semantic_model import Model
        model = Model(text)
        assignment = next(row for row in model.records if row.name == "Req_Assign")
        literal = next(symbol for symbol, row in model.definitions.items() if row.name == "Req_IntegerLiteral")
        line = text.splitlines()[assignment.line - 1]
        self.grammar_rejects(text.replace(line, line.replace(
            assignment.arguments[1].name + ",", literal + ",", 1)))
        operation = next(row for row in model.records if row.name == "Req_Operation")
        line = text.splitlines()[operation.line - 1]
        self.grammar_rejects(text.replace(line, line[:-2] + ", " + literal + ");"))

    def test_required_methods_and_complete_contracts_have_schema_constraints(self):
        text = translate("package main {class abstract Display {func get() Int;}}")["text"]
        function = next(row["symbol"] for row in translate(
            "package main {class abstract Display {func get() Int;}}")["rows"] if row["predicate"] == "Req_IsFunction")
        self.grammar_rejects(text.replace(f"Req_IsFunction({function});",
                                         f"Req_IsFunction({function});\nReq_Static({function});"))
        contract = translate("""package main {class F:Sort(2) {TypeAlias H=((T:Type)->(x:T)->T);}
static func H F.id {return x;}}""")["text"]
        function = next(line.split("(")[1].split(",")[0] for line in contract.splitlines()
                        if line.lstrip().startswith("Req_Contract("))
        self.grammar_rejects(contract.replace(f"Req_Contract({function},",
                                             f"Req_NoResult({function});\nReq_Contract({function},"))

    def test_grammar_only_does_not_reject_an_unported_semantic_form(self):
        source = """package main {class Box {Int n;}
constructor func Box(Int n) Box {if(n>0){this.n=n;}else{this.n=0;}}}"""
        text = translate(source)["text"]
        self.assertTrue(execute(text, composition_only=True)["accepted"])
        full = execute(text)
        self.assertTrue(full["compositionAccepted"])
        self.assertEqual(full["error"]["stage"], "unsupported")

    def test_wrong_return_type_and_missing_return_remain_semantic(self):
        for body, message in (("return true;", "Type mismatch"), ("Int x=1;", "return on every path")):
            text = translate("package main {class F {}static func F.bad() Int {" + body + "}}")["text"]
            self.assertTrue(execute(text, composition_only=True)["accepted"])
            result = execute(text)
            self.assertTrue(result["compositionAccepted"])
            self.assertEqual(result["error"]["stage"], "semantic")
            self.assertIn(message, result["error"]["message"])

    def test_body_implementation_has_no_repeated_ownership_or_shape_checks(self):
        function = x_rules.body
        source = inspect.getsource(function)
        self.assertNotIn("c.owner(", source)
        self.assertNotIn('"Req_IsBlock"', source)
        self.assertNotIn('"Req_Body", True', source)
        self.assertIn('"Req_BlockValid"', source)
        self.assertIn('result == "Void" or returns', source)
        for module in (x_rules, x_object_rules, x_type_rules):
            tree = ast.parse(inspect.getsource(module))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if (isinstance(node.func.value, ast.Name) and node.func.value.id == "c"
                            and node.func.attr == "owner"):
                        self.assertEqual(len(node.args), 1, (module.__name__, node.lineno))

    def test_schema_is_authoritative_not_repeated_in_the_body_rule(self):
        text = translate(SOURCE)["text"]
        text = text.replace("Req_InContext(function_2, body_2);", "Req_InContext(function, body_2);")
        self.grammar_rejects(text)
        weakened = Composition(COMPOSITION.source.replace("%owned Req_Body 0 1\n", ""))
        with patch.object(x_rules, "COMPOSITION", weakened):
            # Only constants are returned in this graph: ownership has no additional dynamic-reference condition.
            constants = translate(SOURCE.replace("return n+1;", "return 1;").replace("return n+2;", "return 2;"))["text"]
            constants = constants.replace("Req_InContext(function_2, body_2);",
                                          "Req_InContext(function, body_2);")
            result = execute(constants, composition_only=True)
            self.assertTrue(result["accepted"], result["error"])
            semantic = execute(constants)
            self.assertTrue(semantic["accepted"], semantic["error"])
            self.assertEqual(semantic["summary"]["output"], ["1"])

    def test_order_is_validated_once_then_reused_by_semantic_rules(self):
        from . import x_rules
        text = translate(SOURCE)["text"]
        with patch.object(x_rules, "validate_topology", wraps=x_rules.validate_topology) as topology:
            result = execute(text)
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(topology.call_count, 1)
        self.assertEqual(len([event for event in result["events"] if event["rule"] == "Req_GraphWellFormed"]), 1)
        self.assertEqual(len([event for event in result["events"] if event["rule"] == "Req_CompositionTopology"]), 1)
        self.assertGreater(result["compositionReport"]["orderedLists"], 0)

    def test_invalid_constraint_directives_fail_loudly(self):
        for suffix in (
            "%owned Req_Body 0 9",
            "%ordered Req_Body 0 1",
            "%owned Req_Name 0 1",
            "%require Req_IsFunction : Req_Missing",
            "%children Req_IsClass : Req_Item 1 Req_IsVar",
            "%children Req_IsClass : Req_Item 2",
        ):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                Composition(COMPOSITION.source + "\n" + suffix + "\n")

    def test_dependency_free_cli_has_an_explicit_composition_only_mode(self):
        text = translate("package main {Int x=true;}")["text"]
        result = subprocess.run([sys.executable, "-S", "-m", "bridges_layers", "-", "--composition-only", "--json"],
                                input=text, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["compositionAccepted"])
        self.assertIsNone(report["staticAccepted"])
        self.assertEqual(report["runtimeTraceComplete"], True)
        self.assertNotIn("output", report["summary"])


class QuietHandler(Handler):
    def log_message(self, format, *args):
        pass


class GrammarTransportTests(unittest.TestCase):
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

    def post(self, payload):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=20)
        try:
            connection.request("POST", "/api/x/check", body=json.dumps(payload),
                               headers={"Content-Type": "application/json"})
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_composition_only_response_is_not_a_semantic_success(self):
        text = translate("package main {Int x=true;}")["text"]
        status, result = self.post({"text": text, "composition_only": True, "check_only": False})
        self.assertEqual(status, 200)
        self.assertTrue(result["compositionOnly"])
        self.assertIsNone(result["staticAccepted"])
        self.assertEqual(result["runtimeTrace"], [])
        self.assertEqual(result["execution"]["status"], "not-run")
        self.assertEqual(self.post({"text": text, "composition_only": "yes"})[0], 400)


if __name__ == "__main__":
    unittest.main()
