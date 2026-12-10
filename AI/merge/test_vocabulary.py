import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from nod.language import LanguageError

from AI.nod_lan.semantic_graph import parse_rel
from AI.worlds import DEFAULT_REGISTRY

from . import build_index
from .vocabulary import ALLOWED_PAYLOADS, ROOT, descriptions, merged_world


class MergedVocabularyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = merged_world()
        cls.manifest = json.loads((ROOT / "migration.json").read_text())

    def test_only_merged_world_is_registered(self):
        worlds = DEFAULT_REGISTRY.worlds()
        self.assertIn("merge", worlds)
        self.assertNotIn("News", worlds)
        self.assertNotIn("TinyStory", worlds)
        self.assertFalse(self.world.imports)
        self.assertFalse(self.world.rules)
        self.assertEqual(len(self.world.signatures), 3586)
        self.assertEqual(len(descriptions(self.world)), len(self.world.signatures))

    def test_every_former_signature_has_an_explicit_migration(self):
        mappings = self.manifest["mappings"]
        self.assertEqual(len(mappings), 3793)
        self.assertEqual(sum(name.startswith("News_") for name in mappings), 1948)
        self.assertEqual(sum(name.startswith("TinyStory_") for name in mappings), 1845)
        for source, mapping in mappings.items():
            with self.subTest(source=source):
                targets = mapping.get("targets", [mapping.get("target")])
                self.assertTrue(targets)
                self.assertTrue(all(target in self.world.signatures for target in targets))
                if "targets" in mapping:
                    self.assertTrue(all(target.endswith("Name") for target in targets))
                    continue
                signature = self.world.signatures[mapping["target"]]
                if mapping["roles"]:
                    self.assertEqual(set(mapping["roles"]), set(mapping["old_roles"]))
                    self.assertEqual(set(mapping["roles"].values()), set(signature.roles))
                else:
                    self.assertTrue(mapping["old_payload"])
                    self.assertFalse(signature.payload)
                    self.assertGreater(len(signature.roles), 1)

    def test_equivalent_concepts_share_one_canonical_declaration(self):
        groups = (
            ("News_IsPerson", "TinyStory_IsPerson"),
            ("News_IsInfant", "TinyStory_IsBaby"),
            ("News_IsPhysician", "TinyStory_IsDoctor"),
            ("News_IsRepaired", "TinyStory_IsFixed"),
            ("News_IsLarge", "TinyStory_IsBig"),
            ("News_IsEvent", "TinyStory_Event"),
            ("News_IsState", "TinyStory_State"),
            ("News_IsProcess", "TinyStory_Process"),
            ("News_IsQuestion", "TinyStory_Question"),
            ("News_IsEpisode", "TinyStory_Episode"),
            ("News_IsRecommendation", "TinyStory_Advice"),
            ("News_ConditionFor", "TinyStory_Condition"),
            ("News_ChangesFromTo", "TinyStory_ChangesState"),
            ("News_Attributes", "TinyStory_AttributedTo"),
            ("News_SupportsClaim", "TinyStory_Evidence"),
            ("News_MemberOf", "TinyStory_MemberOf"),
            ("News_GreaterThan", "TinyStory_MoreThan"),
            ("News_EqualTo", "TinyStory_EqualAmount"),
            ("TinyStory_Repeated", "TinyStory_Repeatedly"),
        )
        for first, second in groups:
            with self.subTest(first=first, second=second):
                self.assertEqual(self.manifest["mappings"][first]["target"],
                                 self.manifest["mappings"][second]["target"])
        mapping = self.manifest["mappings"]["TinyStory_Evidence"]
        self.assertEqual(mapping["roles"], {"evidence": "support", "claim": "claim", "source": "evidence"})
        self.assertNotIn("merge_IsDoctor", self.world.signatures)
        self.assertNotIn("merge_Event", self.world.signatures)
        self.assertNotIn("merge_ChangesState", self.world.signatures)

    def test_homonyms_and_more_specific_frames_remain_distinct(self):
        names = ("IsPatient", "IsStable", "IsCooperative", "IsCricket", "IsSentence",
                 "IsParcel", "IsDuty", "IsCaptain", "IsTrack", "IsSeason", "IsOil",
                 "IsMarket", "IsRadio", "IsTelevision", "IsTransparent", "IsOpaque",
                 "Builds", "Arrives", "Harvests", "Performs", "Rescues", "Scores", "Travels")
        for name in names:
            with self.subTest(name=name):
                self.assertNotEqual(self.manifest["mappings"]["News_" + name]["target"],
                                    self.manifest["mappings"]["TinyStory_" + name]["target"])
        self.assertEqual(self.world.signatures["merge_Builds"].roles,
                         ("event", "builder", "construction"))
        self.assertEqual(self.world.signatures["merge_BuildsAt"].roles,
                         ("construction", "builder", "asset", "place"))

    def test_only_approved_value_relations_accept_payloads(self):
        actual = {name for name, signature in self.world.signatures.items() if signature.payload}
        self.assertEqual(actual, ALLOWED_PAYLOADS)
        samples = {
            "Time": "12:30:00+08:00", "DateTime": "2026-12-09T12:30:00+08:00",
            "Number": "3.2", "PersonName": "Mira", "OrganizationName": "Example Works",
            "CountryName": "Singapore", "CityName": "Singapore", "PlaceName": "Example harbor",
        }
        for local, value in samples.items():
            with self.subTest(relation=local):
                graph = parse_rel(f'import merge;global{{node x @merge_{local}("{value}");}}')
                self.assertEqual(next(iter(graph.relations)).payload, value)
        for local in ("Name", "Text", "Title", "SourceId", "Url", "Language", "Unit",
                      "Code", "License", "PublishedAt", "UpdatedAt", "Alias"):
            with self.subTest(relation=local), self.assertRaises(LanguageError):
                parse_rel(f'import merge;global{{node x @merge_{local}("arbitrary prose");}}')

    def test_structural_units_and_counted_kinds_preserve_meaning(self):
        for corpus, filename, unit in (
            ("news", "02_forecast_and_measurement.rel", "IsPercentUnit"),
            ("news", "04_proposed_acquisition.rel", "IsUsDollar"),
            ("news", "05_climate_target_and_change.rel", "IsTonne"),
            ("tinystory", "06_reflexive_and_quantity.rel", "IsCookie"),
        ):
            source = ROOT.parent / corpus / "examples" / filename
            graph = parse_rel(source.read_text())
            self.assertTrue(any(fact.name == "merge_" + unit for fact in graph.relations))
            self.assertTrue(any(fact.name in {"merge_Unit", "merge_CountsKind"} for fact in graph.relations))

    def test_all_existing_stories_round_trip_in_three_notations_without_inference(self):
        paths = sorted((ROOT.parent / "tinystory" / "stories").glob("*.u+"))
        self.assertEqual(len(paths), 3)
        for source in paths:
            with self.subTest(story=source.name):
                text = source.read_text()
                self.assertNotRegex(text, r"(?:News|TinyStory)_|import (?:News|TinyStory);")
                graph = parse_rel(text)
                graph.snapshot()
                before = set(graph.relations)
                graph.decorate()
                self.assertEqual(before, set(graph.relations))
                for rendered, notation in ((graph.render(), "u+"),
                                           (graph.render(annotated=False), "u+"),
                                           (graph.explicit_u(), "u")):
                    other = parse_rel(rendered, notation=notation)
                    self.assertEqual(graph.entities, other.entities)
                    self.assertEqual(graph.members, other.members)
                    self.assertEqual(before, set(other.relations))
                for fact in graph.relations:
                    if fact.payload is not None:
                        self.assertIn(fact.name, ALLOWED_PAYLOADS)

    def test_partial_date_and_organization_aliases_are_structural(self):
        graph = parse_rel((ROOT.parent / "tinystory/stories/singapore_glasses_review.u+").read_text())
        payloads = {fact.payload for fact in graph.relations if fact.payload is not None}
        self.assertTrue({"Singapore", "MHA", "MDDI", "9"} <= payloads)
        self.assertNotIn("Wednesday", payloads)
        self.assertNotIn("December 9", payloads)
        names = {fact.name for fact in graph.relations}
        self.assertTrue({"merge_IsWednesday", "merge_IsDecember", "merge_DayOfMonth",
                         "merge_MonthOf", "merge_Alias"} <= names)
        self.assertNotIn("merge_DateTime", names)

    def test_indexes_are_reproducible_and_contain_both_corpus_readings(self):
        with tempfile.TemporaryDirectory(prefix="merge-repro-") as directory:
            target = Path(directory)
            with contextlib.redirect_stdout(io.StringIO()):
                summary = build_index.build(target)
            for name in ("vocabulary-index.csv", "vocabulary-summary.json"):
                self.assertEqual((target / name).read_bytes(), (ROOT / name).read_bytes(), name)
        self.assertEqual(summary["definitions"], len(self.world.signatures))
        self.assertEqual(summary["payload_definitions"], 8)
        self.assertEqual(summary["mapped_source_definitions"], 3793)
        with (ROOT / "vocabulary-index.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual({row["relation"] for row in rows}, set(self.world.signatures))
        for row in rows:
            self.assertIn("news_term:tokens:blocks", row)
            self.assertIn("story_term:tokens:documents", row)


if __name__ == "__main__":
    unittest.main()
