import re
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
family <description @Core_Family3 @Core_Couple>{
node father @Core_Family3.father @Core_Couple.husband;
node mother @Core_Family3.mother @Core_Couple.wife;
node child @Core_Family3.child;
}
}"""


class GraphGrammarTests(unittest.TestCase):
    def test_multiple_relations_share_a_named_group_and_round_trip(self):
        graph = parse_rel(FAMILY, schema=FAMILY_SCHEMA)
        self.assertEqual(len(graph.entities), 5)
        self.assertEqual({rel.name for rel in graph.relations}, {"Core_Family3", "Core_Couple"})
        self.assertEqual({rel.group for rel in graph.relations}, {"description"})
        for source, notation in ((graph.render(), "u+"), (graph.render(annotated=False), "u+"),
                                 (graph.explicit_u(), "u")):
            expanded = parse_rel(source, schema=FAMILY_SCHEMA, notation=notation)
            self.assertEqual(graph.entities, expanded.entities)
            self.assertEqual(graph.members, expanded.members)
            self.assertEqual(set(graph.relations), set(expanded.relations))

    def test_all_current_documented_complete_examples(self):
        text = (Path(__file__).resolve().parents[1] / "grammar-meta.md").read_text()
        for index, block in enumerate(re.findall(r"```uplus\n([\s\S]*?)```", text), 1):
            with self.subTest(example=index):
                graph = parse_rel(block)
                graph.snapshot()
                explicit = parse_rel(graph.explicit_u(), notation="u")
                self.assertEqual(graph.entities, explicit.entities)
                self.assertEqual(set(graph.relations), set(explicit.relations))

    def test_partial_maps_preserve_names_and_merge_compatible_rows(self):
        source = """import Core;global{node x;node y;
<g @Core_Family3 @Core_Family3>{
global.x @Core_Family3.father;
global.x @Core_Family3.father;
global.y @Core_Family3.child;
}}"""
        graph = parse_rel(source, schema=FAMILY_SCHEMA)
        relation = next(iter(graph.relations))
        self.assertEqual(relation.roles, ("father", "child"))
        self.assertEqual(relation.arguments, ("global.x", "global.y"))
        self.assertEqual(graph.diagram()["nodes"][-1]["outputRoles"], ["owner", "father", "child"])
        self.assertEqual(set(parse_rel(graph.explicit_u(), schema=FAMILY_SCHEMA, notation="u").relations),
                         set(graph.relations))

    def test_distinct_named_groups_are_not_deduplicated(self):
        graph = parse_rel("""import Core;global{node x;
<a @Core_A>{global.x @Core_A.entity;}
<b @Core_A>{global.x @Core_A.entity;}
}""", schema=FAMILY_SCHEMA)
        self.assertEqual(len(graph.relations), 2)
        self.assertEqual({relation.group for relation in graph.relations}, {"a", "b"})

    def test_fixed_signatures_have_no_global_arity_ceiling(self):
        roles = tuple("member" + str(index) for index in range(1, 13))
        custom = {"Core_Many": Signature("Core_Many", ("group", *roles))}
        source = "import Core;global{g <description @Core_Many>{" + "".join(
            f"node {role} @Core_Many.{role};" for role in roles
        ) + "}}"
        graph = parse_rel(source, schema=custom)
        self.assertEqual(len(next(iter(graph.relations)).arguments), 13)
        graph.snapshot()

    def test_external_shared_entities_and_scoped_unary_groups(self):
        graph = parse_rel("""import Core; global{
node x;
outer {
 node y;
 <state @Core_A>{global.x @Core_A.entity;}
 <pair @Core_Couple>{global.x @Core_Couple.husband;global.outer.y @Core_Couple.wife;}
}
}""", schema=FAMILY_SCHEMA)
        relation = next(rel for rel in graph.relations if rel.name == "Core_Couple")
        self.assertEqual(relation.owner, "global.outer")
        self.assertEqual(relation.arguments, ("global.x", "global.outer.y"))
        self.assertEqual(relation.roles, ("husband", "wife"))

    def test_invalid_old_and_new_source_forms_fail_explicitly(self):
        cases = (
            "import Core;global{g@Core_Couple{node a;}}",
            "import Core;global{node a@Core_A;}",
            "import Core;global{node a;ref(global.a) b;}",
            "import Core;global{node a;Core_A(a);}",
            "import Core;global{node a;view g @Core_A{global.a @Core_A.entity;}}",
            "import Core;global{node a;<g @Core_A>{a @Core_A.entity;}}",
            "import Core;global{node a;<g @Core_A>{global.later @Core_A.entity;}node later;}",
            "import Core;global{node a;<g @Core_A>{global.a @Core_A.unknown;}}",
            "import Core;global{node a;<g @Core_A>{global.a @Core_A.entity;}<g @Core_A>{global.a @Core_A.entity;}}",
            "import Core;global{node a;<a @Core_A>{global.a @Core_A.entity;}}",
            "import Core;global{g{<state @Core_A>{global.g @Core_A.entity;}}}",
            "import Core;global{<g @Core_A>{}}",
            "import Core;global{node a;node b;<g @Core_Couple>{global.a @Core_Couple.husband;global.b @Core_Couple.husband;}}",
            "import Core;global{node a;<g @Core_Couple>{global.a @Core_Couple.husband @Core_Couple.wife;}}",
            "import Core;global{node a;<g @Core_A>{global.a @Core_A.entity;}<h @Core_A>{global.g @Core_A.entity;}}",
        )
        for source in cases:
            with self.subTest(source=source), self.assertRaises(LanguageError):
                parse_rel(source, schema=FAMILY_SCHEMA)
        with self.assertRaises(LanguageError):
            parse_rel(" " * (MAX_TEXT + 1))
        for arguments in ((), ("a", "a")):
            with self.assertRaises(LanguageError):
                Signature("Core_Bad", arguments)

    def test_payload_absent_empty_and_value_need_separate_groups(self):
        graph = parse_rel("""import Core;global{node x;
<a @Core_Number>{global.x @Core_Number.number;}
<b @Core_Number("")>{global.x @Core_Number.number;}
<c @Core_Number("3")>{global.x @Core_Number.number;}
}""", schema=FAMILY_SCHEMA)
        self.assertEqual({rel.payload for rel in graph.relations}, {None, "", "3"})
        self.assertEqual(set(parse_rel(graph.explicit_u(), schema=FAMILY_SCHEMA, notation="u").relations),
                         set(graph.relations))
        with self.assertRaises(LanguageError):
            parse_rel('import Core;global{node x <g @Core_A("bad")>;}', schema=FAMILY_SCHEMA)
        with self.assertRaises(LanguageError):
            parse_rel('import Core;global{node x <g @Core_Number("a") @Core_Number("b")>;}', schema=FAMILY_SCHEMA)

    def test_explicit_u_shared_namespace_payload_and_role_conflicts(self):
        valid = 'import Core;node(global,x);view(global,g);Core_Number(global,g,"3"|number=global.x);'
        self.assertEqual(next(iter(parse_rel(valid, schema=FAMILY_SCHEMA, notation="u").relations)).payload, "3")
        for source in (
            valid + "view(global,g);",
            valid + "node(global,g);",
            valid + 'Core_Number(global,g,"4"|number=global.x);',
            valid + "node(global,y);Core_Number(global,g|number=global.y);",
            "import Core;node(global,x);Core_A(global,g|entity=global.x);",
            "import Core;view(global,g);",
            "import Core;view(global,node);",
        ):
            with self.subTest(source=source), self.assertRaises(LanguageError):
                parse_rel(source, schema=FAMILY_SCHEMA, notation="u")


class ComputationTests(unittest.TestCase):
    def compile(self, source):
        return compile_rule(source, signatures())

    def marked(self, graph, name):
        return any(rel.name == name for rel in graph.derived)

    def test_loaded_rules_classify_without_allocating_or_reordering(self):
        graph = parse_rel("import Core; global{program <main @Core_Main>[node a <int @Core_Int>;]}")
        entities, members = graph.entities.copy(), {key: value.copy() for key, value in graph.members.items()}
        graph.decorate()
        self.assertTrue(self.marked(graph, "Core_ViewDescription"))
        self.assertEqual(graph.entities, entities)
        self.assertEqual(graph.members, members)
        graph.snapshot()

    def test_partial_tuple_does_not_match_complete_premise(self):
        custom = schema(Core_Family3=("family,father,mother,child", True),
                        Core_Parents=("family,father,mother", False))
        rule = compile_rule("<! Core_Parents(f,d,m)<=Core_Family3(f,d,m,c) !>", custom)
        partial = parse_rel("import Core;global{g <family @Core_Family3>{node d @Core_Family3.father;}}",
                            schema=custom)
        partial.decorate((rule,))
        self.assertFalse(self.marked(partial, "Core_Parents"))
        complete = """import Core;global{g <family @Core_Family3>{
node d @Core_Family3.father;node m @Core_Family3.mother;node c @Core_Family3.child;}}"""
        graph = parse_rel(complete, schema=custom)
        graph.decorate((rule,))
        self.assertTrue(self.marked(graph, "Core_Parents"))

    def test_structural_patterns_are_subsequences_not_adjacency(self):
        rule = self.compile("<! g{Core_Operation(s);}<=g{s[node a@Core_Int;node b@Core_Bool;]} !>")
        for members, expected in (
            ("node a <va @Core_Int>;node b <vb @Core_Bool>;", True),
            ("node before;node a <va @Core_Int>;node gap;node b <vb @Core_Bool>;node after;", True),
            ("node b <vb @Core_Bool>;node a <va @Core_Int>;", False),
        ):
            graph = parse_rel("import Core;global{s[" + members + "]}")
            graph.decorate((rule,))
            self.assertEqual(self.marked(graph, "Core_Operation"), expected)
        nested = parse_rel("import Core;global{s[node a <va @Core_Int>;inner{node b <vb @Core_Bool>;}]} ")
        nested.decorate((rule,))
        self.assertFalse(self.marked(nested, "Core_Operation"))

    def test_repeated_variables_unify_unordered_but_not_two_sequence_positions(self):
        for opening, closing, expected in (("{", "}", True), ("[", "]", False)):
            graph = parse_rel(f"import Core;global{{s{opening}node x <value @Core_Int>;{closing}}}")
            rule = self.compile(f"<! g{{Core_Operation(s);}}<=g{{s{opening}node x@Core_Int;node x@Core_Int;{closing}}} !>")
            graph.decorate((rule,))
            self.assertEqual(self.marked(graph, "Core_Operation"), expected)

    def test_conjunction_stays_in_assertion_owner(self):
        graph = parse_rel("import Core;global{node a <va @Core_Int>;scope{<vb @Core_Const>{global.a @Core_Const.binding;}}}")
        rule = self.compile("<! Core_Binding(x)<=Core_Int(x) && Core_Const(x) !>")
        graph.decorate((rule,))
        self.assertFalse(self.marked(graph, "Core_Binding"))
        graph.add("global", "Core_Const", "global.a")
        graph.decorate((rule,))
        self.assertTrue(self.marked(graph, "Core_Binding"))

    def test_identity_checks_compare_entities_not_access_results(self):
        graph = parse_rel("import Core;global{node x <value @Core_Int>;}")
        graph.decorate((self.compile("<! CheckSameNode(x,x)<=Core_Int(x) !>"),))
        graph = parse_rel("""import Core;global{
            node a;
            node b;
            node operation;
            <assignment @Core_Assign>{
                global.operation @Core_Assign.statement;
                global.a @Core_Assign.target;
                global.b @Core_Assign.value;
            }
        }""")
        with self.assertRaisesRegex(LanguageError, "Identity check failed"):
            graph.decorate((self.compile("<! CheckSameNode(a,b)<=Core_Assign(g,a,b) !>"),))

    def test_failed_checks_roll_back_all_additions(self):
        graph = parse_rel("import Core;global{node x <value @Core_Int>;}")
        before = set(graph.relations)
        groups = graph.groups.copy()
        rule = self.compile("<! Core_Binding(x);CheckCtx(x);<=Core_Int(x) !>")
        with self.assertRaises(LanguageError):
            graph.decorate((rule,))
        self.assertEqual(set(graph.relations), before)
        self.assertFalse(graph.derived)
        self.assertEqual(graph.groups, groups)

    def test_unsafe_joins_unbound_payloads_and_context_changes_fail(self):
        for source in (
            "<! Core_Assign(g,a,b)<=Core_Int(a);Core_Bool(b);Core_Main(g); !>",
            "<! Core_Integer(value|x)<=Core_Int(x) !>",
            "<! g{node x;}<=g{node x;} !>",
            "<! g[Core_Binding(x);]<=g{node x@Core_Int;} !>",
            "<! Core_Binding(x)<=CheckCtx(x) !>",
        ):
            with self.subTest(source=source), self.assertRaises(LanguageError):
                self.compile(source)

    def test_positive_cycles_terminate(self):
        graph = parse_rel("import Core;global{node x <value @Core_Int>;}")
        rules = (self.compile("<! Core_Binding(x)<=Core_Int(x) !>"),
                 self.compile("<! Core_Int(x)<=Core_Binding(x) !>"))
        entities = graph.entities.copy()
        graph.decorate(rules)
        self.assertEqual(len(graph.derived), 1)
        self.assertEqual(graph.entities, entities)
