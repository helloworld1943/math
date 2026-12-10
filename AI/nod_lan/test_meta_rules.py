import unittest
from pathlib import Path

from nod.language import LanguageError

from .meta_rules import compile_rule
from .semantic_graph import MAX_TEXT, Signature, parse_rel, signatures


def schema(**relations):
    return {name: Signature(name, tuple(roles.split(",")), payload)
            for name, (roles, payload) in relations.items()}


FAMILY_SCHEMA = schema(
    Core_Family3=("family,father,mother,child", True), Core_Couple=("couple,husband,wife", False),
    Core_Human=("person", False), Core_Number=("number", True), Core_A=("entity", False),
    Core_B=("entity", False), Core_C=("entity", False),
)
FAMILY = """import Core; global{
family@Core_Family3@Core_Couple{
node father@Core_Family3.father@Core_Couple.husband@Core_Human;
node mother@Core_Family3.mother@Core_Couple.wife@Core_Human;
node child@Core_Family3.child;
}
}"""


class GraphGrammarTests(unittest.TestCase):
    def test_multiple_relations_independently_share_one_context(self):
        graph = parse_rel(FAMILY, schema=FAMILY_SCHEMA)
        applications = [rel for rel in graph.relations if len(rel.arguments) > 1]
        self.assertEqual({rel.name for rel in applications}, {"Core_Family3", "Core_Couple"})
        self.assertEqual(len(graph.entities), 5)
        for text, notation in ((graph.render(annotated=False), "u+"), (graph.explicit_u(), "u")):
            expanded = parse_rel(text, schema=FAMILY_SCHEMA, notation=notation)
            self.assertEqual(graph.entities, expanded.entities)
            self.assertEqual(graph.members, expanded.members)
            self.assertEqual(set(graph.relations), set(expanded.relations))
        graph.snapshot()

    def test_examples_are_taken_from_the_actual_current_meta_grammar(self):
        text = (Path(__file__).resolve().parents[1] / "grammar-meta.txt").read_text()
        def block(start, end):
            return text.split(start, 1)[1].split(end, 1)[0].strip()
        shared = block("Sharing one context among multi-argument relations:\n", "\nexpands to u+:")
        explicit = block("The equivalent u is:\n", "\nEach header binds")
        graph = parse_rel(shared)
        expanded = parse_rel(explicit, notation="u")
        self.assertEqual(graph.entities, expanded.entities)
        self.assertEqual(set(graph.relations), set(expanded.relations))

    def test_annotation_order_duplicates_and_unary_grouping(self):
        original = parse_rel(FAMILY, schema=FAMILY_SCHEMA)
        changed = FAMILY.replace("@Core_Family3@Core_Couple", "@Core_Couple@Core_Family3@Core_Couple")
        changed = changed.replace("@Core_Human;", "@Core_Human@Core_Human;")
        self.assertEqual(set(original.relations), set(parse_rel(changed, schema=FAMILY_SCHEMA).relations))
        unary = parse_rel("import Core; global{node a@Core_A@Core_B;}", schema=FAMILY_SCHEMA)
        self.assertEqual(len(unary.relations), 2)

    def test_fixed_signatures_have_no_global_arity_ceiling(self):
        role_names = tuple("member" + str(index) for index in range(1, 13))
        custom = {"Core_Many": Signature("Core_Many", ("group", *role_names))}
        source = "import Core; global{g@Core_Many{" + "".join(f"node {role}@Core_Many.{role};" for role in role_names) + "}}"
        graph = parse_rel(source, schema=custom)
        self.assertEqual(len(next(iter(graph.relations)).arguments), 13)
        graph.snapshot()

    def test_missing_duplicate_unknown_and_same_application_role_reuse_fail(self):
        cases = [
            FAMILY.replace("node child@Core_Family3.child;", ""),
            FAMILY.replace("Core_Family3.mother", "Core_Family3.father"),
            FAMILY.replace("Core_Family3.mother", "Core_Family3.monther"),
            FAMILY.replace("@Core_Family3.father", "@Core_Family3.father@Core_Family3.father"),
            FAMILY.replace("@Core_Family3.father", "@Core_Family3.father@Core_Family3.mother").replace("@Core_Family3.mother@Core_Couple.wife", "@Core_Couple.wife"),
            FAMILY.replace("@Core_Couple", ""),
        ]
        for source in cases:
            with self.subTest(source=source[:90]), self.assertRaises(LanguageError):
                parse_rel(source, schema=FAMILY_SCHEMA)

    def test_nested_relation_bindings_are_independent_and_need_local_refs(self):
        source = """import Core; global{
outer@Core_Family3{
node dad@Core_Family3.father;node mum@Core_Family3.mother;
inner@Core_Family3{
node dad@Core_Family3.father;node mum@Core_Family3.mother;node kid@Core_Family3.child;
}
ref(global.outer.inner.dad) kid@Core_Family3.child;
}
}"""
        graph = parse_rel(source, schema=FAMILY_SCHEMA)
        self.assertEqual(len(graph.relations), 2)
        graph.snapshot()
        for bad in (
            source.replace("inner@Core_Family3", "inner"),
            source.replace("ref(global.outer.inner.dad) kid@Core_Family3.child;", ""),
        ):
            with self.assertRaises(LanguageError):
                parse_rel(bad, schema=FAMILY_SCHEMA)

    def test_explicit_multinode_calls_enforce_context_directness_and_owner(self):
        for source in (
            "import Core; global{node a;node b;Core_Couple(a,b,b);}",
            "import Core; global{g{node a;node b;}Core_Couple(g,global.g.a,global.g.a);}",
            "import Core; global{node outside;g{node a;}Core_Couple(g,global.g.a,outside);}",
            "import Core; global{g{node a;nested{node b;}}Core_Couple(g,global.g.a,global.g.nested.b);}",
            "import Core; global{g{node a;node b;Core_Couple(global.g,a,b);}}",
        ):
            with self.subTest(source=source), self.assertRaises(LanguageError):
                parse_rel(source, schema=FAMILY_SCHEMA)

    def test_optional_payload_absence_empty_and_value_are_distinct(self):
        graph = parse_rel('import Core; global{node x;Core_Number(x);Core_Number(""|x);Core_Number("3"|x);}', schema=FAMILY_SCHEMA)
        self.assertEqual({rel.payload for rel in graph.relations}, {None, "", "3"})
        expanded = parse_rel(graph.explicit_u(), schema=FAMILY_SCHEMA, notation="u")
        self.assertEqual(set(graph.relations), set(expanded.relations))
        with self.assertRaises(LanguageError):
            parse_rel('import Core; global{node x;Core_A("bad"|x);}', schema=FAMILY_SCHEMA)

    def test_local_reference_positions_and_forward_link_errors(self):
        graph = parse_rel("import Core; global{node x;g[ref(global.x) a;ref(global.x) b;]}")
        self.assertNotEqual("global.g.a", "global.g.b")
        self.assertEqual(graph.entities["global.g.a"].target, graph.entities["global.g.b"].target)
        graph.snapshot()
        for source in ("import Core; global{ref(later) r;node later;}", "import Core; global{g{ref(global.g) self;}}",
                       "import Core; global{node x;g{ref(x) r;}}", "import Core; global{node x;node x;}"):
            with self.assertRaises(LanguageError):
                parse_rel(source)

    def test_invalid_syntax_unknown_legacy_relations_and_budgets(self):
        for source in (
            "global[]", "import Core; global{node x;Req_IsInt(x);}", "import Core; global{node x;Core_Unknown(x);}",
            "import Core; global{node x;Core_Int(x)}", "import Core; global{node x(Core_Int;}","import Core; global{}node x;",
            'import Core; global{node x;Core_Text("\\ud800"|x);}', "import Core; global{/* unterminated",
        ):
            with self.subTest(source=source), self.assertRaises(LanguageError):
                parse_rel(source)
        with self.assertRaises(LanguageError):
            parse_rel(" " * (MAX_TEXT + 1))
        with self.assertRaises(LanguageError):
            Signature("Core_Empty", ())
        with self.assertRaises(LanguageError):
            Signature("Core_Repeat", ("group", "same", "same"))

    def test_sequences_count_direct_entities_not_relations(self):
        graph = parse_rel("import Core; global{s[node a@Core_Int;nested{node child;}ref(a) b;]}")
        before = graph.members["global.s"].copy()
        graph.decorate()
        self.assertEqual(graph.members["global.s"], before)
        self.assertEqual(len(before), 3)
        self.assertEqual(graph.snapshot()["orderedContexts"], 1)


