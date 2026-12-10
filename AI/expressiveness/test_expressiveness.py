import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from nod.language import LanguageError

from AI.nod_lan.meta_rules import compile_rule
from AI.nod_lan.semantic_graph import Signature, parse_rel as read_rel

from .corpus import ROOT, examples, final_target, load_example, load_schema, relation_names, roles, validate_payloads


def quantifier_model(graph, students, books, readings):
    """Finite countermodel for only the two supplied quantified formulas."""
    domains = {"Human_Student": set(students), "Human_Book": set(books)}

    def referent(identity, environment):
        target = final_target(graph, identity)
        if target not in environment:
            raise AssertionError(f"Unbound logical variable {target}")
        return environment[target]

    def evaluate(identity, environment):
        names = relation_names(graph, identity)
        for relation, combine in (("Human_Every", all), ("Human_Some", any)):
            if relation in names:
                scope = roles(graph, relation, identity)
                values = domains["Human_Student"] | domains["Human_Book"]
                outcomes = []
                for candidate in values:
                    nested = {**environment, scope["variable"]: candidate}
                    if evaluate(scope["restriction"], nested):
                        outcomes.append(evaluate(scope["body"], nested))
                return combine(outcomes)
        if "Human_Reads" in names:
            event = roles(graph, "Human_Reads", identity)
            return (referent(event["reader"], environment), referent(event["book"], environment)) in readings
        members = graph.members.get(identity, [])
        if len(members) != 1:
            raise AssertionError("This test evaluator expects exactly one local formula per body/restriction")
        child = members[0]
        child_names = relation_names(graph, child)
        for predicate, domain in domains.items():
            if predicate in child_names:
                return referent(child, environment) in domain
        return evaluate(child, environment)

    if len(graph.members["global"]) != 1:
        raise AssertionError("Expected one quantified root")
    return evaluate(graph.members["global"][0], {})


def parse_rel(text, *, schema=None, notation="u+"):
    worlds = tuple(dict.fromkeys(name.split("_", 1)[0] for name in (schema or {})))
    prefix = "".join("import " + name + ";\n" for name in worlds)
    return read_rel(prefix + text, schema=schema, notation=notation)


class CompositionTests(unittest.TestCase):
    def test_every_example_has_identical_annotated_expanded_and_explicit_graphs(self):
        self.assertEqual(len(examples()), 15)
        for domain, path in examples():
            with self.subTest(domain=domain, example=path.name):
                graph = load_example(domain, path.name)
                schema = load_schema(domain)
                rebuilt = (
                    parse_rel(graph.render(), schema=schema),
                    parse_rel(graph.render(annotated=False), schema=schema),
                    parse_rel(graph.explicit_u(), notation="u", schema=schema),
                )
                for other in rebuilt:
                    self.assertEqual(graph.entities, other.entities)
                    self.assertEqual(graph.members, other.members)
                    self.assertEqual(set(graph.relations), set(other.relations))
                    self.assertEqual(graph.snapshot(), other.snapshot())

    def test_all_physical_slots_are_distinct_backward_and_roles_are_direct(self):
        for domain, path in examples():
            with self.subTest(domain=domain, example=path.name):
                graph = load_example(domain, path.name)
                diagram = graph.diagram()
                nodes = {node["id"]: node for node in diagram["nodes"]}
                for node in nodes.values():
                    self.assertEqual(len(set(node["outputs"])), len(node["outputs"]))
                    self.assertEqual(len(node["outputs"]), len(node["outputRoles"]))
                    for target in node["outputs"]:
                        self.assertLess(nodes[target]["position"], node["position"])
                for application in graph.relations:
                    if len(application.arguments) > 1:
                        group, *participants = application.arguments
                        self.assertTrue(graph.entities[group].context)
                        self.assertTrue(all(graph.entities[node].parent == group for node in participants))

    def test_corpus_uses_current_syntax_not_the_proposed_at_syntax_or_embedded_source(self):
        for domain, path in examples():
            with self.subTest(domain=domain, example=path.name):
                source = path.read_text()
                self.assertNotIn("@Test_", source)
                self.assertNotIn("Req_", source)
                graph = load_example(domain, path.name)
                self.assertFalse(any("SourceCode" in item.name or "ProgramText" in item.name for item in graph.relations))

    def test_ref_identity_and_context_kinds_survive_serialization(self):
        graph = load_example("human", "reflexive.rel")
        role = roles(graph, "Human_Sees", "global.sees_herself")
        self.assertNotEqual(role["observer"], role["target"])
        self.assertEqual(final_target(graph, role["observer"]), final_target(graph, role["target"]))
        self.assertEqual(final_target(graph, role["target"]), "global.Alice")


