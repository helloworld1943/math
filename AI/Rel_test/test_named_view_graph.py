import tempfile
import unittest
from pathlib import Path

from AI.worlds import WorldRegistry

from .named_view_graph import parse_named_view_graph


SOURCE = """import merge;
global {
    node x1 @merge_IsPerson @merge_PersonName("Aoguang");
    node x2 @merge_IsMonkey;
    x3 {
        node x4 @merge_IsEvent;
        x5 {}
        view x6 @merge_Says @merge_IsAfraid {
            global.x3.x4 @merge_Says.event;
            global.x2 @merge_Says.speaker;
            global.x1 @merge_Says.listener @merge_IsAfraid.entity;
            global.x3.x5 @merge_Says.content;
        }
        view x7 @merge_Offers {
            global.x1 @merge_Offers.offerer;
        }
    }
}
"""


class NamedViewGraphTests(unittest.TestCase):
    def test_external_reuse_first_role_and_scoped_unary(self):
        graph = parse_named_view_graph(SOURCE)
        self.assertEqual(len(graph.entities), 6)
        self.assertEqual(len(graph.views), 2)
        speech = graph.applications["global.x3", "x6", "merge_Says"]
        fear = graph.applications["global.x3", "x6", "merge_IsAfraid"]
        offer = graph.applications["global.x3", "x7", "merge_Offers"]
        self.assertEqual(speech.bindings["event"], "global.x3.x4")
        self.assertEqual(speech.bindings["listener"], offer.bindings["offerer"])
        self.assertEqual(fear.owner, "global.x3")
        self.assertEqual(fear.bindings["entity"], "global.x1")
        self.assertNotIn("global.x3.x6", graph.entities)

    def test_same_relation_in_two_views_not_merged(self):
        source = SOURCE.replace("view x7 @merge_Offers", "view x7 @merge_Says")
        source = source.replace("@merge_Offers.offerer", "@merge_Says.listener")
        graph = parse_named_view_graph(source)
        says = [app for app in graph.applications.values() if app.relation == "merge_Says"]
        self.assertEqual(len(says), 2)

    def test_repeated_headers_and_rows_merge_compatibly(self):
        source = SOURCE.replace("view x7 @merge_Offers", "view x7 @merge_Offers @merge_Offers")
        source = source.replace("global.x1 @merge_Offers.offerer;",
                                "global.x1 @merge_Offers.offerer;\nglobal.x1 @merge_Offers.offerer;")
        graph = parse_named_view_graph(source)
        self.assertEqual(graph.applications["global.x3", "x7", "merge_Offers"].bindings,
                         {"offerer": "global.x1"})

    def test_missing_first_role_has_no_implicit_slot(self):
        graph = parse_named_view_graph(SOURCE)
        node = next(node for node in graph.diagram()["nodes"] if node.get("view") == "x7")
        self.assertEqual(node["outputRoles"], ["owner", "offerer"])
        self.assertIn("event", node["unboundRoles"])

    def test_views_allocate_no_nodes_or_sequence_positions(self):
        source = SOURCE.replace("x3 {", "x3 [").replace("    }\n}", "    ]\n}")
        graph = parse_named_view_graph(source)
        self.assertEqual(graph.members["global.x3"], ["global.x3.x4", "global.x3.x5"])
        self.assertEqual([graph.entities[path].member_index for path in graph.members["global.x3"]],
                         [0, 1])
        diagram = graph.diagram()
        self.assertEqual(len(diagram["nodes"]), len(graph.entities) + len(graph.applications))
        for node in diagram["nodes"]:
            self.assertEqual(len(node["outputs"]), len(node["outputRoles"]))
            self.assertEqual(len(node["outputs"]), len(set(node["outputs"])))
            self.assertTrue(all(target < node["id"] for target in node["outputs"]))

    def test_invalid_new_and_old_constructs_fail(self):
        cases = {
            "context annotation": SOURCE.replace("x3 {", "x3 @merge_IsStory {"),
            "ordered context annotation": "import merge; global { x1 @merge_IsStory [] }",
            "multi role node": "import merge; global { node x1 @merge_Says; }",
            "node role suffix": "import merge; global { node x1 @merge_IsPerson.entity; }",
            "relative selector": SOURCE.replace("global.x1 @merge_Offers.offerer", ".x1 @merge_Offers.offerer"),
            "bare selector": SOURCE.replace("global.x1 @merge_Offers.offerer", "x1 @merge_Offers.offerer"),
            "unknown role": SOURCE.replace("@merge_Says.speaker", "@merge_Says.whosays"),
            "missing header": SOURCE.replace("@merge_Says.speaker", "@merge_Asks.speaker"),
            "empty map": SOURCE.replace("global.x1 @merge_Offers.offerer;", ""),
            "role conflict": SOURCE.replace("global.x1 @merge_Offers.offerer;",
                "global.x1 @merge_Offers.offerer;\nglobal.x2 @merge_Offers.offerer;"),
            "same node two roles": SOURCE.replace("global.x1 @merge_Offers.offerer;",
                "global.x1 @merge_Offers.offerer @merge_Offers.recipient;"),
            "view target": SOURCE.replace("global.x1 @merge_Offers.offerer", "global.x3.x6 @merge_Offers.offerer"),
            "view name collision": SOURCE.replace("view x7", "view x4"),
            "duplicate view name": SOURCE.replace("view x7", "view x6"),
            "context after view name": SOURCE.replace("view x7", "view x5"),
            "forward selector": SOURCE.replace("global.x1 @merge_Offers.offerer", "global.x9 @merge_Offers.offerer"),
            "owner target": SOURCE.replace("global.x1 @merge_Offers.offerer", "global.x3 @merge_Offers.offerer"),
            "role payload": SOURCE.replace("@merge_Offers.offerer;", '@merge_Offers.offerer("bad");'),
            "allocation in view": SOURCE.replace("global.x1 @merge_Offers.offerer;", "node x8;"),
            "unary row": SOURCE.replace("@merge_Offers.offerer;", "@merge_IsPerson;"),
            "reference node": "import merge; global { node x1; ref(global.x1) x2; }",
            "old anchor view": "import merge; global { x1 {} view global.x1 @merge_IsStory {} }",
            "reserved name": "import merge; global { node view; }",
        }
        for label, source in cases.items():
            with self.subTest(case=label), self.assertRaises(ValueError):
                parse_named_view_graph(source)

    def test_unary_view_value(self):
        source = """import merge; global { node x1;
            view x2 @merge_PersonName("Aoguang") { global.x1 @merge_PersonName.person; }
        }"""
        graph = parse_named_view_graph(source)
        self.assertEqual(graph.applications["global", "x2", "merge_PersonName"].payload, "Aoguang")

    def test_payload_merge_and_conflict(self):
        with tempfile.TemporaryDirectory(prefix="named-view-") as directory:
            root = Path(directory)
            (root / "Demo").mkdir()
            (root / "Demo/r.rel").write_text("Relation R(val|a,b);")
            registry = WorldRegistry(root)
            source = """import Demo; global { node x1;
                view x2 @Demo_R @Demo_R("") { global.x1 @Demo_R.b; }
            }"""
            graph = parse_named_view_graph(source, registry)
            self.assertEqual(graph.applications["global", "x2", "Demo_R"].payload, "")
            with self.assertRaisesRegex(ValueError, "Conflicting payload"):
                parse_named_view_graph(source.replace('@Demo_R @', '@Demo_R("different") @'), registry)


if __name__ == "__main__":
    unittest.main()