class ComputationTests(unittest.TestCase):
    def compile(self, text):
        return compile_rule(text, signatures())

    def marked(self, graph, name):
        return any(rel.name == name for rel in graph.relations)

    def test_compact_unary_and_context_grouped_multiargument_locality(self):
        graph = parse_rel("import Core; global{outside{node x;}inside{Core_Int(global.outside.x);}}")
        graph.decorate()
        self.assertFalse(self.marked(graph, "Core_Binding"))
        graph = parse_rel("import Core; global{expr@Core_Add{node a@Core_Add.left;node b@Core_Add.right;}}")
        graph.decorate()
        self.assertTrue(self.marked(graph, "Core_Operation"))

    def test_connected_tuple_projection_can_reduce_arity(self):
        custom = schema(Core_Family3=("family,father,mother,child", True), Core_Parents=("family,father,mother", False))
        graph = parse_rel(FAMILY.replace("@Core_Couple.husband", "").replace("@Core_Couple.wife", "").replace("@Core_Couple", "").replace("@Core_Human", ""), schema=custom)
        rule = compile_rule("<! Core_Parents(f,d,m)<=Core_Family3(f,d,m,c) !>", custom)
        graph.decorate((rule,))
        self.assertTrue(self.marked(graph, "Core_Parents"))

    def test_structural_patterns_are_subsequences_not_adjacency(self):
        rule = self.compile("<! g{Core_Operation(s);}<=g{s[node a@Core_Int;node b@Core_Bool;]} !>")
        for members, expected in (("node a@Core_Int;node b@Core_Bool;", True),
                                  ("node before;node a@Core_Int;node gap;node b@Core_Bool;node after;", True),
                                  ("node b@Core_Bool;node a@Core_Int;", False)):
            graph = parse_rel("import Core; global{s[" + members + "]}")
            graph.decorate((rule,))
            self.assertEqual(self.marked(graph, "Core_Operation"), expected)
        graph = parse_rel("import Core; global{s{node a@Core_Int;node b@Core_Bool;}}")
        graph.decorate((rule,))
        self.assertFalse(self.marked(graph, "Core_Operation"))

    def test_nodes_refs_and_nested_contexts_match_different_member_kinds(self):
        rule = self.compile("<! g{Core_Operation(s);}<=g{s[node a@Core_Int;node b@Core_Bool;]} !>")
        for source in (
            "import Core; global{node target;s[ref(global.target) a@Core_Int;node b@Core_Bool;]}",
            "import Core; global{s[node a@Core_Int;nested{node b@Core_Bool;}]}",
        ):
            graph = parse_rel(source)
            graph.decorate((rule,))
            self.assertFalse(self.marked(graph, "Core_Operation"))

    def test_repeated_variables_unify_in_unordered_but_not_two_sequence_positions(self):
        graph = parse_rel("import Core; global{s{node x@Core_Int;}}")
        unordered = self.compile("<! g{Core_Operation(s);}<=g{s{node x@Core_Int;node x@Core_Int;}} !>")
        graph.decorate((unordered,))
        self.assertTrue(self.marked(graph, "Core_Operation"))
        graph = parse_rel("import Core; global{s[node x@Core_Int;]}")
        ordered = self.compile("<! g{Core_Operation(s);}<=g{s[node x@Core_Int;node x@Core_Int;]} !>")
        graph.decorate((ordered,))
        self.assertFalse(self.marked(graph, "Core_Operation"))

    def test_conjunction_and_ref_identity_check(self):
        graph = parse_rel("import Core; global{node a@Core_Int;node b@Core_Const;}")
        rule = self.compile("<! Core_Binding(x)<=Core_Int(x) && Core_Const(x) !>")
        graph.decorate((rule,))
        self.assertFalse(self.marked(graph, "Core_Binding"))
        graph.add("global", "Core_Const", "global.a")
        graph.decorate((rule,))
        self.assertTrue(self.marked(graph, "Core_Binding"))
        graph = parse_rel("import Core; global{node base;g{ref(global.base) a;ref(global.base) b;}Core_Assign(g,global.g.a,global.g.b);}")
        check = self.compile("<! CheckSameRef(a,b)<=Core_Assign(g,a,b) !>")
        graph.decorate((check,))

    def test_failed_checks_roll_back_all_additions(self):
        graph = parse_rel("import Core; global{node x@Core_Int;}")
        before = set(graph.relations)
        rule = self.compile("<! Core_Binding(x);CheckCtx(x);<=Core_Int(x) !>")
        with self.assertRaises(LanguageError):
            graph.decorate((rule,))
        self.assertEqual(set(graph.relations), before)
        self.assertFalse(graph.derived)

    def test_unbound_values_unsafe_joins_and_context_kind_changes_fail(self):
        for source in (
            "<! Core_Assign(g,a,b)<=Core_Int(a);Core_Bool(b);Core_Main(g); !>",
            "<! Core_Integer(value|x)<=Core_Int(x) !>",
            "<! g{node x;}<=g{node x;} !>",
            "<! g[Core_Binding(x);]<=g{node x@Core_Int;} !>",
            "<! Core_Binding(x)<=CheckCtx(x) !>",
        ):
            with self.subTest(source=source), self.assertRaises(LanguageError):
                self.compile(source)

    def test_positive_cycles_terminate_without_allocating_or_reordering(self):
        graph = parse_rel("import Core; global{node x@Core_Int;}")
        rules = (
            self.compile("<! Core_Binding(x)<=Core_Int(x) !>"),
            self.compile("<! Core_Int(x)<=Core_Binding(x) !>"),
        )
        entities = graph.entities.copy()
        graph.decorate(rules)
        self.assertEqual(len(graph.derived), 1)
        self.assertEqual(graph.entities, entities)


if __name__ == "__main__":
    unittest.main()