class SemanticDistinctionTests(unittest.TestCase):
    """These verify represented distinctions, NOT execution of these domains."""

    def test_js_closure_captures_the_same_mutable_cell_for_both_invocations(self):
        graph = load_example("javascript", "closure.rel")
        closure = roles(graph, "JavaScript_Closure", "global.next")
        capture = graph.members[closure["captures"]][0]
        self.assertEqual(final_target(graph, capture), "global.count")
        increment = roles(graph, "JavaScript_Increment", "global.next.body.increment")
        self.assertEqual(final_target(graph, increment["location"]), "global.count")
        self.assertEqual(graph.members["global.program"], ["global.program.first", "global.program.second"])
        for call in graph.members["global.program"]:
            self.assertEqual(final_target(graph, roles(graph, "JavaScript_Invoke", call)["callee"]), "global.next")

    def test_js_cyclic_heap_and_self_relationship_are_not_physical_cycles(self):
        graph = load_example("javascript", "heap_cycle.rel")
        expected = {"a_to_b": ("global.a", "global.b"), "b_to_a": ("global.b", "global.a"),
                    "a_to_self": ("global.a", "global.a")}
        for name, pair in expected.items():
            members = roles(graph, "JavaScript_DefineProperty", "global.program." + name)
            self.assertEqual((final_target(graph, members["object"]), final_target(graph, members["value"])), pair)
            self.assertNotEqual(members["object"], members["value"])
        graph.snapshot()

    def test_js_method_receiver_and_getter_argument_are_separately_connected(self):
        graph = load_example("javascript", "property_order.rel")
        call = roles(graph, "JavaScript_InvokeMethod", "global.program.call")
        self.assertEqual(final_target(graph, call["receiver"]), "global.obj")
        argument = graph.members[call["args"]][0]
        read = roles(graph, "JavaScript_ReadProperty", argument)
        self.assertEqual(final_target(graph, read["object"]), "global.obj")
        prototype = roles(graph, "JavaScript_Prototype", "global.program.prototype")
        self.assertEqual(final_target(graph, prototype["prototype"]), "global.proto")
        self.assertNotEqual(final_target(graph, prototype["prototype"]), final_target(graph, call["receiver"]))

    def test_async_graph_preserves_suspension_and_finally_not_an_invented_schedule(self):
        graph = load_example("javascript", "async_finally.rel")
        region = roles(graph, "JavaScript_TryFinally", "global.work.body.region")
        self.assertEqual(graph.members[region["body"]], [
            "global.work.body.region.body.before", "global.work.body.region.body.pause",
            "global.work.body.region.body.after",
        ])
        self.assertIn("JavaScript_Await", relation_names(graph, "global.work.body.region.body.pause"))
        self.assertEqual(graph.members[region["cleanup"]], ["global.work.body.region.cleanup.finish"])
        self.assertEqual(graph.members["global.program"], ["global.program.start", "global.program.sync", "global.program.queue"])

    def test_js_missing_property_undefined_and_null_are_not_collapsed(self):
        graph = load_example("javascript", "missing_values.rel")
        self.assertIn("JavaScript_Undefined", relation_names(graph, "global.undefined_value"))
        self.assertIn("JavaScript_Null", relation_names(graph, "global.null_value"))
        keys = set()
        for item in graph.relations:
            if item.name == "JavaScript_DefineProperty":
                key = roles(graph, item.name, item.arguments[0])["key"]
                keys.update(rel.payload for rel in graph.relations if rel.arguments == (key,))
        self.assertEqual(keys, {"present", "nullable"})

    def test_cpp_alias_pointer_and_const_view_refer_to_one_storage_identity(self):
        graph = load_example("cpp", "aliasing.rel")
        for name, relation, role in (("alias", "Cpp_LValueReference", "referent"),
                                     ("pointer", "Cpp_Pointer", "pointee"),
                                     ("readOnly", "Cpp_ConstView", "referent")):
            member = roles(graph, relation, "global." + name)[role]
            self.assertEqual(final_target(graph, member), "global.x")
        self.assertEqual(graph.members["global.program"][:2],
                         ["global.program.through_alias", "global.program.through_pointer"])

    def test_cpp_exception_contains_dynamic_destructor_contract_not_explicit_cleanup_trace(self):
        graph = load_example("cpp", "raii_exception.rel")
        region = roles(graph, "Cpp_Try", "global.program.region")
        self.assertEqual(graph.members[region["body"]], ["global.program.region.body.a", "global.program.region.body.b",
                                                       "global.program.region.body.error"])
        for local in ("a", "b"):
            member = roles(graph, "Cpp_Automatic", region["body"] + "." + local)["destructor"]
            self.assertEqual(final_target(graph, member), "global.destroy")
        self.assertFalse(any(item.name == "Cpp_Store" for item in graph.relations))

    def test_cpp_type_parameters_and_overload_selections_remain_different_meanings(self):
        graph = load_example("cpp", "templates_overloads.rel")
        template = roles(graph, "Cpp_Template", "global.identity")
        parameter = graph.members[template["params"]][0]
        reference = roles(graph, "Cpp_Parameter", "global.identity.body.param")["type"]
        self.assertEqual(final_target(graph, reference), parameter)
        int_case = roles(graph, "Cpp_SelectOverload", "global.choose_int")
        double_case = roles(graph, "Cpp_SelectOverload", "global.choose_double")
        self.assertEqual(final_target(graph, int_case["overloads"]), final_target(graph, double_case["overloads"]))
        self.assertNotEqual(final_target(graph, int_case["argType"]), final_target(graph, double_case["argType"]))

    def test_cpp_repeated_base_type_does_not_merge_distinct_subobjects(self):
        graph = load_example("cpp", "base_subobjects.rel")
        left, right = (roles(graph, "Cpp_BaseInstance", "global." + name) for name in ("left_B", "right_B"))
        self.assertEqual(final_target(graph, left["type"]), final_target(graph, right["type"]))
        self.assertEqual(final_target(graph, left["mostDerived"]), final_target(graph, right["mostDerived"]))
        left_dispatch, right_dispatch = (
            roles(graph, "Cpp_FinalOverrider", "global." + name) for name in ("left_dispatch", "right_dispatch")
        )
        self.assertNotEqual(final_target(graph, left_dispatch["subobject"]), final_target(graph, right_dispatch["subobject"]))
        self.assertNotEqual(final_target(graph, left_dispatch["method"]), final_target(graph, right_dispatch["method"]))

    def test_belief_assertion_does_not_assert_its_negative_embedded_content(self):
        graph = load_example("human", "belief_negative.rel")
        self.assertIn("Human_Asserted", relation_names(graph, "global.belief"))
        content = roles(graph, "Human_Believes", "global.belief")["content"]
        self.assertIn("Human_Negative", relation_names(graph, content))
        self.assertNotIn("Human_Asserted", relation_names(graph, content))
        self.assertNotIn("Human_Asserted", relation_names(graph, content + ".giving"))
        self.assertFalse(any(item.name == "Human_Negative" and item.arguments == ("global.Bob",) for item in graph.relations))

    def test_quantifier_scope_and_witness_dependency_are_explicitly_different(self):
        every_some = load_example("human", "every_some.rel")
        some_every = load_example("human", "some_every.rel")
        self.assertIn("Human_Every", relation_names(every_some, "global.every_student"))
        self.assertIn("Human_Some", relation_names(every_some, "global.every_student.body.a_book"))
        self.assertIn("Human_Some", relation_names(some_every, "global.a_book"))
        self.assertIn("Human_Every", relation_names(some_every, "global.a_book.body.every_student"))
        for graph, event, reader, book in (
            (every_some, "global.every_student.body.a_book.body.reading",
             "global.every_student.x", "global.every_student.body.a_book.y"),
            (some_every, "global.a_book.body.every_student.body.reading",
             "global.a_book.body.every_student.x", "global.a_book.y"),
        ):
            arguments = roles(graph, "Human_Reads", event)
            self.assertEqual(final_target(graph, arguments["reader"]), reader)
            self.assertEqual(final_target(graph, arguments["book"]), book)

    def test_quantified_readings_have_different_truth_in_a_verified_countermodel(self):
        every_some = load_example("human", "every_some.rel")
        some_every = load_example("human", "some_every.rel")
        students, books = {"Alice", "Bob"}, {"book1", "book2"}
        different_books = {("Alice", "book1"), ("Bob", "book2")}
        self.assertTrue(quantifier_model(every_some, students, books, different_books))
        self.assertFalse(quantifier_model(some_every, students, books, different_books))
        shared_book = {("Alice", "book1"), ("Bob", "book1")}
        self.assertTrue(quantifier_model(every_some, students, books, shared_book))
        self.assertTrue(quantifier_model(some_every, students, books, shared_book))
        self.assertTrue(quantifier_model(every_some, set(), set(), set()))
        self.assertFalse(quantifier_model(some_every, set(), set(), set()))

    def test_narrative_order_is_not_temporal_order(self):
        graph = load_example("human", "temporal_narrative.rel")
        self.assertEqual(graph.members["global.narrative"], ["global.narrative.arrival", "global.narrative.departure"])
        temporal = roles(graph, "Human_Before", "global.event_time")
        self.assertEqual(final_target(graph, temporal["earlier"]), "global.narrative.departure")
        self.assertEqual(final_target(graph, temporal["later"]), "global.narrative.arrival")

    def test_ambiguity_is_not_an_asserted_conjunction_or_unjustified_ownership(self):
        graph = load_example("human", "attachment_ambiguity.rel")
        self.assertIn("Human_Unresolved", relation_names(graph, "global.ambiguity"))
        choices = roles(graph, "Human_Alternatives", "global.ambiguity")["choices"]
        self.assertEqual(graph.entities[choices].kind, "context")
        self.assertEqual(len(graph.members[choices]), 2)
        names = {item.name for item in graph.relations}
        self.assertNotIn("Human_Asserted", names)
        self.assertNotIn("Human_Carries", names)
        self.assertNotIn("Human_Owns", names)


