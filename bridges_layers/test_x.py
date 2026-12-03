from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import subprocess
import sys
from threading import Thread
import tempfile
import unittest
from unittest.mock import patch

from nod.language import LanguageError, run_source
from nod.runtime import World
from .nod_rules import Trace, catalog, check_grammar as check
from .server import Handler
from .x_language import decode, scan, translate

ROOT = Path(__file__).parent.parent
SIMPLE = """package main {
class Functions {}
static func Functions.twice(Int x) Int { return x+x; }
Int result=Functions.twice(3);
print(result);
}"""


class LanguageXTests(unittest.TestCase):
    def test_only_node_and_req_syntax(self):
        x = translate(SIMPLE)
        declared, records = scan(x["text"])
        self.assertTrue(declared)
        self.assertTrue(all(row.name.startswith("Req_") for row in records))
        self.assertEqual(len([row for row in records if row.name == "Req_CheckProgram"]), 1)
        self.assertNotIn(SIMPLE, x["text"])
        self.assertTrue(any(row.name == "Req_Apply" for row in records))
        units, _, _ = decode(x["text"])
        self.assertEqual(units[0].name, "main.nod")

    def test_no_original_source_or_nod_parser_needed_for_execution(self):
        x = translate(SIMPLE)["text"]
        with patch("nod.runtime.parse", side_effect=AssertionError("Implicit source parsing")), \
             patch("bridges_layers.x_language.parse", side_effect=AssertionError("Original source parsing")):
            result = check(x, check_only=False)
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["6"])
        self.assertEqual(result["summary"]["variables"], run_source(SIMPLE)["variables"])

    def test_saved_x_executes_in_a_fresh_process(self):
        script = """
import json,sys
from bridges_layers.nod_rules import check_grammar as check
result=check(sys.stdin.read(),check_only=False)
assert result['accepted'],result['error']
print(json.dumps(result['summary']['output']))
"""
        result = subprocess.run([sys.executable, "-c", script], input=translate(SIMPLE)["text"],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), ["6"])

    def test_actual_call_chain_and_source_req_correspondence(self):
        result = check(translate(SIMPLE)["text"])
        call = next(event for event in result["events"] if event["rule"] == "Req_Apply")
        self.assertTrue(call["children"])
        self.assertEqual(call["status"], "returned")
        row = result["records"][call["origin"]["record"]]
        self.assertEqual(row["predicate"], "Req_Apply")
        self.assertEqual(row["subject"], call["origin"]["symbol"])
        methods = {result["events"][child]["method"] for child in call["children"]}
        self.assertIn("expression", methods)
        self.assertIn("resolve_signature", methods)

    def test_focused_trace_records_real_descendants_without_hiding_clipping(self):
        x = translate(SIMPLE)
        symbol = next(row["symbol"] for row in x["rows"] if row["predicate"] == "Req_Apply")
        result = check(x["text"], focus=symbol)
        self.assertTrue(result["accepted"])
        self.assertGreater(result["filteredCalls"], 0)
        self.assertTrue(result["traceComplete"])
        self.assertTrue(any(event["rule"] == "Req_Apply" for event in result["events"]))
        self.assertTrue(any(event["rule"] == "Req_Apply" and event["phase"] == "static checking"
                            for event in result["events"]))
        self.assertTrue(all(event["origin"]["symbol"] == symbol or any(
            origin["symbol"] == symbol for origin in event["relatedOrigins"])
            for event in result["events"] if event["parent"] is None))

    def test_editing_x_changes_real_execution_not_left_source(self):
        x = translate(SIMPLE)["text"]
        edited, count = re.subn(r'("INTEGER", )"3"(\);)', r'\g<1>"4"\2', x, count=1)
        self.assertEqual(count, 1)
        self.assertEqual(check(edited, check_only=False)["summary"]["output"], ["8"])

    def test_expression_wrappers_map_to_the_actual_operation_checker(self):
        x = translate(SIMPLE)
        symbol = next(row["symbol"] for row in x["rows"] if row["predicate"] == "Req_Operation")
        result = check(x["text"], focus=symbol)
        self.assertTrue(result["accepted"])
        self.assertTrue(any(event["method"] == "expression" and any(
            origin["symbol"] == symbol for origin in event["relatedOrigins"])
            for event in result["events"]))

    def test_invalid_call_translates_but_is_rejected_by_real_semantics(self):
        result = check(translate(SIMPLE.replace("twice(3)", "twice(true)"))["text"])
        self.assertFalse(result["accepted"])
        self.assertTrue(any(event["status"] == "raised" for event in result["events"]
                            if event["rule"] == "Req_Apply"))
        self.assertTrue(any(event.get("result") is False for event in result["events"]
                            if event["rule"] == "Req_TypeCompatible"))

    def test_program_state_does_not_leak_between_parallel_runs_or_patch_world(self):
        original = World.expression
        texts = [translate(SIMPLE.replace("twice(3)", f"twice({value})"))["text"] for value in (3, 5)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda text: check(text, check_only=False), texts))
        self.assertEqual([result["summary"]["output"] for result in results], [["6"], ["10"]])
        self.assertIs(World.expression, original)

    def test_catalog_uses_exact_existing_semantic_implementation(self):
        entry = next(rule for rule in catalog() if rule["method"] == "check_call")
        self.assertTrue(entry["large"])
        self.assertIn("def check_call", entry["source"])
        self.assertNotIn("req_trace.invoke", entry["source"])
        self.assertGreater(entry["physicalLines"], 35)

    def test_malformed_x_never_repairs_from_source(self):
        x = translate(SIMPLE)["text"]
        bad = [
            "let x=3;", "node x; node x;", "node x; Req_Unknown(x);",
            x.replace("Req_CheckProgram(u0);", ""),
            x.replace("Req_CheckProgram(u0);", "Req_CheckProgram(u0); Req_CheckProgram(u0);"),
            x.replace('"INTEGER", "3"', '"INTEGER", "true"'),
            x.replace("Req_Apply(", "Req_Unknown("),
            x + "node orphan;",
        ]
        for text in bad:
            with self.subTest(text=text[:50]), self.assertRaises((LanguageError, ValueError)):
                check(text)
        with self.assertRaises(LanguageError):
            check(x, focus="not_a_subject")

    def test_multiple_files_preserve_main_file_placement_and_merged_packages(self):
        source = "package main {import lib;Int value=lib.value;print(value);}"
        sources = {"lib/one.nod": "package lib {public Int value=3;}",
                   "lib/two.nod": "package lib {Int extra=4;}"}
        result = check(translate(source, sources)["text"], check_only=False)
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], run_source(source, sources)["output"])
        bad = translate("package lib {}", {"other.nod": "package main {print(1);}"})["text"]
        self.assertFalse(check(bad, check_only=False)["accepted"])

    def test_advanced_original_examples_all_check_through_x(self):
        for name in ("string", "abstract", "any_evidence", "nat", "nat_order",
                     "dependent", "layout", "proposition", "theory"):
            source = (ROOT / "nod" / f"{name}_example.nod").read_text()
            with self.subTest(example=name):
                result = check(translate(source)["text"])
                self.assertTrue(result["accepted"], result["error"])
                expected = run_source(source, check_only=True)
                self.assertEqual(result["summary"]["output"], expected["output"])
                self.assertEqual(len(result["summary"]["classes"]), len(expected["classes"]))
                self.assertEqual(len(result["summary"]["functions"]), len(expected["functions"]))

    def test_trusted_library_cannot_be_forged_and_missing_library_is_not_implicit(self):
        source = (ROOT / "nod/nat_example.nod").read_text()
        x = translate(source)
        rows = [row for row in x["rows"] if row["file"] == "sys.numbers.nod"
                and row["kind"] == "INTEGER"]
        row = rows[0]
        replacement = re.sub(r'("INTEGER", )"([0-9]+)"',
                             lambda match: match[1] + json.dumps(str(int(match[2]) + 1)), row["text"])
        with self.assertRaisesRegex(LanguageError, "exact installed"):
            check(x["text"].replace(row["text"], replacement, 1))
        missing = check(translate('package main {import absent;print(1);}')["text"])
        self.assertFalse(missing["accepted"])
        self.assertIn("Missing explicit compilation unit", missing["error"]["message"])

    def test_origin_is_diagnostic_not_a_semantic_authority(self):
        x = translate(SIMPLE)["text"]
        changed = re.sub(r"Req_Origin\(([^,]+), [0-9]+, [0-9]+\);", r"Req_Origin(\1, 1, 1);", x)
        self.assertEqual(check(changed, check_only=False)["summary"]["output"], ["6"])

    def test_trace_clipping_does_not_cut_off_semantic_execution(self):
        x = translate(SIMPLE)["text"]
        with patch("bridges_layers.nod_rules.Trace", side_effect=lambda **kw: Trace(limit=7, **kw)):
            result = check(x, check_only=False)
        self.assertTrue(result["accepted"])
        self.assertEqual(result["summary"]["output"], ["6"])
        self.assertEqual(len(result["events"]), 7)
        self.assertFalse(result["traceComplete"])
        self.assertGreater(result["omittedCalls"], 0)

    def test_language_x_cli(self):
        with tempfile.TemporaryDirectory(prefix="language-x-cli-") as directory:
            path = Path(directory) / "program.x"
            path.write_text(translate(SIMPLE)["text"])
            result = subprocess.run([sys.executable, "-m", "bridges_layers.x_cli", str(path), "--run", "--grammar-debug"],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["summary"]["output"], ["6"])
            self.assertNotIn("events", report)
            path.write_text("let x=3;")
            invalid = subprocess.run([sys.executable, "-m", "bridges_layers.x_cli", str(path), "--grammar-debug"],
                                     capture_output=True, text=True, timeout=30)
            self.assertEqual(invalid.returncode, 1)
            self.assertNotIn("Traceback", invalid.stderr)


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
            return response.status, response.read()
        finally:
            connection.close()

    def test_new_page_and_catalog_with_previous_slice_preserved(self):
        self.assertIn(b"Raw Nod program", self.request("GET", "/")[1])
        self.assertEqual(self.request("GET", "/slice")[0], 200)
        status, body = self.request("GET", "/api/grammar-x/catalog")
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertGreater(result["largeRules"], 0)
        self.assertGreater(len(result["grammar"]), 60)

    def test_translation_and_source_free_check_are_separate_endpoints(self):
        status, body = self.request("POST", "/api/grammar-x/translate", {"source": SIMPLE})
        self.assertEqual(status, 200)
        text = json.loads(body)["text"]
        status, body = self.request("POST", "/api/grammar-x/check", {"text": text, "check_only": False})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["summary"]["output"], ["6"])
        self.assertEqual(self.request("POST", "/api/grammar-x/check", {"source": SIMPLE, "text": text})[0], 400)
        self.assertEqual(self.request("POST", "/api/grammar-x/check", {"text": text, "check_only": "yes"})[0], 400)


if __name__ == "__main__":
    unittest.main()
