import copy
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from threading import Thread
import unittest
from unittest.mock import MagicMock, patch

from . import ai
from .catalog import (
    BY_NAME, KINDS, LITERAL_REQUIREMENTS, REQUIREMENTS, SCENE_CLIPS,
    context_rule_patterns, describe, describe_basic_rules as describe_rules, export, implication_rules,
)
from .corpus import compiled_rules
from .model import DemoError, answer, build, validate
from .sample import PROPOSAL, TEXT
from .article import example as article_example
from .server import Handler


class ModelTests(unittest.TestCase):
    def test_text_grammar_has_canonical_signatures_with_optional_literal_slots(self):
        lines = [line for line in describe_rules().splitlines() if line.startswith("Req_")]
        for line in lines:
            self.assertRegex(line, r"^Req_\w+\(x(?:, y)?(?:, \{v\})?\)$")
        self.assertCountEqual(
            lines,
            [f"{spec.name}({', '.join(('x', 'y')[:len(spec.inputs)])}"
             f"{', {v}' if spec.name in LITERAL_REQUIREMENTS else ''})" for spec in REQUIREMENTS],
        )

    def test_determines_signature_precedes_word_role_implications(self):
        text = describe_rules()
        declaration = text.index("\nReq_Determines(x, y)\n")
        for name, head_args in (
            ("Req_IsDeterminer", "x"),
            ("Req_IsNoun", "y"),
        ):
            derived = text.index(f"\n{name}(x)\n")
            self.assertLess(declaration, derived)
            matching = [pattern for pattern in context_rule_patterns()
                        if pattern == f"<! {name}({head_args})<=Req_Determines(x, y) !>"]
            self.assertEqual(len(matching), 1)
            self.assertLess(derived, text.index(matching[0]))

    def test_noun_signature_and_rules_close_the_grammar(self):
        signatures = [line for line in describe_rules().splitlines() if line.startswith("Req_")]
        self.assertEqual(signatures[-1], "Req_IsNoun(x)")
        rules = context_rule_patterns()
        expected_bodies = [
            "Req_IsProperNoun(x)", "Req_IsCommonNoun(x)", "Req_Determines(x, y)",
        ]
        for pattern, body in zip(rules[-3:], expected_bodies, strict=True):
            self.assertTrue(pattern.startswith("<! Req_IsNoun("))
            self.assertTrue(pattern.endswith(f"<={body} !>"))
        self.assertEqual(sum(pattern.startswith("<! Req_IsNoun(") for pattern in rules), 3)

    def test_context_patterns_preserve_every_registered_implication(self):
        atom = r"Req_\w+\([xy](?:, [xy])?\)"
        pattern_syntax = rf"<! {atom}<={atom} !>"
        patterns = context_rule_patterns()
        self.assertEqual(len(patterns), len(implication_rules()))
        self.assertEqual(len(patterns), len(set(patterns)))
        for pattern, (head, head_args, body, body_args) in zip(patterns, compiled_rules(), strict=True):
            self.assertRegex(pattern, f"^{pattern_syntax}$")
            bindings = dict(zip(body_args, ("x", "y")[:len(body_args)], strict=True))
            expected = [
                (head, ", ".join(bindings[arg] for arg in head_args)),
                (body, ", ".join(bindings[arg] for arg in body_args)),
            ]
            self.assertEqual(re.findall(r"(Req_\w+)\(([^()]+)\)", pattern), expected)
            head_names = expected[0][1].split(", ")
            premise_names = expected[1][1].split(", ")
            self.assertLessEqual(set(head_names), set(premise_names))
            self.assertEqual(len(head_names), len(set(head_names)))
            self.assertNotIn("g", head_names)
        self.assertNotIn("<-", describe_rules())
        self.assertNotIn("Program_", describe_rules())

    def test_listed_implications_are_anchored_ordered_and_kind_safe(self):
        lines = describe_rules().splitlines()
        signatures = {line.split("(")[0]: index for index, line in enumerate(lines)
                      if line.startswith("Req_")}
        rules = implication_rules()
        self.assertEqual(len(rules), len(set(rules)))
        for rule in rules:
            head, body = rule.split(" <- ")
            head_vars = set(re.search(r"\(([^()]+)\)$", head)[1].split(", "))
            premises = re.findall(r"Req_\w+\(([^()]+)\)", body)
            self.assertTrue(any(head_vars <= set(args.split(", ")) for args in premises), rule)
            head_name, head_args = re.fullmatch(r"(Req_\w+)\(([^()]+)\)", head).groups()
            self.assertEqual(len(head_args.split(", ")), len(BY_NAME[head_name].inputs), rule)
            premise_kinds: dict[str, set[str]] = {}
            for name, args in re.findall(r"(Req_\w+)\(([^()]+)\)", body):
                self.assertEqual(len(args.split(", ")), len(BY_NAME[name].inputs), rule)
                self.assertLess(signatures[name], signatures[head_name], rule)
                for arg, kinds in zip(args.split(", "), BY_NAME[name].kinds, strict=True):
                    premise_kinds.setdefault(arg, set(kinds)).intersection_update(kinds)
            self.assertTrue(all(premise_kinds.values()), f"Unmatchable premises: {rule}")
            for arg, kinds in zip(head_args.split(", "), BY_NAME[head_name].kinds, strict=True):
                self.assertLessEqual(premise_kinds[arg], set(kinds), rule)
        for kind in ("Cat", "Dog", "Sheep", "Fish", "Reptile", "Amphibian", "Insect"):
            self.assertIn(f"Req_IsAnimal(x) <- Req_Is{kind}(x)", rules)

    def test_animal_species_reach_animal_without_conflating_referents(self):
        parents = {}
        for parent, child in re.findall(r"^(Req_Is\w+)\(x\) <- (Req_Is\w+)\(x\)$",
                                       "\n".join(implication_rules()), re.M):
            parents.setdefault(child, set()).add(parent)

        def ancestors(name):
            seen = set()
            pending = list(parents.get(name, ()))
            while pending:
                parent = pending.pop()
                if parent not in seen:
                    seen.add(parent)
                    pending.extend(parents.get(parent, ()))
            return seen

        for spec in REQUIREMENTS:
            if spec.group in ("Animals", "More animals", "Animal species") and spec.name not in (
                "Req_IsAnimal", "Req_IsPet",
            ):
                self.assertIn("Req_IsAnimal", ancestors(spec.name), spec.name)
        self.assertIn("Req_IsFish", ancestors("Req_IsShark"))
        self.assertIn("Req_IsMammal", ancestors("Req_IsDolphin"))
        for name in ("Req_IsFishMeat", "Req_IsChickenMeat", "Req_IsFlock", "Req_IsPet"):
            self.assertNotIn("Req_IsAnimal", ancestors(name), name)

    def test_sheep_on_farm_clip_includes_the_farm_and_location_link(self):
        clip = SCENE_CLIPS[0]
        for statement in ("node x2;", "Req_IsSheep(x1);", "Req_IsFarm(x2);",
                          "Req_LocatedIn(x1, x2);"):
            self.assertIn(f"    {statement}\n", clip)

    def test_scene_clips_are_scoped_groundable_and_derive_only_from_present_facts(self):
        self.assertEqual(len(SCENE_CLIPS), 10)
        tags = set()
        for clip in SCENE_CLIPS:
            with self.subTest(clip=clip):
                self.assertTrue(clip.startswith("[\n") and clip.endswith("\n]"))
                ids = re.findall(r"^    node (\w+);$", clip, re.M)
                self.assertEqual(len(ids), len(set(ids)))
                self.assertTrue(1 <= len(ids) <= 4)
                tag, source = re.findall(r"^    // (.+)$", clip, re.M)
                self.assertNotIn(tag, tags)
                tags.add(tag)
                span = {"start": 0, "end": len(source), "quote": source}
                kinds = {symbol: set(KINDS) for symbol in ids}
                facts = []
                known = set()
                for line in clip.splitlines():
                    if not line.startswith("    Req_"):
                        continue
                    atoms = re.findall(r"(Req_\w+)\(([^()]+)\)", line)
                    for name, args in atoms:
                        symbols = args.split(", ")
                        self.assertEqual(len(symbols), len(BY_NAME[name].inputs))
                        for symbol, allowed in zip(symbols, BY_NAME[name].kinds, strict=True):
                            self.assertIn(symbol, kinds)
                            kinds[symbol].intersection_update(allowed)
                    name, args = atoms[0]
                    if " <- " in line:
                        head_vars = set(args.split(", "))
                        self.assertTrue(any(head_vars <= set(a.split(", ")) for _, a in atoms[1:]))
                        self.assertTrue(all(atom in known for atom in atoms[1:]), line)
                    else:
                        self.assertTrue(line.endswith(";"))
                        facts.append({"predicate": name, "arguments": args.split(", "),
                                      "polarity": "positive", "mode": "asserted", "evidence": span})
                    known.add((name, args))
                self.assertTrue(all(kinds.values()))
                proposal = {"entities": [
                    {"id": symbol, "label": symbol, "kind": next(kind for kind in KINDS if kind in kinds[symbol]),
                     "mentions": [span]} for symbol in ids
                ], "requirements": facts}
                self.assertTrue(build(source, proposal)["structuralAccepted"])

    def test_supplied_article_graph_is_grounded_and_not_a_model_response(self):
        result = article_example()
        self.assertEqual(len(result["proposal"]["entities"]), 56)
        self.assertEqual(len(result["proposal"]["requirements"]), 101)
        self.assertEqual(len(result["graph"]["nodes"]), 158)
        self.assertIn("not a configured-model", result["origin"])
        self.assertFalse(result["semanticVerified"])
        self.assertEqual(result["focus"], "arrival")
        self.assertTrue(all(fact["predicate"] in BY_NAME for fact in result["proposal"]["requirements"]))
        self.assertFalse(any(fact["predicate"] in ("Req_IsAnimal", "Req_IsCountryName")
                             for fact in result["proposal"]["requirements"]))
        for name in ("Req_IsNoun", "Req_IsPersonName", "Req_IsOrganizationName", "Req_Agent",
                     "Req_Destination", "Req_EventTime", "Req_Says"):
            self.assertTrue(any(fact["predicate"] == name for fact in result["proposal"]["requirements"]))

    def test_article_does_not_turn_unconfirmed_birth_or_quoted_claims_into_asserted_facts(self):
        result = article_example()
        proposal = result["proposal"]
        for query in ({"predicate": "Req_IsEvent", "arguments": ["birth"]},
                      {"predicate": "Req_Agent", "arguments": ["birth", "jenna"]},
                      {"predicate": "Req_Says", "arguments": ["purdy", "good"]}):
            response = answer(result["source"], proposal, query)
            self.assertEqual(response["answer"], "unknown")
            self.assertTrue(response["otherMentions"])
        self.assertEqual(answer(result["source"], proposal,
            {"predicate": "Req_Destination", "arguments": ["arrival", "new_jersey"]})["answer"], "yes")

    def test_404_distinct_documented_req_contracts_and_six_literal_permissions(self):
        self.assertEqual(len(REQUIREMENTS), 404)
        self.assertEqual(len(BY_NAME), 404)
        self.assertEqual(len({row.group for row in REQUIREMENTS}), 26)
        self.assertEqual(set(LITERAL_REQUIREMENTS), {"Req_IsNumber", "Req_IsName", "Req_IsCountry",
                                                   "Req_IsCity", "Req_IsDate", "Req_IsTime"})
        self.assertEqual(BY_NAME["Req_IsNoun"].kinds, (("word",),))
        self.assertEqual(BY_NAME["Req_IsAnimal"].kinds, (("animal",),))
        self.assertIn("Req_IsCountryName", BY_NAME)
        self.assertTrue(all(row.meaning and len(row.inputs) == len(row.kinds) for row in REQUIREMENTS))
        self.assertEqual(len(json.loads(json.dumps(export()))), 404)

    def test_snapshot_contains_exactly_entities_facts_and_root(self):
        result = build(TEXT, PROPOSAL)
        self.assertFalse(result["semanticVerified"])
        self.assertEqual(result["origin"], "AI proposal")
        nodes = result["graph"]["nodes"]
        self.assertEqual(len(nodes), len(PROPOSAL["entities"]) + len(PROPOSAL["requirements"]) + 1)
        self.assertEqual(result["graph"]["edges"], sum(len(row["outputs"]) for row in nodes))
        for row in nodes:
            self.assertTrue(all(target < row["id"] for target in row["outputs"]))
        self.assertEqual(result["graph"]["fingerprint"], build(TEXT, PROPOSAL)["graph"]["fingerprint"])
        self.assertIn("not executable", result["xText"])

    def test_question_yes_no_unknown_and_explicit_evidence(self):
        for query, expected in (
            ({"predicate": "Req_IsCat", "arguments": ["milo"]}, "yes"),
            ({"predicate": "Req_Owns", "arguments": ["alice", "milo"]}, "no"),
            ({"predicate": "Req_IsDog", "arguments": ["milo"]}, "unknown"),
        ):
            result = answer(TEXT, PROPOSAL, query)
            self.assertEqual(result["answer"], expected)
            self.assertEqual(bool(result["evidence"]), expected != "unknown")

    def test_attributed_uncertain_and_conditional_are_not_asserted(self):
        for mode in ("attributed", "uncertain", "conditional"):
            proposal = copy.deepcopy(PROPOSAL)
            proposal["requirements"][4]["mode"] = mode
            result = answer(TEXT, proposal, {"predicate": "Req_IsCat", "arguments": ["milo"]})
            self.assertEqual(result["answer"], "unknown")
            self.assertEqual(len(result["otherMentions"]), 1)

    def test_conflicting_polarities_are_explicit(self):
        proposal = copy.deepcopy(PROPOSAL)
        proposal["requirements"].append({**proposal["requirements"][4], "polarity": "negative"})
        result = answer(TEXT, proposal, {"predicate": "Req_IsCat", "arguments": ["milo"]})
        self.assertEqual(result["answer"], "conflict")
        self.assertEqual(len(result["evidence"]), 2)

    def test_role_errors_unknown_relations_missing_refs_and_duplicate_facts_reject(self):
        mutations = [
            lambda p: p["requirements"][0].update(predicate="Req_Hidden"),
            lambda p: p["requirements"][0].update(arguments=["missing"]),
            lambda p: p["requirements"][0].update(arguments=["alice", "milo"]),
            lambda p: p["requirements"][4].update(arguments=["alice"]),
            lambda p: p["requirements"][0].update(mode="world_truth"),
            lambda p: p["requirements"][0].update(polarity="maybe"),
            lambda p: p["entities"].append(copy.deepcopy(p["entities"][0])),
            lambda p: p["requirements"].append(copy.deepcopy(p["requirements"][0])),
        ]
        for mutation in mutations:
            proposal = copy.deepcopy(PROPOSAL)
            mutation(proposal)
            with self.subTest(mutation=mutation), self.assertRaises(DemoError):
                build(TEXT, proposal)

    def test_grounding_rejects_wrong_offsets_quotes_empty_spans_and_extra_fields(self):
        for bad in ({"start": 0, "end": 5, "quote": "Milo!"},
                    {"start": True, "end": 5, "quote": "Alice"},
                    {"start": 0, "end": 0, "quote": ""},
                    {"start": -1, "end": 5, "quote": "Alice"}):
            proposal = copy.deepcopy(PROPOSAL)
            proposal["requirements"][0]["evidence"] = bad
            with self.subTest(bad=bad), self.assertRaises(DemoError):
                validate(TEXT, proposal)
        proposal = copy.deepcopy(PROPOSAL)
        proposal["entities"][0]["secret"] = "extra"
        with self.assertRaises(DemoError):
            validate(TEXT, proposal)

    def test_unicode_source_offsets_are_code_points(self):
        text = "😀 cat"
        proposal = {"entities": [{"id": "cat", "label": "cat", "kind": "word",
                                 "mentions": [{"start": 2, "end": 5, "quote": "cat"}]}],
                    "requirements": []}
        self.assertTrue(build(text, proposal)["structuralAccepted"])

    def test_duplicate_logical_arguments_share_physical_slot(self):
        proposal = copy.deepcopy(PROPOSAL)
        proposal["requirements"] = [{"predicate": "Req_SameEntityAs", "arguments": ["alice", "alice"],
                                    "mode": "asserted", "polarity": "positive",
                                    "evidence": PROPOSAL["requirements"][0]["evidence"]}]
        node = build(TEXT, proposal)["graph"]["nodes"][-1]
        self.assertEqual(node["argumentSlots"], [0, 0])
        self.assertEqual(len(node["outputs"]), 1)

    def test_empty_source_and_graph_limits_are_errors(self):
        for source in ("", " " * 3, "a" * 6001, None):
            with self.subTest(source=type(source)), self.assertRaises(DemoError):
                build(source, PROPOSAL)
        for key, value in (("entities", []), ("entities", [{}] * 151), ("requirements", [{}] * 401)):
            proposal = copy.deepcopy(PROPOSAL)
            proposal[key] = value
            with self.assertRaises(DemoError):
                build(TEXT, proposal)

    def test_invalid_question_plans_are_errors_not_false_answers(self):
        for query in ({}, {"predicate": "Req_Owns", "arguments": ["alice"]},
                      {"predicate": "Req_IsAnimal", "arguments": ["alice"]},
                      {"predicate": "Req_IsDog", "arguments": ["missing"]}):
            with self.subTest(query=query), self.assertRaises(DemoError):
                answer(TEXT, PROPOSAL, query)

    def test_export_is_detached_and_input_not_mutated(self):
        original = copy.deepcopy(PROPOSAL)
        result = build(TEXT, PROPOSAL)
        result["proposal"]["entities"][0]["mentions"].clear()
        self.assertEqual(PROPOSAL, original)


