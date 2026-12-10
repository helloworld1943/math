import contextlib
import hashlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

from AI.merge.vocabulary import ALLOWED_PAYLOADS
from AI.nod_lan.semantic_graph import parse_rel

from .build_missile_diagram import PAGE, SOURCE, build


class MissileDiagramTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text()
        cls.graph = parse_rel(cls.source)
        cls.html = PAGE.read_text()
        match = re.search(r'<script id="story-data" type="application/json">([\s\S]*?)</script>', cls.html)
        if match is None:
            raise AssertionError("Missing embedded story data")
        cls.data = json.loads(match[1])

    def test_program_uses_meaningful_names_and_unchanged_relation_count(self):
        self.assertNotRegex(self.source, r"\bx\d+\b")
        self.assertNotIn("//", self.source)
        self.assertEqual(self.graph.imports, ("merge",))
        self.assertEqual(len(self.graph.relations), 227)
        names = [identity.split(".")[-1] for identity in self.graph.entities]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("global.article.missileLaunch", self.graph.entities)
        self.assertIn("global.australianGovernment", self.graph.entities)
        for fact in self.graph.relations:
            if fact.payload is not None:
                self.assertIn(fact.name, ALLOWED_PAYLOADS)

    def test_graph_round_trips_with_refs_and_scopes_preserved(self):
        self.graph.snapshot()
        for text, notation in ((self.graph.render(), "u+"),
                               (self.graph.render(annotated=False), "u+"),
                               (self.graph.explicit_u(), "u")):
            with self.subTest(notation=notation):
                other = parse_rel(text, notation=notation)
                self.assertEqual(self.graph.entities, other.entities)
                self.assertEqual(self.graph.members, other.members)
                self.assertEqual(set(self.graph.relations), set(other.relations))

    def test_html_contains_the_exact_source_and_authoritative_physical_graph(self):
        self.assertEqual(self.data["source"], self.source)
        self.assertEqual(self.data["sha256"], hashlib.sha256(self.source.encode()).hexdigest())
        self.assertEqual(self.data["physical"], self.graph.diagram())
        self.assertEqual(len(self.data["physical"]["nodes"]), 515)
        self.assertEqual(self.data["physical"]["edges"], 1056)
        self.assertNotIn("overview", self.data)

    def test_every_physical_output_slot_has_exactly_one_edge(self):
        nodes = {node["id"]: node for node in self.data["physical"]["nodes"]}
        expected = [
            {"id": f"{node['id']}:{slot}", "source": node["id"],
             "target": target, "slot": slot, "role": node["outputRoles"][slot]}
            for node in self.data["physical"]["nodes"]
            for slot, target in enumerate(node["outputs"])
        ]
        self.assertEqual(self.data["edges"], expected)
        self.assertEqual(len({edge["id"] for edge in self.data["edges"]}), len(expected))
        for edge in self.data["edges"]:
            self.assertIn(edge["source"], nodes)
            self.assertIn(edge["target"], nodes)

    def test_reference_nodes_are_never_collapsed_into_their_targets(self):
        nodes = self.data["physical"]["nodes"]
        refs = [node for node in nodes if node.get("entityKind") == "ref"]
        self.assertEqual(len(refs), sum(entity.target is not None
                                       for entity in self.graph.entities.values()))
        by_symbol = {node["symbol"]: node for node in nodes if "symbol" in node}
        edge_map = {(edge["source"], edge["slot"]): edge for edge in self.data["edges"]}
        for node in refs:
            target = self.graph.entities[node["symbol"]].target
            self.assertNotEqual(node["id"], by_symbol[target]["id"])
            self.assertEqual(node["outputs"], [node["context"], by_symbol[target]["id"]])
            self.assertEqual(node["outputRoles"], ["owner", "reference"])
            self.assertEqual(edge_map[node["id"], 1]["target"], by_symbol[target]["id"])

    def test_relation_slots_point_to_actual_refs_not_resolved_referents(self):
        nodes = self.data["physical"]["nodes"]
        by_symbol = {node["symbol"]: node for node in nodes if "symbol" in node}
        for node in nodes:
            if node["kind"] != "relation":
                continue
            self.assertEqual(node["outputs"][0], by_symbol[node["owner"]]["id"])
            self.assertEqual(node["outputRoles"][0], "owner")
            for slot, argument in enumerate(node["arguments"], 1):
                self.assertEqual(node["outputs"][slot], by_symbol[argument["path"]]["id"])
                self.assertEqual(node["outputRoles"][slot], argument["role"])

    def test_distinct_references_to_the_same_entity_remain_separate(self):
        nodes = self.data["physical"]["nodes"]
        targets = {}
        for node in nodes:
            if node.get("referenceTarget") is not None:
                targets.setdefault(node["referenceTarget"], []).append(node["id"])
        repeated_targets = {target: sources for target, sources in targets.items() if len(sources) > 1}
        self.assertTrue(repeated_targets)
        for target, sources in repeated_targets.items():
            links = [edge for edge in self.data["edges"]
                     if edge["role"] == "reference" and edge["target"] == target]
            self.assertEqual({edge["source"] for edge in links}, set(sources))
            self.assertEqual(len(links), len(sources))

    def test_quote_and_capability_facts_are_not_promoted_to_global_entities(self):
        facts = [node for node in self.data["physical"]["nodes"] if node["kind"] == "relation"]
        carried = [fact for fact in facts if fact["label"] == "merge_Carries"]
        self.assertEqual(len(carried), 1)
        self.assertIn(".hypotheticalCapability", carried[0]["owner"])
        routine = [fact for fact in facts if fact["label"] == "merge_IsOrdinary"]
        self.assertEqual(len(routine), 1)
        self.assertIn(".chineseStatement.chineseStatementContent", routine[0]["owner"])
        self.assertFalse(any(fact["label"] == "merge_IsDangerous" and fact["owner"] == "global"
                             for fact in facts))

    def test_html_rebuild_is_deterministic_and_offline(self):
        with tempfile.TemporaryDirectory(prefix="missile-diagram-") as directory:
            target = Path(directory) / "diagram.html"
            with contextlib.redirect_stdout(io.StringIO()):
                build(target)
            self.assertEqual(target.read_bytes(), PAGE.read_bytes())
        self.assertNotRegex(self.html, r'<script[^>]+src=')
        self.assertNotRegex(self.html, r'<link[^>]+href=["\']https?://')
        self.assertNotIn("fetch(", self.html)


if __name__ == "__main__":
    unittest.main()
