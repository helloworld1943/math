import json
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

from .server import Handler


class QuietHandler(Handler):
    def log_message(self, format, *args):
        pass


class ServerTests(unittest.TestCase):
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
        connection = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def run_source(self, source):
        status, headers, body = self.request(
            "POST", "/api/run", json.dumps({"source": source}),
            {"Content-Type": "application/json"},
        )
        return status, json.loads(body)

    def test_page_and_all_assets(self):
        for path, content_type in (
            ("/", "text/html"), ("/app.js", "text/javascript"), ("/project.js", "text/javascript"),
            ("/style.css", "text/css"), ("/example.nod", "text/plain"),
            ("/tokenizer.html", "text/html"), ("/grammar.html", "text/html"),
            ("/stage.js", "text/javascript"), ("/graph.js", "text/javascript"),
            ("/stage.css", "text/css"),
            ("/package_example.json", "application/json"),
            ("/theory.html", "text/html"), ("/theory.js", "text/javascript"),
            ("/theory_example.nod", "text/plain"),
            ("/dependent_example.nod", "text/plain"),
            ("/proposition_example.nod", "text/plain"),
            ("/nat_example.nod", "text/plain"),
            ("/nat_order_example.nod", "text/plain"),
            ("/nat_order_reference.lean", "text/plain"),
            ("/nat_order.md", "text/plain"),
            ("/string_example.nod", "text/plain"),
        ):
            status, headers, body = self.request("GET", path)
            self.assertEqual(status, 200)
            self.assertIn(content_type, headers["Content-Type"])
            self.assertTrue(body)
            self.assertEqual(headers["Cache-Control"], "no-store")

    def test_virtual_explorer_accepts_relative_source_paths_without_filesystem_imports(self):
        source = "package main{import library;print(library.n);}"
        files = {"lib/first.nod": "package library{Int a=2;}",
                 "lib/nested/second.nod": "package library{public Int n=a+1;}"}
        status, _, body = self.request("POST", "/api/run", json.dumps({"source": source, "sources": files}),
                                       {"Content-Type": "application/json"})
        payload = json.loads(body)
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["output"], ["3"])
        self.assertEqual(set(payload["fileGraphs"]), {"main.nod", *files})
        self.assertEqual([step["file"] for step in payload["initializationOrder"]],
                         ["lib/first.nod", "lib/nested/second.nod"])
        for name in ("../file.nod", "/file.nod", "a//b.nod", "a/./b.nod", "a\\b.nod", "C:/a.nod", "main.nod"):
            with self.subTest(name=name):
                status, _, body = self.request("POST", "/api/run", json.dumps({
                    "source": "package main{}", "sources": {name: "package library{}"},
                }), {"Content-Type": "application/json"})
                payload = json.loads(body)
                self.assertEqual(status, 400, payload)
                self.assertEqual(payload["error"]["stage"], "input")
                self.assertNotIn("nodes", payload)
                self.assertNotIn("output", payload)

    def test_real_language_round_trip(self):
        status, payload = self.run_source('package main {print(2+3);\n}')
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["output"], ["5"])
        self.assertEqual(payload["nodes"][-1]["id"], payload["final"])

    def test_checked_nat_order_proof_round_trip(self):
        status, _, body = self.request("GET", "/nat_order_example.nod")
        self.assertEqual(status, 200)
        source = body.decode()
        status, payload = self.run_source(source)
        self.assertEqual(status, 200, payload)
        report = next(item for item in payload["proofReports"] if "seven_gt_five" in item["names"])
        self.assertEqual(report["fields"]["n"]["numeral"], 6)
        self.assertEqual(report["fields"]["m"]["numeral"], 7)
        self.assertTrue(payload["proofGraph"]["nodes"])
        status, failed = self.run_source(source.replace("Step(six,six,reflexivity)",
                                                       "Step(six,six,true)"))
        self.assertEqual(status, 400, failed)
        for key in ("output", "nodes", "proofReports", "proofGraph"):
            self.assertNotIn(key, failed)
        status, _, body = self.request("GET", "/app.js")
        self.assertEqual(status, 200)
        for selector in ("nat-order-example", "proof-reports", "proof-details", "proof-graph"):
            self.assertIn(selector, body.decode())

    def test_universal_nat_bound_example_round_trip(self):
        status, _, body = self.request("GET", "/nat_bound_example.nod")
        self.assertEqual(status, 200)
        status, payload = self.run_source(body.decode())
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["output"][0], "For every Nat n: n + 2 >= 1")
        self.assertTrue(any(function["name"] == "Bounds.prove" for function in payload["functions"]))
        self.assertTrue(any("atZero" in report["names"] for report in payload["proofReports"]))
        status, _, body = self.request("GET", "/nat_bound_reference.lean")
        self.assertEqual(status, 200)
        self.assertIn(b"every_nat_add_two_ge_one", body)
        status, _, body = self.request("GET", "/app.js")
        self.assertEqual(status, 200)
        self.assertIn(b"nat-bound-example", body)

    def test_owned_family_example_round_trip(self):
        status, _, body = self.request("GET", "/family_example.nod")
        self.assertEqual(status, 200)
        status, payload = self.run_source(body.decode())
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["output"], ["<proof AnyBuilder(a=Int, b=truth)>",
                                             "<proof AnyBuilder(a=Bool, b=truthBool)>"])
        self.assertTrue(any(info.get("familyInstanceLayout") for info in payload["classes"]))
        status, failed = self.run_source(body.decode().replace("P.Evidance(", "AnyBuilder.Evidance("))
        self.assertEqual(status, 400, failed)
        self.assertNotIn("output", failed)

    def test_named_case_example_round_trip(self):
        status, _, body = self.request("GET", "/named_family_example.nod")
        self.assertEqual(status, 200)
        status, payload = self.run_source(body.decode())
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["output"], ["true", "true",
            "<proof AnyBuilder(a=Int, b=truth)>", "<proof AnyBuilder(a=Int, b=truth)>"])
        families = {family["name"]: family for family in payload["families"]}
        self.assertEqual([case["name"] for case in families["Nat"]["cases"]], ["zero", "succ"])
        self.assertEqual(families["Nat"]["cases"][0]["fields"], [])
        self.assertEqual(families["Nat"]["cases"][1]["fields"][0]["name"], "previous")
        self.assertTrue(any(node["kind"] == "named_family_case" for node in payload["nodes"]))

    def test_native_string_example_and_scalar_views_round_trip(self):
        from pathlib import Path

        source = Path(__file__).with_name("string_example.nod").read_text()
        status, payload = self.run_source(source)
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["output"], [
            "Hello, Nod!", "true", 'quoted: "text"', "Unicode: " + chr(0x03BB),
            "true", "line one\nline two",
        ])
        self.assertEqual(payload["variableViews"]["greeting"], payload["variableViews"]["same"])
        self.assertTrue(payload["variableViews"]["greeting"]["typeOnly"])
        self.assertEqual(payload["variables"]["message"], "Hello, Nod!")
        self.assertTrue(any(node["kind"] == "STRING" for node in payload["nodes"]))

    def test_string_errors_publish_no_partial_output_or_graph(self):
        for source, stage in (
            ('package main {print("accepted first");print("a"+1);\n}', "type"),
            ('package main {print("\\q");\n}', "tokenizer"),
            ('package main {String s="x";Int i=0;while(i<15){s=s+s;i=i+1;}\n}', "runtime"),
        ):
            status, payload = self.run_source(source)
            self.assertEqual(status, 400, payload)
            self.assertEqual(payload["error"]["stage"], stage)
            self.assertNotIn("output", payload)
            self.assertNotIn("nodes", payload)

    def test_dependent_class_example_round_trip(self):
        from pathlib import Path

        source = Path(__file__).with_name("dependent_example.nod").read_text()
        status, payload = self.run_source(source)
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["output"], ["6", "true", "4", "<proof Any(a=sys.numbers.Nat, b=predicate)>", "9", "5"])
        self.assertTrue(any(node.get("const") for node in payload["nodes"]))
        self.assertTrue(any(node.get("constructor") for node in payload["nodes"]))
        self.assertTrue(any(family["sort"] == 0 for family in payload["generatedPropositions"]))

    def test_library_nat_api_round_trip_and_ui_selectors(self):
        status, _, body = self.request("GET", "/nat_example.nod")
        self.assertEqual(status, 200)
        status, payload = self.run_source(body.decode())
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["output"], ["5", "0", "6", "1", "1", "true", "true", "2"])
        self.assertIn("sys.numbers", payload["packageGraphs"])
        self.assertEqual(payload["semanticTypes"][0]["name"], "sys.numbers.Nat")
        self.assertEqual(payload["variableViews"]["three"]["layout"], None)
        cases = [node for node in payload["nodes"] if node.get("caseLayout")]
        self.assertEqual({node["caseBinding"] for node in cases}, {"z", "s"})
        self.assertTrue(all(node["semanticType"] == "sys.numbers.Nat" for node in cases))
        status, _, html = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b'id="nat-example"', html)
        self.assertIn(b'id="package-graph"', html)

    def test_library_nat_formal_api_loads_checked_source_without_validation_effects(self):
        source = 'package main {import sys.numbers;check sys.numbers.Nat:Type;print(Numbers.fromInt(-1));require(false);\n}'
        status, _, body = self.request("POST", "/api/theory", json.dumps({"source": source}),
                                        {"Content-Type": "application/json"})
        payload = json.loads(body)
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["theory"]["reports"][0]["normal"], "sys.numbers.Nat")
        self.assertIn("sys.numbers", payload["packageGraphs"])
        self.assertEqual(payload["semanticTypes"][0]["builders"],
                         ["sys.numbers.NatZero", "sys.numbers.NatSuccessor"])
        for key in ("output", "objects", "variables"):
            self.assertNotIn(key, payload)

    def test_nat_errors_do_not_publish_partial_outputs_or_leak_state(self):
        status, accepted = self.run_source('package main {import sys.numbers;print(Numbers.toInt(Numbers.fromInt(2)));\n}')
        self.assertEqual(status, 200, accepted)
        for source, stage in (
            ('package main {import sys.numbers;print(7);Numbers.fromInt(-1);\n}', "runtime"),
            ('package main {import sys.numbers;print(7);require(false);\n}', "runtime"),
            ('package main {import sys.numbers;@@Nat n=0;\n}', "type"),
            ('package sys.numbers {public Define Nat:Type;\n}', "package"),
        ):
            status, error = self.run_source(source)
            self.assertEqual(status, 400, error)
            self.assertEqual(error["error"]["stage"], stage)
            self.assertNotIn("output", error)
            self.assertNotIn("nodes", error)
        self.assertEqual(accepted["output"], ["2"])
        status, fresh = self.run_source('package main {print(3);\n}')
        self.assertEqual(status, 200, fresh)
        self.assertNotIn("sys.numbers", fresh["packageGraphs"])

    def test_prop_default_nil_and_const_errors_publish_nothing(self):
        for source in (
            'package main {class P:Prop{}P p;\n}',
            'package main {class P:Prop{}P p=nil;\n}',
            'package main {class P:Prop{}P p=P{};\n}',
            'package main {const Int n=1;n=2;\n}',
            'package main {class X{Int a;}constructor func X.make() X {}\n}',
            'package main {\npublic class Functions{}\nstatic func Functions.id(Type A,A x) A{return x;}\n}',
        ):
            status, payload = self.run_source(source)
            self.assertEqual(status, 400, payload)
            self.assertEqual(payload["error"]["stage"], "type")
            self.assertNotIn("nodes", payload)
            self.assertNotIn("output", payload)

    def test_proposition_example_round_trip_separates_types_and_proofs(self):
        from pathlib import Path

        source = Path(__file__).with_name("proposition_example.nod").read_text()
        status, payload = self.run_source(source)
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["output"], [
            "logic.AnyBuilder(a=sys.numbers.Nat, b=always)", "sys.numbers.Nat", "logic.Truth",
            "<proof logic.AnyBuilder(a=sys.numbers.Nat, b=always)>", "true",
            "logic.AnyBuilder(a=sys.numbers.Nat, b=never)",
            "logic.ExistsBuilder(a=logic.Packed.pair@logic.Packed, b=project)",
            "<proof logic.ExistsBuilder(a=logic.Packed.pair@logic.Packed, b=project)>",
        ])
        self.assertEqual(payload["variables"]["logic.P"]["typeValue"], "logic.AnyBuilder(a=sys.numbers.Nat, b=always)")
        self.assertEqual(payload["variables"]["erased"]["type"], "logic.AnyBuilder(a=sys.numbers.Nat, b=always)")
        self.assertIsNone(payload["variableViews"]["erased"]["layout"])
        self.assertEqual(len(payload["generatedPropositions"]), 3)
        proposition = next(p for p in payload["generatedPropositions"] if p["schema"] == "logic.AnyBuilder" and p["evidenceSpecifications"])
        self.assertEqual(proposition["schema"], "logic.AnyBuilder")
        self.assertEqual(proposition["sort"], 0)
        self.assertEqual(proposition["evidenceSpecifications"], ["logic.AnyBuilder.evidence"])
        generators = [fn for fn in payload["functions"] if fn.get("generator")]
        self.assertEqual({fn["name"] for fn in generators}, {"logic.AnyBuilder.cls", "logic.ExistsBuilder.cls"})
        self.assertFalse(any(fn["unnamed"] for fn in generators))
        self.assertTrue(all(fn["semanticReturns"] == "Sort(0)" and fn["layout"] for fn in generators))
        evidence = next(s for s in payload["families"] if s["name"] == "logic.AnyBuilder")
        self.assertEqual([case["name"] for case in evidence["cases"]], ["evidence"])
        self.assertTrue(all(obj["fields"] == {} for obj in payload["objects"] if obj["prop"]))

    def test_layout_example_asset_and_static_views_round_trip(self):
        status, _, body = self.request("GET", "/layout_example.nod")
        self.assertEqual(status, 200)
        status, payload = self.run_source(body.decode())
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["output"], [
            "numbers.Nat{}", "numbers.Nat{}", "false", "<proof choice.Choice>", "3",
        ])
        self.assertEqual(payload["variableViews"]["numbers.One"]["layout"], "numbers.Nat.succ")
        self.assertIsNone(payload["variableViews"]["erasedOne"]["layout"])
        status, error = self.run_source(body.decode().removesuffix("}\n") + "print(erasedOne.previous);\n}")
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["stage"], "type")
        self.assertNotIn("nodes", error)
        self.assertNotIn("output", error)

    def test_unnamed_constructor_round_trip_and_invalid_calls(self):
        source = "class Box{Int n;}constructor func Box(n) Box {this.n=n;}"
        status, payload = self.run_source("package main {" + (source + "Box b=Box(5);print(b.n);") + "\n}")
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["output"], ["5"])
        self.assertEqual(payload["functions"][0]["name"], "Box")
        self.assertTrue(payload["functions"][0]["unnamed"])
        for suffix in ("Box b=Box();", "Box b=Box(true);", "constructor func Box(n) Box {this.n=n;}"):
            status, payload = self.run_source("package main {" + (source + suffix) + "\n}")
            self.assertEqual(status, 400, payload)
            self.assertEqual(payload["error"]["stage"], "type")
            self.assertNotIn("output", payload)
            self.assertNotIn("nodes", payload)

    def test_missing_results_and_legacy_constructors_publish_no_partial_results(self):
        for declaration in (
            "constructor func Box(){}",
            "constructor func Box.intro(){}",
            "constructor func Box intro() Box{}",
            "func Box constructor intro(){}",
        ):
            status, payload = self.run_source("package main {" + ("print(1);class Box{}" + declaration) + "\n}")
            self.assertEqual(status, 400, payload)
            self.assertEqual(payload["error"]["stage"], "syntax")
            self.assertNotIn("output", payload)
            self.assertNotIn("nodes", payload)

    def test_procedure_api_has_no_source_void_type_or_useful_return(self):
        status, payload = self.run_source('package main {class Functions{}static func Functions.show(Int n){print(n);}Functions.show(7);\n}')
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["output"], ["7"])
        self.assertEqual(payload["functions"][0]["returns"], None)
        self.assertTrue(payload["functions"][0]["procedure"])
        self.assertNotIn("Void", json.dumps(payload))
        for declaration, stage in (
            ("static func Functions.show(){return 1;}", "type"),
            ("static func Functions.show() Void{}", "tokenizer"),
        ):
            status, payload = self.run_source("package main {" + ("print(1);class Functions{}" + declaration) + "\n}")
            self.assertEqual(status, 400, payload)
            self.assertEqual(payload["error"]["stage"], stage)
            self.assertNotIn("output", payload)
            self.assertNotIn("nodes", payload)

    def test_standalone_funcs_publish_no_results(self):
        status, payload = self.run_source('package main {print(1);func id(Int n) Int{return n;}\n}')
        self.assertEqual(status, 400, payload)
        self.assertEqual(payload["error"]["stage"], "type")
        self.assertNotIn("nodes", payload)
        self.assertNotIn("output", payload)

    def test_retired_source_syntax_publishes_no_results(self):
        for source in (
            'package main {axiom N:Type;\n}', 'package main {def Alias:Type=Int;\n}', 'package main {int x=1;\n}', 'package main {bool x=true;\n}',
            'package main {struct Owner{}\n}',
            'package main {class Owner{}static func Int Owner.id(Int x){return x;}\n}',
            'package main {class Owner{}func Owner constructor(){}\n}',
            'package main {class Owner{}static func Owner.id(Int x) Int{return (fun(y:Int)=>y)(x);}\n}',
        ):
            for endpoint in ("/api/run", "/api/theory"):
                with self.subTest(source=source, endpoint=endpoint):
                    status, _, body = self.request("POST", endpoint, json.dumps({
                        "source": source,
                    }), {"Content-Type": "application/json"})
                    payload = json.loads(body)
                    self.assertEqual(status, 400, payload)
                    self.assertIn(payload["error"]["stage"], ("syntax", "tokenizer"))
                    self.assertTrue({"nodes", "output", "syntax", "theory"}.isdisjoint(payload))

    def test_rejected_generated_evidence_publishes_no_partial_result(self):
        from .test_generated_propositions import EVIDENCE, SCHEMA

        for suffix in (
            "P h=Evidence.intro(Int(1));",
            "P h=nil;",
            "P.A=Bool;",
        ):
            status, payload = self.run_source("package main {" + ("print(1);" + SCHEMA + EVIDENCE + suffix) + "\n}")
            self.assertEqual(status, 400, payload)
            self.assertEqual(payload["error"]["stage"], "type")
            self.assertNotIn("nodes", payload)
            self.assertNotIn("output", payload)

    def test_defaults_and_typed_nil_export_as_objects(self):
        status, payload = self.run_source('package main {class X{Bool b;X child;}X absent=nil;X x;Bool flag;print(absent);\n}')
        self.assertEqual(status, 200)
        self.assertTrue(payload["variables"]["absent"]["nil"])
        self.assertFalse(payload["variables"]["x"]["nil"])
        self.assertEqual(payload["variables"]["flag"], False)
        self.assertEqual(payload["objects"][0]["fields"]["b"], False)
        self.assertEqual(payload["objects"][0]["fields"]["child"], payload["variables"]["absent"])
        self.assertEqual(payload["output"], ["X(nil)"])

    def test_bare_nil_is_rejected_without_expected_type(self):
        status, payload = self.run_source('package main {print(nil);\n}')
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["stage"], "type")
        self.assertIn("nil", payload["error"]["message"])
        self.assertNotIn("output", payload)
        self.assertNotIn("nodes", payload)

    def test_error_has_location_but_no_partial_graph_or_output(self):
        for source, stage in (
            ('package main {Int x=true;\n}', "type"), ('package main {print(1);print(1/0);\n}', "runtime"),
            ('package main {Int x=;\n}', "syntax"), ('package main {print(@);\n}', "syntax"), ('package main {print($);\n}', "tokenizer"),
        ):
            status, payload = self.run_source(source)
            self.assertEqual(status, 400)
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["error"]["stage"], stage)
            self.assertIn("line", payload["error"])
            self.assertNotIn("nodes", payload)
            self.assertNotIn("output", payload)

    def test_requests_are_isolated(self):
        self.run_source('package main {Int x=1;\n}')
        status, payload = self.run_source('package main {print(x);\n}')
        self.assertEqual(status, 400)
        self.assertIn("Unknown variable", payload["error"]["message"])

    def test_rule_definition_graph_endpoint(self):
        status, _, body = self.request("GET", "/api/rules")
        self.assertEqual(status, 200)
        payload = json.loads(body)
        for stage in ("tokenizer", "grammar"):
            self.assertTrue(payload[stage]["graph"]["nodes"])
            self.assertTrue(payload[stage]["rules"])

    def test_separate_stage_boundaries(self):
        for path, source, expected_status in (
            ("/api/tokenize", 'package main {Int x=;\n}', 200),
            ("/api/parse", 'package main {Int x=;\n}', 400),
            ("/api/parse", 'package main {Int x=true;\n}', 200),
            ("/api/parse", 'package main {print(1/0);\n}', 200),
            ("/api/parse", 'package main {while(true){}\n}', 200),
            ("/api/tokenize", 'package main {print(@);\n}', 200),
            ("/api/tokenize", 'package main {print($);\n}', 400),
        ):
            status, _, body = self.request("POST", path, json.dumps({"source": source}), {"Content-Type": "application/json"})
            payload = json.loads(body)
            self.assertEqual(status, expected_status, payload)
            self.assertNotIn("output", payload)
            if expected_status == 200:
                self.assertTrue(payload["ok"])
                self.assertTrue(payload["nodes"])

    def test_removed_modes_are_rejected(self):
        status, _, _ = self.request("POST", "/api/run", json.dumps({
            "source": 'package main {print(1);\n}', "modes": {"tokenizer": "equal"},
        }), {"Content-Type": "application/json"})
        self.assertEqual(status, 400)
        self.assertEqual(self.request("GET", "/modes.js")[0], 404)

    def test_package_sources_round_trip(self):
        status, _, body = self.request("POST", "/api/run", json.dumps({
            "source": 'package main {import a;print(Functions.f());\n}',
            "sources": {"a": 'package a {\npublic class Functions{}\npublic static func Functions.f() Int{return 8;}\n}'},
        }), {"Content-Type": "application/json"})
        result = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(result["output"], ["8"])
        self.assertEqual(set(result["packageGraphs"]), {"a", "main"})

    def test_merged_sources_and_dependency_metadata_round_trip(self):
        status, _, body = self.request("POST", "/api/run", json.dumps({
            "source": "package main{import p;print(p.answer);}",
            "sources": {
                "first.nod": "package p{public Int answer=base+1;}",
                "second.nod": "package p{Int base=41;}",
            },
        }), {"Content-Type": "application/json"})
        result = json.loads(body)
        self.assertEqual(status, 200, result)
        self.assertEqual(result["output"], ["42"])
        self.assertEqual([step["name"] for step in result["initializationOrder"]], ["base", "answer"])
        self.assertEqual(set(result["fileGraphs"]), {"main.nod", "first.nod", "second.nod"})
        self.assertEqual(result["executionOrder"][-1]["phase"], "execute")

    def test_library_theory_sources_share_one_checked_syntax_graph(self):
        status, _, body = self.request("POST", "/api/theory", json.dumps({
            "source": "package p{public class First{}}",
            "sources": {"second.nod": "package p{public class Second{}check First:Type;check Second:Type;print(1/0);}"},
        }), {"Content-Type": "application/json"})
        result = json.loads(body)
        self.assertEqual(status, 200, result)
        self.assertEqual([report["term"] for report in result["theory"]["reports"]], ["First", "Second"])
        source_ids = {node["id"] for node in result["syntax"]["nodes"]}
        self.assertTrue(all(report["source"] in source_ids for report in result["theory"]["reports"]))
        self.assertNotIn("output", result)
        self.assertNotIn("main", result["packageGraphs"])

    def test_legacy_package_map_is_not_a_source_alias(self):
        status, _, body = self.request("POST", "/api/run", json.dumps({
            "source": "package main{}", "packages": {},
        }), {"Content-Type": "application/json"})
        self.assertEqual(status, 400, json.loads(body))
        self.assertNotIn("nodes", json.loads(body))

    def test_named_formal_checks_in_main_endpoint(self):
        status, result = self.run_source('package main {class Types{TypeAlias N =Int;}check Types.N:Type;print(1/0);\n}')
        self.assertEqual(status, 200)
        self.assertIn("theory", result)
        self.assertEqual(result["theory"]["reports"][0]["normal"], "Int")
        self.assertEqual(result["execution"], "class specification checking")
        self.assertEqual(result["steps"], 0)
        self.assertEqual(result["variables"], {})
        self.assertEqual(result["output"], ["Types.N : Sort(1)"])

    def test_theory_endpoint_returns_source_and_judgment_graphs(self):
        status, _, body = self.request("POST", "/api/theory", json.dumps({
            "source": 'package main {class Box{}class Types{TypeAlias B =Box;}check Types.B:Type;\n}',
        }), {"Content-Type": "application/json"})
        result = json.loads(body)
        self.assertEqual(status, 200)
        self.assertTrue(result["syntax"]["nodes"])
        self.assertTrue(result["theory"]["nodes"])
        self.assertEqual(result["theory"]["reports"][-1]["type"], "Sort(1)")
        self.assertEqual(result["theory"]["reports"][-1]["normal"], "Box")
        self.assertNotIn("constants", result["theory"])

    def test_theory_error_returns_no_partial_graphs(self):
        status, _, body = self.request("POST", "/api/theory", json.dumps({
            "source": 'package main {class Box{}check Box:Prop;\n}',
        }), {"Content-Type": "application/json"})
        result = json.loads(body)
        self.assertEqual(status, 400)
        self.assertEqual(result["error"]["stage"], "type")
        self.assertNotIn("syntax", result)
        self.assertNotIn("theory", result)

    def test_theory_endpoint_checks_named_classes_without_effects(self):
        status, _, body = self.request("POST", "/api/theory", json.dumps({
            "source": 'package main {\n                class Box:Sort(2){const A:Type;value:A;}\n                class Contracts{TypeAlias N =Int;}\n                check Box:Sort(2);check Contracts.N:Type;\n                print(999);Int n=0;while(true){n=n+1;}\n            \n}',
        }), {"Content-Type": "application/json"})
        result = json.loads(body)
        self.assertEqual(status, 200, result)
        self.assertEqual([report["type"] for report in result["theory"]["reports"]], ["Sort(2)", "Sort(1)"])
        graph = {node["id"]: node for node in result["theory"]["nodes"]}
        for report in result["theory"]["reports"]:
            self.assertEqual(graph[report["annotation"]]["kind"], "Annotation")
            self.assertEqual(graph[report["typeNode"]]["kind"], "Sort")
        self.assertNotIn("output", result)

    def test_invalid_class_theory_and_anonymous_terms_publish_nothing(self):
        for source in (
            'package main {class Box:Type{const A:Type;}check Box:Type;\n}',
            'package main {class Box{value:Missing;}check Box:Type;\n}',
            'package main {class Box{TypeAlias N =Int;}check Box.N:Prop;\n}',
            'package main {class Box{}check Int->Int;\n}',
            'package main {check fun(x:Type)=>x;\n}',
        ):
            status, _, body = self.request("POST", "/api/theory", json.dumps({
                "source": source,
            }), {"Content-Type": "application/json"})
            result = json.loads(body)
            self.assertEqual(status, 400, result)
            self.assertNotIn("syntax", result)
            self.assertNotIn("theory", result)

    def test_theory_requests_do_not_share_declarations(self):
        for source, expected in (('package main {class Box{}check Box:Type;\n}', 200), ('package main {check Box:Type;\n}', 400)):
            status, _, body = self.request("POST", "/api/theory", json.dumps({
                "source": source,
            }), {"Content-Type": "application/json"})
            result = json.loads(body)
            self.assertEqual(status, expected, result)
            if expected == 400:
                self.assertIn("Unknown", result["error"]["message"])
                self.assertNotIn("theory", result)

    def test_theory_endpoint_accepts_filename_keyed_library_sources(self):
        status, _, body = self.request("POST", "/api/theory", json.dumps({
            "source": 'package main {class Box{}check Box:Type;\n}',
            "sources": {"other": 'package other {public class Other{}\n}'},
        }), {"Content-Type": "application/json"})
        result = json.loads(body)
        self.assertEqual(status, 200, result)
        self.assertEqual(set(result["fileGraphs"]), {"main.nod", "other"})
        self.assertEqual(set(result["packageGraphs"]), {"main", "other"})
        self.assertNotIn("output", result)

    def test_bad_json_and_invalid_request_shape(self):
        for body in ("{", "[]", '{"source":3}', '{"source":"","extra":1}', '{"other":""}'):
            status, _, data = self.request("POST", "/api/run", body, {"Content-Type": "application/json"})
            self.assertEqual(status, 400)
            self.assertIn("error", json.loads(data))

    def test_only_allowlisted_assets_are_served(self):
        for path in ("/language.py", "/../node/layer0.py", "/nod.md", "/unknown"):
            status, _, _ = self.request("GET", path)
            self.assertEqual(status, 404)

    def test_external_origins_and_hosts_are_rejected(self):
        for headers in (
            {"Origin": "https://example.com"},
            {"Host": "example.com"},
        ):
            status, _, _ = self.request("GET", "/", headers=headers)
            self.assertEqual(status, 403)
        status, _, _ = self.request("POST", "/api/run", '{"source":"package main{}"}', {
            "Content-Type": "application/json", "Origin": "https://example.com",
        })
        self.assertEqual(status, 403)

    def test_same_origin_is_accepted(self):
        status, _, _ = self.request("POST", "/api/run", '{"source":"package main{}"}', {
            "Content-Type": "application/json", "Origin": f"http://127.0.0.1:{self.port}",
        })
        self.assertEqual(status, 200)

    def test_wrong_content_type_and_oversized_body_are_rejected(self):
        status, _, _ = self.request("POST", "/api/run", "source", {"Content-Type": "text/plain"})
        self.assertEqual(status, 415)
        status, _, _ = self.request("POST", "/api/run", "", {
            "Content-Type": "application/json", "Content-Length": "150001",
        })
        self.assertEqual(status, 413)


if __name__ == "__main__":
    unittest.main()
