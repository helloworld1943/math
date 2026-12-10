import contextlib
import hashlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

from AI.merge.vocabulary import ALLOWED_PAYLOADS
from AI.worlds import WorldRegistry

from .build_missile_diagram import PAGE, SOURCE, build
from .view_graph import parse_view_graph


EXAMPLE = """import merge;
global {
    construction @merge_Builds {
        node builder @merge_Builds.builder;
        setting { node house; }
    }
    view global.construction @merge_Builds {
        .builder @merge_Builds.builder;
        .setting.house @merge_Builds.construction;
    }
}
"""


class MissileDiagramTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text()
        cls.graph = parse_view_graph(cls.source)
        cls.html = PAGE.read_text()
        match = re.search(r'<script id="story-data" type="application/json">([\s\S]*?)</script>', cls.html)
        if match is None:
            raise AssertionError("Missing embedded story data")
        cls.data = json.loads(match[1])

    def test_only_current_source_and_graph_are_embedded(self):
        self.assertEqual(self.data["source"], self.source)
        self.assertEqual(self.data["sha256"], hashlib.sha256(self.source.encode()).hexdigest())
        self.assertEqual(self.data["physical"], self.graph.diagram())
        self.assertNotIn("Historical snapshot", self.html)
        self.assertNotIn("Previous grammar", self.html)
        self.assertNotIn("ref(", self.html)
        self.assertNotIn("referenceTarget", self.html)

    def test_current_counts_no_view_or_reference_nodes(self):
        physical = self.data["physical"]
        nodes = physical["nodes"]
        self.assertEqual(len(self.graph.entities), 79)
        self.assertEqual(len(nodes), 255)
        self.assertEqual(physical["edges"], 514)
        self.assertEqual(physical["views"], 6)
        self.assertEqual(len([node for node in nodes if node["kind"] == "relation"]), 176)
        self.assertTrue(all(node.get("entityKind") in {None, "node", "context", "sequence"}
                            for node in nodes))
        self.assertNotRegex(self.source, r"\bx\d+\b")
        for node in nodes:
            if node.get("payload") is not None:
                self.assertIn(node["label"], ALLOWED_PAYLOADS)

    def test_every_output_has_one_exact_edge_to_an_earlier_node(self):
        nodes = {node["id"]: node for node in self.data["physical"]["nodes"]}
        expected = [
            {"id": f"{node['id']}:{slot}", "source": node["id"],
             "target": target, "slot": slot, "role": node["outputRoles"][slot]}
            for node in nodes.values()
            for slot, target in enumerate(node["outputs"])
        ]
        self.assertEqual(self.data["edges"], expected)
        self.assertEqual(len({edge["id"] for edge in expected}), len(expected))
        for node in nodes.values():
            self.assertEqual(len(node["outputs"]), len(node["outputRoles"]))
            self.assertEqual(len(node["outputs"]), len(set(node["outputs"])))
            for target in node["outputs"]:
                self.assertLess(nodes[target]["position"], node["position"])
                self.assertNotEqual(nodes[target]["kind"], "relation")

    def test_views_target_real_descendants_and_keep_one_canonical_map(self):
        physical = self.data["physical"]
        nodes = physical["nodes"]
        by_symbol = {node["symbol"]: node for node in nodes if "symbol" in node}
        keys = set()
        for node in nodes:
            if node["kind"] != "relation":
                continue
            signature = self.graph.schema[node["label"]]
            self.assertEqual(node["outputs"][0], by_symbol[node["owner"]]["id"])
            self.assertEqual(node["outputRoles"][1:], [arg["role"] for arg in node["arguments"]])
            self.assertEqual(node["outputs"][1:], [by_symbol[arg["path"]]["id"]
                                                   for arg in node["arguments"]])
            if len(signature.roles) > 1:
                key = node["anchor"], node["label"]
                self.assertNotIn(key, keys)
                keys.add(key)
                bound = node["arguments"][1:]
                self.assertTrue(bound)
                self.assertTrue(all(arg["path"].startswith(node["anchor"] + ".") for arg in bound))
                self.assertTrue(any(self.graph.entities[arg["path"]].parent == node["anchor"]
                                    for arg in bound))
                self.assertEqual(node["owner"], self.graph.entities[node["anchor"]].parent)

    def test_merge_and_compacted_slots_keep_declared_role_names(self):
        nodes = self.data["physical"]["nodes"]
        launch_part = next(node for node in nodes if node.get("anchor") ==
                           "global.report.article.historicalTests.launch"
                           and node["label"] == "merge_PartOf")
        self.assertEqual([arg["role"] for arg in launch_part["arguments"]],
                         ["composition", "part", "whole"])
        self.assertTrue(launch_part["arguments"][1]["path"].endswith(".missile.dummyPayload"))
        china_says = next(node for node in nodes if node.get("anchor") ==
                          "global.report.article.chineseStatement" and node["label"] == "merge_Says")
        self.assertEqual(china_says["outputRoles"], ["owner", "event", "content"])
        self.assertEqual(china_says["unboundRoles"], ["speaker", "listener"])
        self.assertEqual(len(china_says["outputs"]), 3)

    def test_quote_and_hypothetical_ownership_is_preserved(self):
        nodes = self.data["physical"]["nodes"]
        carried = [node for node in nodes if node["label"] == "merge_Carries"]
        self.assertEqual(len(carried), 1)
        self.assertTrue(carried[0]["anchor"].endswith(".missile.capability"))
        routine = [node for node in nodes if node["label"] == "merge_IsOrdinary"]
        self.assertEqual(len(routine), 1)
        self.assertTrue(routine[0]["owner"].endswith(".chineseStatement.content"))
        self.assertFalse(any(node["label"] == "merge_IsDangerous" and node.get("owner") == "global"
                             for node in nodes))

    def test_html_rebuild_is_deterministic_offline_and_does_not_change_source(self):
        with tempfile.TemporaryDirectory(prefix="missile-diagram-") as directory:
            target = Path(directory) / "diagram.html"
            with contextlib.redirect_stdout(io.StringIO()):
                build(target)
            self.assertEqual(target.read_bytes(), PAGE.read_bytes())
        self.assertEqual(SOURCE.read_text(), self.source)
        self.assertNotRegex(self.html, r'<script[^>]+src=')
        self.assertNotRegex(self.html, r'<link[^>]+href=["\']https?://')
        self.assertNotIn("fetch(", self.html)


