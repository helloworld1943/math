import unittest
from unittest.mock import patch

from nod.language import LanguageError, run_source

from .converter import from_req, round_trip, to_req
from .meta_rules import compile_rule
from .semantic_graph import SemanticGraph, catalogue, parse_req


class MetaRuleTests(unittest.TestCase):
    def rule(self, source):
        return compile_rule(source, catalogue()[0])

    def classified(self, graph, predicate):
        return any(fact.predicate == predicate for fact in graph.facts)

    def test_ordered_pattern_matches_subsequence_not_adjacency_or_exact_coverage(self):
        rule = self.rule("""<! g{Req_IsArgumentList(s);} <=
g{s[node a;node b;Req_IsInt(a);Req_IsBool(b);]} !>""")
        for members, matches in (
            ("node a;node b;", True),
            ("node extra;node a;node gap;node b;node after;", True),
            ("node b;node a;", False),
        ):
            with self.subTest(members=members):
                graph = parse_req("global{s[" + members + "Req_IsBool(b);Req_IsInt(a);]}")
                before = graph.entities["global.s"].children.copy()
                graph.apply_rules((rule,))
                self.assertEqual(self.classified(graph, "Req_IsArgumentList"), matches)
                self.assertEqual(graph.entities["global.s"].children, before)

    def test_explicit_context_kinds_and_implicit_compact_owner(self):
        rule = self.rule("<! g{Req_IsArgumentList(s);}<=g{s[node a;Req_IsInt(a);]} !>")
        graph = parse_req("global{s{node a;Req_IsInt(a);}}")
        graph.apply_rules((rule,))
        self.assertFalse(self.classified(graph, "Req_IsArgumentList"))
        for opening, closing in (("{", "}"), ("[", "]")):
            graph = parse_req("global{s" + opening + "node a;Req_IsInt(a);" + closing + "}")
            graph.decorate()
            self.assertTrue(self.classified(graph, "Req_IsScalarBinding"))

    def test_nested_context_counts_as_one_member_not_flattened_children(self):
        rule = self.rule("<! g{Req_IsArgumentList(s);}<=g{s[node a;node b;Req_IsInt(a);Req_IsBool(b);]} !>")
        graph = parse_req("global{s[node a;nested{node b;Req_IsBool(b);}Req_IsInt(a);]}")
        graph.apply_rules((rule,))
        self.assertFalse(self.classified(graph, "Req_IsArgumentList"))

    def test_ordinary_node_pattern_does_not_match_ref(self):
        rule = self.rule("<! g{Req_IsArgumentList(s);}<=g{s[node a;Req_IsInt(a);]} !>")
        graph = parse_req("global{node target;s[ref(global.target) a;Req_IsInt(a);]}")
        graph.apply_rules((rule,))
        self.assertFalse(self.classified(graph, "Req_IsArgumentList"))

    def test_req_premises_are_local_not_ancestor_or_descendant_searches(self):
        graph = parse_req("global{outside{node x;}inside{Req_IsInt(global.outside.x);}}")
        graph.decorate()
        self.assertFalse(self.classified(graph, "Req_IsScalarBinding"))
        graph = parse_req("global{node x;inside{node x;Req_IsInt(x);}}")
        graph.decorate()
        targets = {fact.targets[0] for fact in graph.facts if fact.predicate == "Req_IsScalarBinding"}
        self.assertEqual(targets, {"global.inside.x"})

    def test_conjunction_has_consistent_bindings_and_missing_premise_is_no_match(self):
        rule = self.rule("<! Req_IsTypedBinding(x)<=Req_IsInt(x) && Req_IsConst(x) !>")
        graph = parse_req("global{node a;node b;Req_IsInt(a);Req_IsConst(b);}")
        graph.apply_rules((rule,))
        self.assertFalse(self.classified(graph, "Req_IsTypedBinding"))
        graph.add("global", "Req_IsConst", "global.a")
        graph.apply_rules((rule,))
        self.assertTrue(self.classified(graph, "Req_IsTypedBinding"))

    def test_failed_checks_publish_no_partial_conclusions(self):
        rule = self.rule("<! Req_IsBinding(x);CheckCtx(x);<=Req_IsInt(x) !>")
        graph = parse_req("global{node a;Req_IsInt(a);}")
        before = set(graph.facts)
        with self.assertRaises(LanguageError):
            graph.apply_rules((rule,))
        self.assertEqual(set(graph.facts), before)
        self.assertFalse(graph.derived)

    def test_check_same_ref_dereferences_without_merging_or_copying_facts(self):
        rule = self.rule("<! CheckSameRef(x,y)<=Req_HasType(x,y) !>")
        graph = parse_req("global{node target;ref(target) a;ref(a) b;Req_HasType(a,b);}")
        graph.apply_rules((rule,))
        self.assertEqual(len(graph.entities), 4)
        graph = parse_req("global{node a;node b;Req_HasType(a,b);}")
        with self.assertRaises(LanguageError):
            graph.apply_rules((rule,))

    def test_unsafe_joins_new_entities_and_unbound_literals_are_rejected(self):
        for source in (
            "<! Req_HasType(x,y)<=Req_IsInt(x);Req_IsBool(y); !>",
            "<! g{node x;}<=g{node x;} !>",
            "<! Req_IntValue(x,v)<=Req_IsInt(x) !>",
            "<! g[Req_IsBinding(x);]<=g{node x;Req_IsInt(x);} !>",
            "<! Req_IsBinding(x)<=CheckCtx(x) !>",
        ):
            with self.subTest(source=source), self.assertRaises(LanguageError):
                self.rule(source)

    def test_literal_presence_uses_v_required_and_braced_v_optional(self):
        with self.assertRaises(LanguageError):
            parse_req("global{node x;Req_IntValue(x);}")
        self.assertEqual(len(parse_req('global{node x;Req_StringValue(x,"");}').facts), 1)
        signatures = {**catalogue()[0], "Req_OptionalTag": ("x", "{v}")}
        with patch("AI.nod_lan.semantic_graph.catalogue", return_value=(signatures, ())):
            graph = SemanticGraph()
            identity = graph.entity("global", "x")
            graph.add("global", "Req_OptionalTag", identity)
            graph.add("global", "Req_OptionalTag", identity, literal="")
            self.assertEqual(len(graph.facts), 2)

    def test_graph_sequence_round_trip_and_global_kind(self):
        text = "global{s[node first;inner{node child;}ref(first) duplicate;]}"
        graph = parse_req(text)
        self.assertTrue(graph.entities["global.s"].ordered)
        self.assertFalse(graph.entities["global.s.inner"].ordered)
        rebuilt = parse_req(graph.render())
        self.assertEqual(rebuilt.entities, graph.entities)
        self.assertEqual(graph.snapshot()["orderedContexts"], 1)
        with self.assertRaises(LanguageError):
            parse_req("global[]")

    def test_statement_order_and_repeated_effects_survive_compaction(self):
        source = 'package main {print(1);print(1);print(2);}'
        result = round_trip(source)
        self.assertIn("program[", result["req"])
        self.assertNotIn("Req_After", result["req"])
        self.assertNotIn("Req_IsPrint", result["req"])
        self.assertEqual(result["req"].count("Req_PrintExpr"), 3)
        self.assertEqual(run_source(result["source"])["output"], ["1", "1", "2"])
        self.assertEqual(from_req(result["decorated"])["main.nod"], result["source"])
        with self.assertRaisesRegex(LanguageError, "ordered"):
            from_req(result["req"].replace("program[", "program{").replace("    ]", "    }"))

    def test_compact_output_is_structurally_smaller_not_just_minified(self):
        source = 'package main {class C{Int value;}C c=C{value:3};print(c.value);}'
        req = to_req(source)
        self.assertNotIn("Req_HasType", req)
        self.assertNotIn("Req_IsStorageDeclaration", req)
        self.assertNotIn("Req_Arguments", req)
        self.assertIn('Req_HasNamedType(c,"C")', req)
        self.assertLess(len(req), 900)
        self.assertLess(req.count("node "), 6)

    def test_single_literal_effect_uses_one_entity_and_two_facts(self):
        result = round_trip("package main{print(1);}")
        self.assertEqual(result["baseStats"]["entities"], 1)
        self.assertEqual(result["baseStats"]["facts"], 2)
        self.assertNotIn("Req_IsPrint", result["req"])
        self.assertFalse(any(row["production"] in {"name", "path", "postfix", "atom"}
                             for row in result["reductions"]))