class LimitationProbes(unittest.TestCase):
    def test_direct_ref_cycle_is_rejected_but_reified_heap_cycle_is_representable(self):
        with self.assertRaisesRegex(LanguageError, "forward"):
            parse_rel("global{a{ref(global.b) next;}b{ref(global.a) next;}}", schema=load_schema("javascript"))
        load_example("javascript", "heap_cycle.rel").snapshot()

    def test_cross_context_argument_requires_local_ref(self):
        custom = {"Test_Pair": Signature("Test_Pair", ("pair", "left", "right"))}
        with self.assertRaisesRegex(LanguageError, "direct member"):
            parse_rel("global{node a;pair{node b;}Test_Pair(pair,a,global.pair.b);}", schema=custom)
        graph = parse_rel("global{node a;pair@Test_Pair{ref(global.a) left@Test_Pair.left;node b@Test_Pair.right;}}", schema=custom)
        graph.snapshot()

    def test_same_relation_with_multiple_tuples_needs_explicit_calls_not_repeated_header(self):
        custom = {"Test_Edge": Signature("Test_Edge", ("group", "source", "target"))}
        graph = parse_rel("""global{g{node a;node b;node c;}
Test_Edge(g,global.g.a,global.g.b);Test_Edge(g,global.g.b,global.g.c);}""", schema=custom)
        self.assertEqual(len(graph.relations), 2)
        with self.assertRaisesRegex(LanguageError, "duplicate"):
            parse_rel("""global{g@Test_Edge@Test_Edge{
node a@Test_Edge.source;node b@Test_Edge.target@Test_Edge.source;node c@Test_Edge.target;}}""", schema=custom)

    def test_connected_transitive_join_is_outside_the_simple_decoration_fragment(self):
        custom = {"Test_Edge": Signature("Test_Edge", ("group", "source", "target"))}
        with self.assertRaisesRegex(LanguageError, "connecting"):
            compile_rule("<! Test_Edge(g,a,c)<=Test_Edge(g,a,b) && Test_Edge(g,b,c) !>", custom)

    def test_absence_does_not_infer_negative_or_unknown_as_false(self):
        graph = load_example("human", "reflexive.rel")
        self.assertNotIn("Human_Negative", {item.name for item in graph.relations})
        with self.assertRaises(LanguageError):
            compile_rule("<! Human_Negative(x)<=!Human_Asserted(x) !>", load_schema("human"))

    def test_subsequence_patterns_cannot_establish_adjacency(self):
        custom = {name: Signature(name, ("entity",)) for name in ("Test_A", "Test_B", "Test_Match")}
        rule = compile_rule("<! g{Test_Match(s);}<=g{s[node a@Test_A;node b@Test_B;]} !>", custom)
        graph = parse_rel("global{s[node a@Test_A;node gap;node b@Test_B;]}", schema=custom)
        graph.decorate((rule,))
        self.assertTrue(any(item.name == "Test_Match" for item in graph.relations))

    def test_ref_facts_do_not_inherit_the_referents_classification(self):
        custom = {name: Signature(name, ("entity",)) for name in ("Test_Person", "Test_Actor")}
        graph = parse_rel("global{node Alice@Test_Person;s{ref(global.Alice) local;}}", schema=custom)
        rule = compile_rule("<! Test_Actor(x)<=Test_Person(x) !>", custom)
        graph.decorate((rule,))
        self.assertTrue(any(item.name == "Test_Actor" and item.arguments == ("global.Alice",) for item in graph.relations))
        self.assertFalse(any(item.name == "Test_Actor" and item.arguments == ("global.s.local",) for item in graph.relations))

    def test_relationship_application_is_not_an_addressable_claim(self):
        custom = {"Test_Pair": Signature("Test_Pair", ("pair", "left", "right"))}
        with self.assertRaises(LanguageError):
            parse_rel("global{p@Test_Pair{node a@Test_Pair.left;node b@Test_Pair.right;}ref@Test_Pair evidence;}", schema=custom)
        # A domain can instead name the containing proposition/relationship.
        graph = parse_rel("global{p@Test_Pair{node a@Test_Pair.left;node b@Test_Pair.right;}ref(p) evidence;}", schema=custom)
        self.assertEqual(final_target(graph, "global.evidence"), "global.p")

    def test_claim_about_one_of_several_shared_relations_needs_its_own_scope(self):
        custom = {
            "Test_Family": Signature("Test_Family", ("family", "father", "mother", "child")),
            "Test_Couple": Signature("Test_Couple", ("couple", "husband", "wife")),
            "Test_Negative": Signature("Test_Negative", ("claim",)),
        }
        source = """global{
family@Test_Family{node dad@Test_Family.father;node mum@Test_Family.mother;node kid@Test_Family.child;}
couple_claim@Test_Couple@Test_Negative{
ref(global.family.dad) husband@Test_Couple.husband;
ref(global.family.mum) wife@Test_Couple.wife;
}
}"""
        graph = parse_rel(source, schema=custom)
        self.assertIn("Test_Negative", relation_names(graph, "global.couple_claim"))
        self.assertNotIn("Test_Negative", relation_names(graph, "global.family"))
        self.assertIn("Test_Family", relation_names(graph, "global.family"))
        self.assertEqual(final_target(graph, roles(graph, "Test_Couple", "global.couple_claim")["husband"]),
                         "global.family.dad")

    def test_payload_requirements_belong_to_domain_contracts_not_meta_val_prefix(self):
        graph = parse_rel("global{node unknown;JavaScript_Number(unknown);}", schema=load_schema("javascript"))
        with self.assertRaisesRegex(LanguageError, "payload"):
            validate_payloads(graph)


