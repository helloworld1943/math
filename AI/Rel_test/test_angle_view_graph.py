import re
import tempfile
import unittest
from pathlib import Path

from AI.worlds import WorldRegistry

from .angle_view_graph import parse_angle_view_graph


ATTACHED = """import merge; global {
    x1 <x2 @merge_IsEvent @merge_Says @merge_Offers> {
        node x3 @merge_Says.speaker @merge_Offers.offerer;
        x4 @merge_Says.content <x5 @merge_IsProposition> {}
    }
}"""
EXPANDED = """import merge; global {
    x1 {
        node x3;
        x4 {}
        <x5 @merge_IsProposition> { global.x1.x4 @merge_IsProposition.entity; }
    }
    <x2 @merge_IsEvent @merge_Says @merge_Offers> {
        global.x1 @merge_IsEvent.entity @merge_Says.event @merge_Offers.event;
        global.x1.x3 @merge_Says.speaker @merge_Offers.offerer;
        global.x1.x4 @merge_Says.content;
    }
}"""


def application_keys(graph):
    return {
        (app.owner, app.view, app.relation, app.payload, tuple(sorted(app.bindings.items())))
        for app in graph.applications.values()
    }


class AngleGroupTests(unittest.TestCase):
    def test_node_attachment_is_exact_parent_owned_expansion(self):
        attached = """import merge; global {
            x1 <x2 @merge_HasDuration> {
                node x8 @merge_HasDuration.duration
                    <x4992 @merge_IsDuration @merge_Time("P129600Y")>;
            }
        }"""
        expanded = """import merge; global {
            x1 <x2 @merge_HasDuration> {
                node x8 @merge_HasDuration.duration;
                <x4992 @merge_IsDuration @merge_Time("P129600Y")> {
                    global.x1.x8 @merge_IsDuration.entity @merge_Time.time;
                }
            }
        }"""
        first, second = map(parse_angle_view_graph, (attached, expanded))
        self.assertEqual(first.entities, second.entities)
        self.assertEqual(first.members, second.members)
        self.assertEqual(first.views, second.views)
        self.assertEqual(application_keys(first), application_keys(second))
        self.assertEqual(first.entities["global.x1.x8"].kind, "node")
        self.assertEqual(first.applications["global.x1", "x4992", "merge_Time"].owner, "global.x1")

    def test_node_group_preserves_sequence_and_payload(self):
        graph = parse_angle_view_graph("""import merge; global { x1 [
            node x2 <x3 @merge_PersonName("Aoguang") @merge_IsPerson>;
            node x4;
        ] }""")
        self.assertEqual(graph.members["global.x1"], ["global.x1.x2", "global.x1.x4"])
        self.assertEqual(graph.entities["global.x1.x2"].member_index, 0)
        self.assertEqual(graph.applications["global.x1", "x3", "merge_PersonName"].payload, "Aoguang")
        self.assertNotIn("global.x1.x3", graph.entities)

    def test_attached_and_expanded_are_exactly_equivalent(self):
        first, second = map(parse_angle_view_graph, (ATTACHED, EXPANDED))
        self.assertEqual(first.entities, second.entities)
        self.assertEqual(first.members, second.members)
        self.assertEqual(first.views, second.views)
        self.assertEqual(application_keys(first), application_keys(second))
        self.assertEqual(len(first.entities), 4)
        self.assertEqual(len(first.views), 2)

    def test_shared_external_identity_and_first_role_omission(self):
        graph = parse_angle_view_graph("""import merge; global {
            node x1;
            x2 {
                <x3 @merge_Says @merge_IsAfraid> {
                    global.x1 @merge_Says.listener @merge_IsAfraid.entity;
                }
            }
        }""")
        application = graph.applications["global.x2", "x3", "merge_Says"]
        self.assertEqual(application.bindings, {"listener": "global.x1"})
        node = next(node for node in graph.diagram()["nodes"] if node.get("view") == "x3"
                    and node["label"] == "merge_Says")
        self.assertEqual(node["outputRoles"], ["owner", "listener"])

    def test_ordered_context_and_whitespace(self):
        source = ATTACHED.replace("<x2 ", "< x2 ").replace("@merge_Offers>", "@merge_Offers >")
        source = source.replace("@merge_Offers > {", "@merge_Offers > [").replace("    }\n}", "    ]\n}")
        graph = parse_angle_view_graph(source)
        self.assertEqual(graph.entities["global.x1"].kind, "sequence")
        self.assertEqual(graph.members["global.x1"], ["global.x1.x3", "global.x1.x4"])
        self.assertEqual(len(graph.views), 2)

    def test_invalid_headers_binding_capture_and_old_forms_fail(self):
        sources = {
            "old view": "import merge; global { node x1; view x2 @merge_IsPerson { global.x1 @merge_IsPerson.entity; } }",
            "old attached": "import merge; global { x1 view x2 @merge_IsPerson {} }",
            "node multi header": "import merge; global { node x1 <x2 @merge_Says>; }",
            "node group body": "import merge; global { node x1 <x2 @merge_IsPerson> {} }",
            "node/group collision": "import merge; global { node x1 <x1 @merge_IsPerson>; }",
            "node duplicate group": "import merge; global { node x1 <x2 @merge_IsPerson>; node x3 <x2 @merge_IsPerson>; }",
            "name outside": "import merge; global { x1 x2<@merge_IsPerson> {} }",
            "bare context": "import merge; global { x1 @merge_IsPerson {} }",
            "standalone node annotation": "import merge; global { node x1 @merge_IsPerson; }",
            "empty header": "import merge; global { x1 <x2> {} }",
            "missing name": "import merge; global { x1 <@merge_IsPerson> {} }",
            "name collision": "import merge; global { x1 <x1 @merge_IsPerson> {} }",
            "duplicate group": "import merge; global { x1 <x2 @merge_IsPerson> {} <x2 @merge_IsPerson> { global.x1 @merge_IsPerson.entity; } }",
            "first role rebound": "import merge; global { x1 <x2 @merge_Says> { node x3 @merge_Says.event; } }",
            "nested capture": "import merge; global { x1 <x2 @merge_Says> { x3 { node x4 @merge_Says.speaker; } } }",
            "unknown header": ATTACHED.replace("@merge_Says.speaker", "@merge_Asks.speaker"),
            "view as target": "import merge; global { x1 <x2 @merge_IsPerson> {} <x3 @merge_Says> { global.x2 @merge_Says.speaker; } }",
            "empty standalone": "import merge; global { <x1 @merge_IsPerson> {} }",
            "relative selector": EXPANDED.replace("global.x1.x3 @", ".x3 @"),
            "allocation in standalone": "import merge; global { <x1 @merge_Says> { node x2; } }",
            "role suffix outside attached": "import merge; global { x1 { node x2 @merge_Says.speaker; } }",
            "forward selector": "import merge; global { <x1 @merge_Says> { global.x2 @merge_Says.speaker; } node x2; }",
        }
        for label, source in sources.items():
            with self.subTest(case=label), self.assertRaises(ValueError):
                parse_angle_view_graph(source)

    def test_partial_attached_header_needs_no_later_role(self):
        graph = parse_angle_view_graph("import merge; global { x1 <x2 @merge_Says> {} }")
        self.assertEqual(graph.applications["global", "x2", "merge_Says"].bindings,
                         {"event": "global.x1"})

    def test_repeated_headers_rows_and_payloads_use_one_map(self):
        with tempfile.TemporaryDirectory(prefix="angle-payload-") as directory:
            root = Path(directory)
            (root / "Demo").mkdir()
            (root / "Demo/r.rel").write_text("Relation R(val|a,b);")
            registry = WorldRegistry(root)
            attached = 'import Demo; global { x1 <x2 @Demo_R @Demo_R("")> { node x3 @Demo_R.b @Demo_R.b; } }'
            graph = parse_angle_view_graph(attached, registry)
            self.assertEqual(len(graph.applications), 1)
            application = graph.applications["global", "x2", "Demo_R"]
            self.assertEqual(application.payload, "")
            self.assertEqual(application.bindings, {"a": "global.x1", "b": "global.x1.x3"})
            with self.assertRaisesRegex(ValueError, "Conflicting payload"):
                parse_angle_view_graph(attached.replace('@Demo_R @', '@Demo_R("different") @'), registry)
            with self.assertRaisesRegex(ValueError, "Invalid payload"):
                parse_angle_view_graph(attached.replace('@Demo_R.b;', '@Demo_R.b("bad");'), registry)

    def test_standalone_group_can_select_a_deep_external_target(self):
        graph = parse_angle_view_graph("""import merge; global {
            x1 { x2 { node x3; } }
            x4 { <x5 @merge_Says> { global.x1.x2.x3 @merge_Says.speaker; } }
        }""")
        self.assertEqual(graph.applications["global.x4", "x5", "merge_Says"].bindings,
                         {"speaker": "global.x1.x2.x3"})

    def test_all_current_documented_complete_examples(self):
        document = Path(__file__).resolve().parents[1] / "grammar-meta.md"
        for index, source in enumerate(re.findall(r"```uplus\n([\s\S]*?)```", document.read_text()), 1):
            with self.subTest(example=index):
                graph = parse_angle_view_graph(source)
                self.assertTrue(all(app.view is not None for app in graph.applications.values()))
                graph.diagram()


if __name__ == "__main__":
    unittest.main()
