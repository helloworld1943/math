import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from . import build_index
from .vocabulary import (
    ALLOWED_PAYLOADS, GRAMMAR_MODEL, ROOT, binding_contract, descriptions,
    merged_world, migration_sources,
)


class PartialRoleSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = merged_world()
        cls.manifest = json.loads((ROOT / "migration.json").read_text())
        cls.revision = cls.manifest["partial_role_revision"]
        cls.readings = descriptions(cls.world)

    def test_exact_counts_and_no_missing_comments(self):
        self.assertEqual(len(self.world.signatures), 3574)
        self.assertEqual(set(self.readings), set(self.world.signatures))
        self.assertFalse(self.world.imports)
        self.assertFalse(self.world.rules)
        self.assertEqual(self.revision["previous_definitions"], 3586)
        self.assertEqual(self.revision["removed_declarations"], 12)
        self.assertEqual(self.revision["consolidated_families"], 12)
        for signature in self.world.signatures.values():
            with self.subTest(relation=signature.name):
                self.assertEqual(len(signature.roles), len(set(signature.roles)))
                self.assertGreater(len(self.readings[signature.name][1]), 20)
                self.assertTrue(signature.roles)
        for source in self.world.files:
            if source.stat().st_size:
                self.assertIn("partial-role", source.read_text().splitlines()[0])

    def test_all_historical_targets_and_composed_roles_are_valid(self):
        self.assertEqual(len(self.manifest["mappings"]), 3793)
        for collection in (self.manifest["mappings"], self.revision["mappings"]):
            for source, mapping in collection.items():
                with self.subTest(source=source):
                    targets = mapping.get("targets", [mapping.get("target")])
                    self.assertTrue(all(target in self.world.signatures for target in targets))
                    if "targets" in mapping:
                        self.assertTrue(all(target.endswith("Name") for target in targets))
                        continue
                    target = self.world.signatures[mapping["target"]]
                    if mapping["roles"]:
                        self.assertEqual(set(mapping["roles"]), set(mapping["old_roles"]))
                        self.assertLessEqual(set(mapping["roles"].values()), set(target.roles))
                        self.assertEqual(len(mapping["roles"].values()),
                                         len(set(mapping["roles"].values())))
                        self.assertEqual(mapping["roles"][mapping["old_roles"][0]], target.roles[0])
                    else:
                        self.assertTrue(mapping["old_payload"])
                        self.assertFalse(target.payload)

    def test_expected_role_extension_families_share_one_canonical_name(self):
        pairs = {
            "BuildsAt": "Builds", "ArrivesAtTime": "Arrives",
            "HarvestsQuantity": "Harvests", "PerformsAt": "Performs",
            "RescuesAt": "Rescues", "ScoresInMatch": "Scores",
            "TravelsBetween": "Travels", "AnnouncesTo": "Announces",
            "ClarifiesTo": "Clarifies", "ExplainsBySource": "Explains",
            "Tells": "Says", "PlaysWith": "Plays",
        }
        for old, canonical in pairs.items():
            with self.subTest(old=old):
                self.assertNotIn("merge_" + old, self.world.signatures)
                self.assertIn("merge_" + canonical, self.world.signatures)
                self.assertEqual(self.revision["mappings"]["merge_" + old]["target"],
                                 "merge_" + canonical)
        self.assertEqual(self.world.signatures["merge_Builds"].roles,
                         ("event", "builder", "construction", "place"))
        self.assertEqual(self.world.signatures["merge_Says"].roles,
                         ("event", "speaker", "listener", "content"))
        scores = self.world.signatures["merge_Scores"]
        self.assertIn("point", scores.roles)
        self.assertIn("quantity", scores.roles)
        self.assertEqual(self.manifest["mappings"]["News_Builds"]["roles"]["asset"], "construction")
        self.assertEqual(self.manifest["mappings"]["TinyStory_Tells"]["target"], "merge_Says")
        self.assertEqual(self.manifest["mappings"]["News_Scores"]["roles"]["quantity"], "quantity")
        self.assertEqual(self.manifest["mappings"]["TinyStory_Scores"]["roles"]["point"], "point")

    def test_distinct_senses_attitudes_and_modifiers_survive(self):
        names = {
            "IsPatient", "IsPatientDisposition", "IsCricket", "IsCricketSport",
            "IsStable", "IsAnimalStable", "IsPetroleum", "IsCookingOil",
            "IsLegalSentence", "IsSentence", "Believes", "Reports", "Quotes",
            "Alleges", "Says", "Plans", "Intends", "ProposesAcquisition", "Acquires",
            "SearchesForMissing", "Searches", "CreatesWork", "ManufacturesFor",
            "Produces", "HasTheme", "OccursWhen", "HasDestination", "Corefers",
        }
        self.assertTrue({"merge_" + name for name in names} <= self.world.signatures.keys())
        self.assertIn("semantic coreference", self.readings["merge_Corefers"][1])

    def test_eight_payload_relations_and_partial_contract(self):
        actual = {name for name, signature in self.world.signatures.items() if signature.payload}
        self.assertEqual(actual, ALLOWED_PAYLOADS)
        for signature in self.world.signatures.values():
            anchor, roles, model = binding_contract(signature)
            if len(signature.roles) == 1:
                self.assertEqual((anchor, roles, model), ("", "", "unary-target"))
            else:
                self.assertEqual(anchor, signature.roles[0])
                self.assertEqual(roles.split(","), list(signature.roles[1:]))
                self.assertEqual(model, GRAMMAR_MODEL)
        self.assertFalse(self.revision["runtime_migrated"])
        self.assertFalse(self.revision["programs_migrated"])

    def test_removed_names_remain_lexical_origins_not_declarations(self):
        origins = migration_sources()
        self.assertIn("BuildsAt", origins["merge_Builds"])
        self.assertIn("Tells", origins["merge_Says"])
        self.assertNotIn("merge_Tells", self.world.signatures)

    def test_all_indexes_are_reproducible_with_explicit_binding_metadata(self):
        from AI.news.build_index import build as news_build
        from AI.tinystory import build_index as story_index
        from unittest.mock import patch

        with tempfile.TemporaryDirectory(prefix="partial-schema-") as directory:
            root = Path(directory)
            with contextlib.redirect_stdout(io.StringIO()):
                for corpus in ("news", "tinystory"):
                    destination = root / corpus
                    destination.mkdir()
                    if corpus == "news":
                        news_build(destination)
                    else:
                        analysis = (ROOT.parent / corpus / "corpus-analysis.json").read_bytes()
                        (destination / "corpus-analysis.json").write_bytes(analysis)
                        with patch.object(story_index, "ROOT", destination):
                            story_index.build()
                    self.compare_index(destination, ROOT.parent / corpus)
                summary = build_index.build(root / "merge")
                self.compare_index(root / "merge", ROOT)
        self.assertEqual(summary["grammar_model"], GRAMMAR_MODEL)
        self.assertEqual(summary["definitions"], 3574)
        self.assertFalse(summary["runtime_migrated"])
        self.assertFalse(summary["programs_migrated"])
        self.assertFalse(summary["multi_role_binding_policy"]["reference_nodes"])

    def compare_index(self, generated, saved):
        for name in ("vocabulary-index.csv", "vocabulary-summary.json"):
            self.assertEqual((generated / name).read_bytes(), (saved / name).read_bytes(), str(saved / name))
        with (generated / "vocabulary-index.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual({row["relation"] for row in rows}, set(self.world.signatures))
        self.assertEqual(len(rows), len(self.world.signatures))
        for row in rows:
            contract = binding_contract(self.world.signatures[row["relation"]])
            self.assertEqual((row["anchor_role"], row["bindable_roles"], row["binding_model"]), contract)


if __name__ == "__main__":
    unittest.main()