JS_EXPECTED = {
    "closure": {"values": [1, 2], "count": 2},
    "heap_cycle": {"roundTrip": True, "self": True, "distinct": True},
    "property_order": {"events": ["getter", "method"], "receiverIsObj": True, "actualArgument": 7, "inherited": True},
    "async_finally": {"events": ["before", "sync", "after", "finally", "tick"]},
    "missing_values": {"missingOwn": False, "undefinedOwn": True, "equalReads": True, "nullIsUndefined": False},
}
CPP_EXPECTED = {
    "aliasing": {"value": 7, "sameStorage": True},
    "raii_exception": {"events": ["construct a", "construct b", "destroy b", "destroy a", "caught"]},
    "templates_overloads": {"identity": 7, "overloads": [1, 2]},
    "base_subobjects": {"differentSubobjects": True, "dispatch": [2, 1]},
}


class SourceReferenceTests(unittest.TestCase):
    """These execute SOURCE reference fixtures, never the corresponding u+."""

    def test_javascript_reference_observations(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("node is unavailable")
        for name, expected in JS_EXPECTED.items():
            with self.subTest(example=name):
                result = subprocess.run([node, str(ROOT / "javascript" / (name + ".js"))],
                                        check=True, capture_output=True, text=True, timeout=15)
                self.assertEqual(json.loads(result.stdout), expected)

    def test_cpp17_reference_observations(self):
        compiler = shutil.which("clang++") or shutil.which("g++")
        if compiler is None:
            self.skipTest("a C++ compiler is unavailable")
        with tempfile.TemporaryDirectory(prefix="uplus-cpp-") as directory:
            for name, expected in CPP_EXPECTED.items():
                with self.subTest(example=name):
                    binary = Path(directory) / name
                    result = subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-pedantic",
                                             str(ROOT / "cpp" / (name + ".cpp")), "-o", str(binary)],
                                            capture_output=True, text=True, timeout=60)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    run = subprocess.run([str(binary)], check=True, capture_output=True, text=True, timeout=15)
                    self.assertEqual(json.loads(run.stdout), expected)


if __name__ == "__main__":
    unittest.main()