class ViewReaderTests(unittest.TestCase):
    def test_views_create_no_entities_and_repeated_bindings_are_idempotent(self):
        graph = parse_view_graph(EXAMPLE)
        self.assertEqual(len(graph.entities), 5)
        self.assertEqual(graph.views, 1)
        applications = [app for app in graph.applications.values() if app.name == "merge_Builds"]
        self.assertEqual(len(applications), 1)
        self.assertEqual(applications[0].bindings, {
            "builder": "global.construction.builder",
            "construction": "global.construction.setting.house",
        })
        self.assertEqual(parse_view_graph(EXAMPLE.replace(
            ".builder @merge_Builds.builder;",
            ".builder @merge_Builds.builder;\n.builder @merge_Builds.builder;",
        )).diagram()["nodes"], graph.diagram()["nodes"])

    def test_bracketed_view_does_not_reorder_or_create_members(self):
        source = EXAMPLE.replace("construction @merge_Builds {", "construction @merge_Builds [", 1)
        source = source.replace("    }\n    view", "    ]\n    view", 1)
        graph = parse_view_graph(source)
        with_bracket_view = source.replace(
            "view global.construction @merge_Builds {",
            "view global.construction @merge_Builds [",
        ).replace("    }\n}", "    ]\n}")
        self.assertEqual(graph.diagram(), parse_view_graph(with_bracket_view).diagram())
        members = graph.members["global.construction"]
        self.assertEqual(members, ["global.construction.builder", "global.construction.setting"])
        indices = [graph.entities[member].member_index for member in members]
        self.assertEqual(indices, [0, 1])

    def test_invalid_bindings_and_old_constructs_fail_explicitly(self):
        examples = {
            "no witness in this view": EXAMPLE.replace(".builder @merge_Builds.builder;", ""),
            "conflicting role": EXAMPLE.replace("@merge_Builds.construction;", "@merge_Builds.builder;"),
            "duplicate participant": EXAMPLE.replace(".setting.house", ".builder"),
            "unknown role": EXAMPLE.replace("@merge_Builds.construction;", "@merge_Builds.unknown;"),
            "first role": EXAMPLE.replace("@merge_Builds.construction;", "@merge_Builds.event;"),
            "forward target": EXAMPLE.replace(".setting.house", ".setting.unknown"),
            "ordinary multi header": "import merge; global { node x @merge_Builds; }",
            "empty map": "import merge; global { x @merge_Builds {} }",
            "reference declaration": "import merge; global { node x; ref(global.x) y; }",
            "explicit call unsupported": "import merge; global { node x; merge_IsPerson(x); }",
            "unimported relation": "global { node x @merge_IsPerson; }",
            "view declaration": EXAMPLE.replace(".setting.house @merge_Builds.construction;", "node x;"),
            "view unary row": EXAMPLE.replace(".setting.house @merge_Builds.construction;",
                                             ".setting.house @merge_IsPerson;"),
            "external target": EXAMPLE.replace("global {", "global { node outside;", 1)
                                      .replace(".setting.house", "global.outside"),
            "wrong view owner": EXAMPLE.replace("global.construction @merge_Builds {",
                                                "global.construction.setting @merge_Builds {"),
            "ordinary view target": EXAMPLE.replace("view global.construction", "view global.construction.builder"),
            "duplicate node": "import merge; global { node x; node x; }",
            "invalid role payload": EXAMPLE.replace("@merge_Builds.builder;", '@merge_Builds.builder("bad");'),
            "invalid relation payload": 'import merge; global { node x @merge_IsPerson("bad"); }',
        }
        for label, source in examples.items():
            with self.subTest(case=label), self.assertRaises(ValueError):
                parse_view_graph(source)

    def test_header_can_be_completed_by_a_later_view(self):
        graph = parse_view_graph("""import merge; global {
            event @merge_Builds { node house; }
            view global.event @merge_Builds { .house @merge_Builds.construction; }
        }""")
        relation = next(node for node in graph.diagram()["nodes"] if node["kind"] == "relation")
        self.assertEqual(relation["outputRoles"], ["owner", "event", "construction"])
        self.assertEqual(relation["unboundRoles"], ["builder", "place"])

    def test_nested_same_relation_cannot_capture_outer_bindings(self):
        valid = """import merge; global {
            outer @merge_Builds {
                node builder @merge_Builds.builder;
                inner @merge_Builds { node house @merge_Builds.construction; }
            }
        }"""
        graph = parse_view_graph(valid)
        outer = graph.applications["global.outer", "merge_Builds"]
        inner = graph.applications["global.outer.inner", "merge_Builds"]
        self.assertEqual(set(outer.bindings), {"builder"})
        self.assertEqual(set(inner.bindings), {"construction"})
        invalid = valid.replace("inner @merge_Builds", "inner")
        with self.assertRaisesRegex(ValueError, "immediately owning header"):
            parse_view_graph(invalid)

    def test_root_cannot_be_a_view_anchor(self):
        with self.assertRaisesRegex(ValueError, "parent"):
            parse_view_graph("import merge; global { view global @merge_IsArticle {} }")

    def test_unary_view_is_noncreating(self):
        graph = parse_view_graph("import merge; global { x {} view global.x @merge_IsArticle {} }")
        self.assertEqual(len(graph.entities), 2)
        self.assertEqual(len(graph.applications), 1)
        self.assertEqual(graph.views, 1)

    def test_payload_merging_missing_equal_empty_and_conflicting(self):
        with tempfile.TemporaryDirectory(prefix="view-payload-") as directory:
            root = Path(directory)
            world = root / "Demo"
            world.mkdir()
            (world / "definitions.rel").write_text("Relation R(val|anchor,left,right);")
            registry = WorldRegistry(root)
            prefix = 'import Demo; global { event @Demo_R { node left @Demo_R.left; } '
            valid = prefix + 'view global.event @Demo_R("") { .left @Demo_R.left; } }'
            graph = parse_view_graph(valid, registry)
            self.assertEqual(next(iter(graph.applications.values())).payload, "")
            same = valid[:-1] + 'view global.event @Demo_R("") { .left @Demo_R.left; } }'
            self.assertEqual(len(parse_view_graph(same, registry).applications), 1)
            conflict = valid[:-1] + 'view global.event @Demo_R("different") { .left @Demo_R.left; } }'
            with self.assertRaisesRegex(ValueError, "Conflicting payload"):
                parse_view_graph(conflict, registry)


if __name__ == "__main__":
    unittest.main()
