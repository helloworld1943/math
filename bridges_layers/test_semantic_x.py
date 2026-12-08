from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
from threading import Thread
import tempfile
import unittest
from unittest.mock import patch

from nod.language import LanguageError, run_source
from .nod_rules import check
from .semantic_model import Model, SCHEMAS
from .semantic_x import translate
from .server import Handler

ROOT = Path(__file__).parent.parent
SIMPLE = "package main {Int x=3;print(x);}"
MANUAL = """
node p; node u; node main; node Int; node three; node x; node sum; node out;
Req_Program(p,u);
Req_Unit(u,"main.nod","user",main);
Req_InContext(p,u);
Req_IsPackage(main,"main");
Req_InContext(u,main);
Req_BuiltinType(Int,"Int");
Req_IntegerLiteral(three,3);
Req_IsVar(x);
Req_InContext(main,x);
Req_DeclaredType(x,Int);
Req_Initialize(x,three);
Req_Item(main,0,x);
Req_Operation(sum,"+",x,x);
Req_Print(out,sum);
Req_InContext(main,out);
Req_Item(main,1,out);
Req_CheckProgram(p);
"""


class SemanticTests(unittest.TestCase):
    def test_owned_families_have_an_explicit_unported_translation_boundary(self):
        source = (ROOT / "nod/family_example.nod").read_text()
        with self.assertRaises(LanguageError) as caught:
            translate(source)
        self.assertEqual(caught.exception.stage, "unsupported")
        self.assertIn("No Nod fallback", caught.exception.message)

    def test_named_cases_have_an_explicit_unported_translation_boundary(self):
        for source in ((ROOT / "nod/named_family_example.nod").read_text(),
                       "package main {class X@Type {some:{}}}"):
            with self.subTest(source=source), self.assertRaises(LanguageError) as caught:
                translate(source)
            self.assertEqual(caught.exception.stage, "unsupported")
            self.assertIn("No Nod fallback", caught.exception.message)

    def test_translation_really_removes_grammar_entities_not_only_hides_them(self):
        x = translate(SIMPLE)
        model = Model(x["text"])
        self.assertEqual(len(model.definitions), 8)
        self.assertTrue(all(row.name in SCHEMAS for row in model.records))
        for forbidden in ("Req_Token", "Req_Origin", "Req_Postfix", "Req_Arguments", "Req_Start",
                          "Req_ProgramDescription", "Req_Expression", "TokenSequence"):
            self.assertNotIn(forbidden, x["text"])
        self.assertIn("Req_IsVar(x);", x["text"])
        self.assertIn("Req_DeclaredType(x, Int);", x["text"])
        self.assertIn("Req_IntegerLiteral(integer, 3);", x["text"])
        self.assertIn("Req_Initialize(x, integer);", x["text"])

    def test_handwritten_graph_runs_without_nod_source_or_translator(self):
        with patch("bridges_layers.semantic_x.parse", side_effect=AssertionError("Original source unavailable")), \
             patch("nod.runtime.parse", side_effect=AssertionError("Implicit user source load")):
            result = check(MANUAL, check_only=False)
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["6"])
        self.assertEqual(result["summary"]["variables"]["x"], 3)

    def test_high_level_graph_reuses_actual_node_identity_and_argument_slots(self):
        model = Model(MANUAL)
        operation = next(row for row in model.records if row.name == "Req_Operation")
        node = model.fact_nodes[operation.id]
        payload = json.loads(node.value)
        slots = [arg["slot"] for arg in payload["arguments"] if "slot" in arg]
        self.assertEqual(slots[-1], slots[-2])
        self.assertEqual(model.snapshot.get_output_count(node), 2)  # Subject sum and shared x.

    def test_an_initializer_edit_changes_semantics_without_changing_original_source(self):
        x = translate(SIMPLE)["text"]
        edited = x.replace("Req_IntegerLiteral(integer, 3);", "Req_IntegerLiteral(integer, 9);")
        self.assertEqual(check(edited, check_only=False)["summary"]["output"], ["9"])
        self.assertEqual(run_source(SIMPLE)["output"], ["3"])

    def test_declared_type_is_not_a_proof_of_initializer_compatibility(self):
        text = translate(SIMPLE)["text"].replace(
            'Req_BuiltinType(Int, "Int");', 'Req_BuiltinType(Int, "Bool");')
        result = check(text)
        self.assertFalse(result["accepted"])
        self.assertIn("Expected Bool, got Int", result["error"]["message"])
        self.assertTrue(any(event["rule"] == "Req_TypeCompatible" and event.get("result") is False
                            for event in result["events"]))

    def test_context_and_relation_tampering_is_not_silently_ignored(self):
        x = translate(SIMPLE)["text"]
        cases = [
            x.replace("Req_DeclaredType(x, Int);", ""),
            x.replace("Req_InContext(package_main, x);", ""),
            x.replace("Req_IsVar(x);", "Req_IsBlock(x);"),
            x.replace("Req_Initialize(x, integer);", "Req_Initialize(x, integer); Req_Initialize(x, integer);"),
            x + "Req_Result(x, Int);",
            x.replace('Req_Reference(ref_x, package_main, "x");', 'Req_Reference(ref_x, program, "x");'),
            x + "node orphan; Req_IntegerLiteral(orphan, 1);",
            x + 'Req_Token(x, "INTEGER", "3");',
        ]
        for text in cases:
            with self.subTest(text=text[-100:]), self.assertRaises(LanguageError):
                check(text)

    def test_ownership_cycles_and_expression_cycles_are_explicit_errors(self):
        with self.assertRaisesRegex(LanguageError, "Cyclic"):
            check(MANUAL.replace("Req_InContext(p,u);", "Req_InContext(main,u);"))
        with self.assertRaisesRegex(LanguageError, "cyclic"):
            check(MANUAL.replace('Req_Operation(sum,"+",x,x);', 'Req_Operation(sum,"+",sum,x);'))

    def test_symbol_renaming_does_not_change_named_variable_semantics(self):
        x = translate(SIMPLE)["text"]
        # Rename an identity, not Req_Name's quoted source binding or a lookup string.
        import re
        x = re.sub(r'\bx\b(?=(?:[,);]|;))', "identity_42", x)
        result = check(x, check_only=False)
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["3"])

    def test_actual_call_chain_maps_to_the_semantic_apply_relation(self):
        source = (ROOT / "bridges_layers/example.nod").read_text()
        x = translate(source)
        subject = next(row["symbol"] for row in x["rows"] if row["predicate"] == "Req_Apply")
        result = check(x["text"], focus=subject)
        self.assertTrue(result["accepted"])
        call = next(event for event in result["events"] if event["rule"] == "Req_Apply")
        self.assertEqual(call["origin"]["symbol"], subject)
        row = result["records"][call["origin"]["record"]]
        self.assertEqual(row["predicate"], "Req_Apply")
        self.assertTrue(call["children"])

    def test_initialize_relation_points_to_its_real_type_check_focus(self):
        result = check(translate(SIMPLE)["text"])
        relation = next(row for row in result["records"] if row["predicate"] == "Req_Initialize")
        self.assertEqual(relation["subject"], "x")
        self.assertEqual(relation["focus"], "integer")
        focused = check(translate(SIMPLE)["text"], focus=relation["focus"])
        self.assertTrue(any(event["rule"] == "Req_TypeCompatible" for event in focused["events"]))

    def test_common_builtin_is_one_semantic_node_not_one_per_annotation(self):
        source = "package main {Int x=1;Int y=2;Int z=x+y;print(z);}"
        model = Model(translate(source)["text"])
        self.assertEqual(len([row for row in model.records if row.name == "Req_BuiltinType"]), 1)

    def test_scope_and_order_preserve_mutation_control_flow_aliases_and_copy(self):
        source = """package main {
class Box {Int n;}
Box a=Box{n:2};Box b=a;Box c=a.Copy();
Int total=0;Int i=0;
while(i<3){total=total+a.n;i=i+1;}
if(total==6){b.n=9;}else{b.n=0;}
print(a.n);print(c.n);print(total);print(a==b);
}"""
        actual = check(translate(source)["text"], check_only=False)
        self.assertTrue(actual["accepted"], actual["error"])
        self.assertEqual(actual["summary"]["output"], run_source(source)["output"])

    def test_multi_file_packages_keep_visibility_and_entry_placement(self):
        source = "package main {import lib;Int value=lib.value;print(value);}"
        sources = {"lib/one.nod": "package lib {public Int value=3;}",
                   "lib/two.nod": "package lib {Int extra=4;}"}
        result = check(translate(source, sources)["text"], check_only=False)
        self.assertEqual(result["summary"]["output"], ["3"])
        bad = check(translate("package lib {}", {"other.nod": "package main {print(1);}"} )["text"], check_only=False)
        self.assertFalse(bad["accepted"])

    def test_reference_examples_preserve_observations_or_report_unported_named_syntax(self):
        for name in ("string", "abstract", "any_evidence", "nat", "nat_order",
                     "dependent", "layout", "proposition", "theory"):
            source = (ROOT / "nod" / f"{name}_example.nod").read_text()
            with self.subTest(example=name):
                expected = run_source(source)
                if name in ("dependent", "layout", "proposition"):
                    with self.assertRaises(LanguageError) as caught:
                        translate(source)
                    self.assertEqual(caught.exception.stage, "unsupported")
                    self.assertIn("No Nod fallback", caught.exception.message)
                    continue
                result = check(translate(source)["text"], check_only=False)
                self.assertTrue(result["accepted"], result["error"])
                self.assertEqual(result["summary"]["output"], expected["output"])
                self.assertEqual(result["summary"]["variableViews"], expected["variableViews"])
                self.assertEqual(len(result["summary"]["classes"]), len(expected["classes"]))
                self.assertEqual(len(result["summary"]["functions"]), len(expected["functions"]))

    def test_library_authority_checks_semantics_not_user_supplied_role_flags(self):
        source = (ROOT / "nod/nat_example.nod").read_text()
        x = translate(source)
        model = Model(x["text"])
        row = next(row for row in model.records if row.name == "Req_IntegerLiteral"
                   and any(item["line"] == row.line and item["file"] == "sys.numbers.nod" for item in x["rows"]))
        old = f"Req_IntegerLiteral({row.arguments[0].name}, {row.arguments[1]});"
        changed = f"Req_IntegerLiteral({row.arguments[0].name}, {row.arguments[1] + 1});"
        with self.assertRaisesRegex(LanguageError, "installed library"):
            check(x["text"].replace(old, changed))

    def test_constants_names_and_operators_cannot_inject_backend_statements(self):
        for text in (
            MANUAL.replace('Req_Operation(sum,"+",x,x);', 'Req_Operation(sum,";print(999);",x,x);'),
            MANUAL.replace('Req_IsVar(x);', 'Req_IsVar(x); Req_Name(x,"x;print(999)");'),
            MANUAL.replace('Req_IsPackage(main,"main");', 'Req_IsPackage(main,"main {print(999);}");'),
        ):
            with self.assertRaises(LanguageError):
                check(text)

    def test_string_and_large_integer_values_are_semantic_data(self):
        source = 'package main {String x="quote: \\" and λ\\n";print(x);print(' + "9" * 100 + ');}'
        result = check(translate(source)["text"], check_only=False)
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], run_source(source)["output"])

    def test_saved_semantic_x_works_in_a_fresh_process(self):
        script = """
import json,sys
from bridges_layers.nod_rules import check
r=check(sys.stdin.read(),check_only=False)
assert r['accepted'],r['error']
print(json.dumps(r['summary']['output']))
"""
        result = subprocess.run([sys.executable, "-c", script], input=MANUAL,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), ["6"])

    def test_recursive_functions_preserve_the_existing_semantics(self):
        source = """package main {
class Functions {}
static func Functions.factorial(Int n) Int {
    if(n<=1){return 1;}else{return n*Functions.factorial(n-1);}
}
print(Functions.factorial(6));
}"""
        result = check(translate(source)["text"], check_only=False)
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["720"])

    def test_default_cli_translates_and_executes_semantic_x(self):
        with tempfile.TemporaryDirectory(prefix="semantic-x-cli-") as directory:
            path = Path(directory) / "main.nod"
            path.write_text(SIMPLE)
            translated = subprocess.run([sys.executable, "-m", "bridges_layers.x_cli", str(path), "--translate"],
                                        capture_output=True, text=True, timeout=30)
            self.assertEqual(translated.returncode, 0, translated.stderr)
            self.assertIn("Req_IsVar(x);", translated.stdout)
            self.assertNotIn("Req_Token", translated.stdout)
            saved = Path(directory) / "program.x"
            saved.write_text(translated.stdout)
            executed = subprocess.run([sys.executable, "-m", "bridges_layers.x_cli", str(saved), "--run"],
                                      capture_output=True, text=True, timeout=30)
            self.assertEqual(executed.returncode, 0, executed.stderr)
            self.assertEqual(json.loads(executed.stdout)["summary"]["output"], ["3"])