class LocalAIHandler(BaseHTTPRequestHandler):
    response = PROPOSAL
    finish_reason = "stop"
    requests = []
    redirect = False

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"data": [{"id": "fixture-model"}]}).encode())

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).requests.append(data)
        if type(self).redirect:
            self.send_response(302)
            self.send_header("Location", "https://example.com/forbidden")
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"choices": [{"finish_reason": type(self).finish_reason,
            "message": {"content": json.dumps(type(self).response)}}]}).encode())


class QuietHandler(Handler):
    def log_message(self, *args):
        pass


class TransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ai_server = ThreadingHTTPServer(("127.0.0.1", 0), LocalAIHandler)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        cls.threads = [Thread(target=server.serve_forever, daemon=True) for server in (cls.ai_server, cls.server)]
        for thread in cls.threads:
            thread.start()
        cls.endpoint = f"http://127.0.0.1:{cls.ai_server.server_port}/v1"

    @classmethod
    def tearDownClass(cls):
        for server in (cls.ai_server, cls.server):
            server.shutdown()
            server.server_close()
        for thread in cls.threads:
            thread.join(timeout=5)

    def setUp(self):
        LocalAIHandler.requests = []
        LocalAIHandler.response = PROPOSAL
        LocalAIHandler.finish_reason = "stop"
        LocalAIHandler.redirect = False

    def request(self, path, payload=None, host=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        try:
            headers = {"Content-Type": "application/json"}
            if host is not None:
                headers["Host"] = host
            conn.request("GET" if payload is None else "POST", path,
                         body=None if payload is None else json.dumps(payload), headers=headers)
            response = conn.getresponse()
            raw = response.read()
            return response.status, raw
        finally:
            conn.close()

    def test_catalog_and_viewer_assets_are_served(self):
        code, raw = self.request("/api/catalog")
        self.assertEqual(code, 200)
        self.assertEqual(len(json.loads(raw)["requirements"]), 404)
        for path in ("/", "/app.js", "/style.css", "/grammar_graph.js"):
            self.assertEqual(self.request(path)[0], 200)
        self.assertEqual(self.request("/../nod/runtime.py")[0], 404)
        self.assertEqual(self.request("/", host="evil.example")[0], 403)

    def test_text_grammar_download_matches_catalog_description(self):
        code, raw = self.request("/grammar.txt")
        self.assertEqual(code, 200)
        self.assertEqual(raw.decode(), describe())
        code, raw = self.request("/api/catalog")
        self.assertEqual(json.loads(raw)["grammarDescription"], describe())

    def test_article_graph_load_does_not_contact_any_ai_endpoint(self):
        with patch("english_graph.ai.request") as network:
            code, raw = self.request("/api/article")
        self.assertEqual(code, 200)
        network.assert_not_called()
        result = json.loads(raw)
        self.assertEqual(len(result["graph"]["nodes"]), 158)
        self.assertEqual(result["focus"], "arrival")

    def test_local_model_discovery_and_real_transport_build(self):
        with patch.dict("os.environ", {"http_proxy": "http://127.0.0.1:1"}):
            self.assertEqual(ai.models(self.endpoint), ["fixture-model"])
            code, raw = self.request("/api/extract",
                {"source": TEXT, "endpoint": self.endpoint, "model": "fixture-model"})
        self.assertEqual(code, 200, raw)
        result = json.loads(raw)
        self.assertEqual(result["origin"], "Local AI: fixture-model")
        self.assertTrue(result["structuralAccepted"])
        self.assertFalse(result["semanticVerified"])
        content = json.loads(LocalAIHandler.requests[0]["messages"][1]["content"])
        self.assertEqual(content["text"], TEXT)
        self.assertEqual(len(content["catalog"]), 404)
        self.assertEqual(set(content), {"text", "catalog"})

    def test_nonlocal_endpoints_credentials_queries_and_redirects_are_rejected(self):
        for endpoint in ("https://api.openai.com/v1", "http://192.168.1.1:1234/v1",
                         "http://localhost:1234/v1", "http://127.0.0.1:1234/admin",
                         "http://user:secret@127.0.0.1:1234/v1", "http://127.0.0.1:1234/v1?x=1",
                         "http://127.0.0.1/v1", "http://[::]:1234/v1"):
            with self.subTest(endpoint=endpoint), self.assertRaises(DemoError):
                ai.endpoint_url(endpoint, "models")
        LocalAIHandler.redirect = True
        with self.assertRaisesRegex(DemoError, "redirect"):
            ai.extract(self.endpoint, "fixture-model", TEXT)

    def test_bad_model_output_has_no_success_shaped_fallback(self):
        LocalAIHandler.response = {"entities": [], "requirements": []}
        code, raw = self.request("/api/extract",
            {"source": TEXT, "endpoint": self.endpoint, "model": "fixture-model"})
        self.assertEqual(code, 400)
        self.assertNotIn("graph", json.loads(raw))
        LocalAIHandler.response = PROPOSAL
        LocalAIHandler.finish_reason = "length"
        with self.assertRaisesRegex(DemoError, "truncated"):
            ai.extract(self.endpoint, "fixture-model", TEXT)

    def test_manual_build_and_exact_question_need_no_model(self):
        code, raw = self.request("/api/build", {"source": TEXT, "proposal": PROPOSAL})
        self.assertEqual(code, 200, raw)
        self.assertEqual(json.loads(raw)["origin"], "Manually supplied proposal")
        code, raw = self.request("/api/ask", {"source": TEXT, "proposal": PROPOSAL,
            "query": {"predicate": "Req_Owns", "arguments": ["alice", "milo"]},
            "question": "", "endpoint": "", "model": ""})
        self.assertEqual(code, 200, raw)
        self.assertEqual(json.loads(raw)["answer"], "no")
        self.assertEqual(LocalAIHandler.requests, [])

    def test_question_ai_only_selects_plan_and_fixed_code_answers(self):
        LocalAIHandler.response = {"predicate": "Req_IsCat", "arguments": ["milo"]}
        code, raw = self.request("/api/ask", {"source": TEXT, "proposal": PROPOSAL, "query": None,
            "question": "Is Milo a cat?", "endpoint": self.endpoint, "model": "fixture-model"})
        self.assertEqual(code, 200, raw)
        self.assertEqual(json.loads(raw)["answer"], "yes")
        LocalAIHandler.response = {"error": "Requires two hops"}
        code, raw = self.request("/api/ask", {"source": TEXT, "proposal": PROPOSAL, "query": None,
            "question": "Complex question", "endpoint": self.endpoint, "model": "fixture-model"})
        self.assertEqual(code, 400)
        self.assertNotIn("answer", json.loads(raw))

    def test_invalid_inputs_are_logged_and_explicit(self):
        with self.assertLogs("english_graph.server", level="WARNING"):
            code, raw = self.request("/api/build", {"source": TEXT})
        self.assertEqual(code, 400)
        self.assertIn("error", json.loads(raw))

    def test_literal_whitelist_over_http(self):
        from .test_literals import proposal
        code, raw = self.request("/api/build", {"source": "x", "proposal": proposal("Req_IsName", "Jack")})
        self.assertEqual(code, 200, raw)
        self.assertEqual(json.loads(raw)["proposal"]["entities"][0]["value"], "Jack")
        code, raw = self.request("/api/build", {"source": "x", "proposal": proposal("Req_IsNumber", "Jack")})
        self.assertEqual(code, 400)
        self.assertIn("Req_IsNumber", json.loads(raw)["error"])

    def test_remote_mode_requires_consent_and_exact_openai_endpoint(self):
        for consent in (False, "yes", 1):
            with self.subTest(consent=consent), patch("english_graph.ai.models") as model_call:
                code, raw = self.request("/api/models", {"endpoint": ai.OPENAI_ENDPOINT,
                    "mode": "openai", "remoteConsent": consent})
                self.assertEqual(code, 400)
                model_call.assert_not_called()
        for endpoint in ("http://api.openai.com/v1", "https://evil.example/v1",
                         "https://api.openai.com.evil.example/v1",
                         "https://api.openai.com/v1?key=secret", self.endpoint):
            with self.subTest(endpoint=endpoint), self.assertRaises(DemoError):
                ai.endpoint_url(endpoint, "models", mode="openai")
        with self.assertRaises(DemoError):
            ai.endpoint_url(ai.OPENAI_ENDPOINT, "models", mode="unknown")

    def test_missing_api_key_is_explicit_and_no_network_request_occurs(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": ""}), patch("english_graph.ai.build_opener") as opener:
            with self.assertRaisesRegex(DemoError, "not configured"):
                ai.models(ai.OPENAI_ENDPOINT, mode="openai")
            opener.assert_not_called()

    def test_remote_authorization_stays_in_backend_and_is_not_a_model_input(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(PROPOSAL)}}]
        }).encode()
        opener = MagicMock()
        opener.open.return_value = response
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-placeholder-not-a-real-key"}), \
             patch("english_graph.ai.build_opener", return_value=opener):
            code, raw = self.request("/api/extract", {"source": TEXT, "endpoint": ai.OPENAI_ENDPOINT,
                "model": "test-model-id", "mode": "openai", "remoteConsent": True})
        self.assertEqual(code, 200, raw)
        result = json.loads(raw)
        self.assertEqual(result["origin"], "OpenAI: test-model-id")
        req = opener.open.call_args.args[0]
        self.assertEqual(req.full_url, "https://api.openai.com/v1/chat/completions")
        self.assertEqual(req.get_header("Authorization"), "Bearer test-placeholder-not-a-real-key")
        payload = json.loads(req.data)
        self.assertEqual(payload["max_completion_tokens"], 6000)
        self.assertNotIn("temperature", payload)
        self.assertNotIn("max_tokens", payload)
        self.assertNotIn("test-placeholder-not-a-real-key", req.data.decode())
        self.assertNotIn("test-placeholder-not-a-real-key", raw.decode())
        self.assertEqual(set(json.loads(payload["messages"][1]["content"])), {"text", "catalog"})

    def test_catalog_exposes_only_key_presence(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-placeholder-not-a-real-key"}):
            code, raw = self.request("/api/catalog")
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(raw)["openaiKeyConfigured"])
        self.assertNotIn("test-placeholder-not-a-real-key", raw.decode())


if __name__ == "__main__":
    unittest.main()
