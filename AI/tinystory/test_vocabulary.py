import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nod.language import LanguageError

from AI.nod_lan.semantic_graph import parse_rel
from AI.worlds import DEFAULT_REGISTRY

from . import build_index
from .scan import scan


ROOT = Path(__file__).parent


class VocabularyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = DEFAULT_REGISTRY.world("merge")
        cls.analysis = json.loads((ROOT / "corpus-analysis.json").read_text())

    def test_registered_world_has_requested_number_of_distinct_fixed_signatures(self):
        bundle = DEFAULT_REGISTRY.bundle(("merge",))
        self.assertGreaterEqual(len(bundle.public), 3000)
        self.assertLessEqual(len(bundle.public), 4000)
        self.assertEqual(len(bundle.public), len(self.world.signatures))
        self.assertEqual(len(self.world.files), 32)
        self.assertFalse(bundle.rules)
        self.assertFalse(self.world.imports)
        for signature in self.world.signatures.values():
            with self.subTest(signature=signature.name):
                self.assertGreater(len(signature.roles), 0)
                self.assertEqual(len(signature.roles), len(set(signature.roles)))
                self.assertNotIn("val", signature.roles)
        for path in self.world.files:
            self.assertNotIn("<!", path.read_text())

    def test_every_definition_supports_annotations_expansion_and_physical_slots(self):
        declarations = ["import merge;", "global {"]
        for index, signature in enumerate(self.world.signatures.values()):
            annotation = "@" + signature.name + ('("sample")' if signature.payload else "")
            if len(signature.roles) == 1:
                declarations.append(f"node item{index} {annotation};")
            else:
                declarations.append(f"group{index} {annotation} {{")
                for position, role in enumerate(signature.roles[1:]):
                    declarations.append(f"node member{position} @{signature.name}.{role};")
                declarations.append("}")
        declarations.append("}")
        graph = parse_rel("\n".join(declarations))
        self.assertEqual(len(graph.relations), len(self.world.signatures))
        graph.snapshot()
        for text, notation in ((graph.render(), "u+"), (graph.render(annotated=False), "u+"),
                               (graph.explicit_u(), "u")):
            other = parse_rel(text, notation=notation)
            self.assertEqual(graph.entities, other.entities)
            self.assertEqual(graph.members, other.members)
            self.assertEqual(set(graph.relations), set(other.relations))

    def test_all_original_examples_round_trip_without_computation(self):
        paths = sorted((ROOT / "examples").glob("*.rel"))
        self.assertEqual(len(paths), 6)
        for path in paths:
            with self.subTest(example=path.name):
                graph = parse_rel(path.read_text())
                graph.snapshot()
                before = set(graph.relations)
                graph.decorate()
                self.assertEqual(set(graph.relations), before)
                self.assertFalse(graph.derived)
                for text, notation in ((graph.render(), "u+"), (graph.render(annotated=False), "u+"),
                                       (graph.explicit_u(), "u")):
                    other = parse_rel(text, notation=notation)
                    self.assertEqual(other.entities, graph.entities)
                    self.assertEqual(other.members, graph.members)
                    self.assertEqual(set(other.relations), before)

    def example(self, filename):
        return parse_rel((ROOT / "examples" / filename).read_text())

    def test_shared_event_modifiers_need_no_event_wrapper(self):
        graph = self.example("02_belief_and_discovery.rel")
        finding = next(rel for rel in graph.relations if rel.name == "merge_Finds")
        location = next(rel for rel in graph.relations if rel.name == "merge_OccursAt")
        self.assertEqual(finding.arguments[0], location.arguments[0])
        self.assertEqual(finding.arguments[0], "global.discovery")
        self.assertEqual(graph.entities[location.arguments[1]].target, "global.box")

    def test_belief_negation_and_state_content_do_not_leak_into_global_facts(self):
        graph = self.example("02_belief_and_discovery.rel")
        empty = next(rel for rel in graph.relations if rel.name == "merge_IsEmpty")
        self.assertEqual(empty.owner, "global.belief.content")
        self.assertNotEqual(empty.arguments, ("global.box",))
        graph = self.example("05_dialogue_and_negation.rel")
        eating = next(rel for rel in graph.relations if rel.name == "merge_Eats")
        self.assertEqual(eating.owner, "global.report.content")
        self.assertTrue(any(rel.name == "merge_Negated" and rel.arguments == (eating.owner,)
                            for rel in graph.relations))
        graph = self.example("03_scoped_change.rel")
        moods = [rel for rel in graph.relations if rel.name in {"merge_IsSad", "merge_IsHappy"}]
        self.assertEqual(len(moods), 2)
        self.assertNotEqual(moods[0].owner, moods[1].owner)
        self.assertTrue(all(graph.entities[rel.arguments[0]].target == "global.ivo" for rel in moods))

    def test_goal_has_no_unscoped_completed_building_or_boat(self):
        graph = self.example("04_goal_and_help.rel")
        building = next(rel for rel in graph.relations if rel.name == "merge_Builds")
        self.assertEqual(building.owner, "global.intention.desired")
        self.assertTrue(any(rel.name == "merge_Hypothetical" and rel.arguments == (building.owner,)
                            for rel in graph.relations))
        boat = next(rel for rel in graph.relations if rel.name == "merge_IsBoat")
        self.assertTrue(boat.arguments[0].startswith(building.owner + "."))
        self.assertFalse(any(rel.name == "merge_Completed" for rel in graph.relations))

    def test_repeated_referent_has_two_distinct_role_refs(self):
        graph = self.example("06_reflexive_and_quantity.rel")
        hug = next(rel for rel in graph.relations if rel.name == "merge_Hugs")
        first, second = hug.arguments[1:]
        self.assertNotEqual(first, second)
        self.assertEqual(graph.entities[first].target, "global.child")
        self.assertEqual(graph.entities[first].target, graph.entities[second].target)

    def test_canonical_vocabulary_does_not_duplicate_synonyms_and_inverse_roles(self):
        for name in ("IsBunny", "IsBiscuit", "After", "BelongsTo", "Receives", "Borrows",
                     "SmallerThan", "Resembles"):
            self.assertNotIn("merge_" + name, self.world.signatures)
        self.assertEqual(build_index.ALIASES["IsRabbit"], ("rabbit", "rabbits", "bunny", "bunnies"))
        self.assertNotEqual(self.world.signatures["merge_IsOrange"],
                            self.world.signatures["merge_IsOrangeColored"])

    def test_missing_import_unknown_relation_and_nonlocal_role_fail(self):
        for text in (
            "global{node x @merge_IsChild;}",
            "import merge;global{node x @merge_NotDeclared;}",
            "import merge;global{node a;node b;pair{} merge_FriendOf(pair,a,b);}",
        ):
            with self.subTest(source=text), self.assertRaises(LanguageError):
                parse_rel(text)

    def test_scan_manifest_covers_all_files_and_records_consistently(self):
        files = self.analysis["files"]
        dataset = ROOT.parents[1] / "TinyStories_all_data"
        self.assertEqual({row["file"] for row in files}, {path.name for path in dataset.glob("*.json")})
        self.assertEqual(len(files), 50)
        self.assertEqual(sum(row["stories"] for row in files), self.analysis["stories"])
        self.assertEqual(self.analysis["stories"], 4_967_871)
        self.assertEqual(sum(self.analysis["source_counts"].values()), self.analysis["stories"])
        self.assertEqual(sum(self.analysis["word_counts"].values()), self.analysis["story_tokens"])
        for row in files:
            self.assertEqual(len(row["sha256"]), 64)
            self.assertEqual(row["bytes"], (dataset / row["file"]).stat().st_size)
        for term, count in self.analysis["document_counts"].items():
            self.assertLessEqual(count, self.analysis["word_counts"][term])
            self.assertLessEqual(count, self.analysis["stories"])

    def test_index_and_summary_are_reproducible_and_cover_each_definition_once(self):
        with tempfile.TemporaryDirectory(prefix="tinystory-index-") as directory:
            target = Path(directory)
            (target / "corpus-analysis.json").write_text(json.dumps(self.analysis))
            with patch.object(build_index, "ROOT", target), contextlib.redirect_stdout(io.StringIO()):
                build_index.build()
            for name in ("vocabulary-index.csv", "vocabulary-summary.json"):
                self.assertEqual((target / name).read_bytes(), (ROOT / name).read_bytes(), name)
        with (ROOT / "vocabulary-index.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual({row["relation"] for row in rows}, set(self.world.signatures))
        self.assertEqual(len(rows), len(self.world.signatures))


class ScannerTests(unittest.TestCase):
    def test_every_story_is_counted_but_source_text_is_not_exported(self):
        with tempfile.TemporaryDirectory(prefix="tinystory-scan-") as directory:
            root = Path(directory)
            story = "ORIGINAL_FIXTURE_TOKEN: Ada has two red hats."
            row = {"story": story, "instruction": {"words": ["hat"], "features": ["Dialogue"]},
                   "source": "fixture"}
            (root / "data00.json").write_text(json.dumps([row, row]))
            output = root / "analysis.txt"
            with contextlib.redirect_stdout(io.StringIO()):
                scan(root, output)
            result = json.loads(output.read_text())
            self.assertEqual(result["stories"], 2)
            self.assertEqual(result["word_counts"]["hats"], 2)
            self.assertEqual(result["document_counts"]["red"], 2)
            self.assertEqual(result["feature_counts"]["Dialogue"], 2)
            self.assertNotIn(story, output.read_text())
            self.assertNotIn("story", result)

    def test_malformed_records_are_errors_not_silently_skipped(self):
        with tempfile.TemporaryDirectory(prefix="tinystory-invalid-") as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "No JSON"):
                scan(root, root / "result.txt")
            for row in (None, {}, {"story": "text"}, {"story": "text", "instruction": {}}):
                (root / "bad.json").write_text(json.dumps([row]))
                with self.subTest(row=row), self.assertRaises(ValueError):
                    scan(root, root / "result.txt")
                self.assertFalse((root / "result.txt").exists())


if __name__ == "__main__":
    unittest.main()