class QuietHandler(Handler):
    def log_message(self, format, *args):
        pass


class TransportTests(unittest.TestCase):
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
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=30)
        try:
            connection.request(method, path, body=json.dumps(payload) if payload is not None else None,
                               headers={"Content-Type": "application/json"})
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_primary_catalog_and_translation_expose_no_grammar_constructors(self):
        status, catalog = self.request("GET", "/api/x/catalog")
        self.assertEqual(status, 200)
        self.assertEqual(catalog["grammar"], [])
        self.assertTrue(any(row["name"] == "Req_IsVar" for row in catalog["vocabulary"]))
        status, x = self.request("POST", "/api/x/translate", {"source": SIMPLE})
        self.assertEqual(status, 200)
        self.assertNotIn("Req_Token", x["text"])
        status, result = self.request("POST", "/api/x/check", {"text": x["text"], "check_only": False})
        self.assertEqual(status, 200)
        self.assertEqual(result["summary"]["output"], ["3"])

    def test_family_translation_rejection_is_explicit_over_http(self):
        source = (ROOT / "nod/family_example.nod").read_text()
        status, result = self.request("POST", "/api/x/translate", {"source": source})
        self.assertEqual(status, 400)
        self.assertIn("No Nod fallback", result["error"])
        self.assertNotIn("text", result)

    def test_primary_checker_rejects_old_grammar_serialization(self):
        from .x_language import translate as grammar_translate
        status, result = self.request("POST", "/api/x/check", {"text": grammar_translate(SIMPLE)["text"]})
        self.assertEqual(status, 400)
        self.assertFalse(result["ok"])
        self.assertIn("grammar/token records are not Language X", result["error"])


if __name__ == "__main__":
    unittest.main()
