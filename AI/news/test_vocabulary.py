import contextlib
import csv
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from nod.language import LanguageError

from AI.nod_lan.semantic_graph import parse_rel
from AI.worlds import DEFAULT_REGISTRY, Signature, World

from . import build_index
from .scan import scan


ROOT = Path(__file__).parent


class VocabularyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = DEFAULT_REGISTRY.world("merge")
        cls.analysis = json.loads((ROOT / "corpus-analysis.json").read_text())

    def test_registered_world_has_requested_distinct_commented_definitions(self):
        bundle = DEFAULT_REGISTRY.bundle(("merge",))
        self.assertGreaterEqual(len(bundle.public), 3000)
        self.assertLessEqual(len(bundle.public), 4000)
        self.assertEqual(len(bundle.public), len(self.world.signatures))
        self.assertEqual(len(self.world.files), 32)
        self.assertFalse(bundle.rules)
        self.assertFalse(self.world.imports)
        readings = build_index.descriptions(self.world)
        self.assertEqual(set(readings), set(bundle.public))
        for signature in self.world.signatures.values():
            with self.subTest(relation=signature.name):
                self.assertGreater(len(signature.roles), 0)
                self.assertEqual(len(signature.roles), len(set(signature.roles)))
                self.assertNotIn("val", signature.roles)
                self.assertGreater(len(readings[signature.name][1]), 20)
        for path in self.world.files:
            self.assertNotIn("<!", path.read_text())

    def test_every_definition_round_trips_in_all_graph_notations(self):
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
            with self.subTest(notation=notation):
                other = parse_rel(text, notation=notation)
                self.assertEqual(graph.entities, other.entities)
                self.assertEqual(graph.members, other.members)
                self.assertEqual(set(graph.relations), set(other.relations))

    def test_original_examples_round_trip_without_inference(self):
        paths = sorted((ROOT / "examples").glob("0[1-5]_*.rel"))
        self.assertEqual(len(paths), 5)
        for path in paths:
            with self.subTest(example=path.name):
                graph = parse_rel(path.read_text())
                graph.snapshot()
                before = set(graph.relations)
                graph.decorate()
                self.assertEqual(set(graph.relations), before)
                self.assertFalse(graph.derived)
                for text, notation in ((graph.render(), "u+"),
                                       (graph.render(annotated=False), "u+"),
                                       (graph.explicit_u(), "u")):
                    other = parse_rel(text, notation=notation)
                    self.assertEqual(graph.entities, other.entities)
                    self.assertEqual(graph.members, other.members)
                    self.assertEqual(before, set(other.relations))

    def example(self, filename):
        return parse_rel((ROOT / "examples" / filename).read_text())

    def test_allegation_and_denial_do_not_become_global_conduct(self):
        graph = self.example("01_attributed_allegation.rel")
        violation = next(rel for rel in graph.relations if rel.name == "merge_Violates")
        self.assertEqual(violation.owner, "global.report.content")
        self.assertTrue(violation.arguments[0].startswith("global.report.content."))
        self.assertFalse(any(rel.name == "merge_Violates" and rel.owner == "global"
                             for rel in graph.relations))
        negated = next(rel for rel in graph.relations if rel.name == "merge_Negated")
        self.assertTrue(negated.arguments[0].startswith("global.denial.content."))
        self.assertEqual(graph.entities[negated.arguments[0]].target, violation.arguments[0])

    def test_forecast_does_not_replace_later_measurement(self):
        graph = self.example("02_forecast_and_measurement.rel")
        forecast = next(rel for rel in graph.relations if rel.name == "merge_ForecastsIndicator")
        measurement = next(rel for rel in graph.relations if rel.name == "merge_ReportsIndicator")
        self.assertEqual(forecast.arguments[0], "global.forecast")
        self.assertEqual(forecast.arguments[-1], "global.forecast.value")
        self.assertEqual(graph.entities[measurement.arguments[-1]].target, "global.measuredValue")
        self.assertTrue(any(rel.name == "merge_Possible" and rel.arguments == (forecast.arguments[-1],)
                            for rel in graph.relations))
        location = next(rel for rel in graph.relations if rel.name == "merge_OccursAt")
        self.assertEqual(forecast.arguments[0], location.arguments[0])

    def test_charge_is_not_conviction_and_proposal_is_not_acquisition(self):
        for filename, required, absent in (
            ("03_charge_without_conviction.rel", "merge_Charges", "merge_Convicts"),
            ("04_proposed_acquisition.rel", "merge_ProposesAcquisition", "merge_Acquires"),
        ):
            with self.subTest(example=filename):
                graph = self.example(filename)
                graph.decorate()
                names = {rel.name for rel in graph.relations}
                self.assertIn(required, names)
                self.assertNotIn(absent, names)
                self.assertNotIn("merge_IsConvictedPerson", names)

    def test_climate_target_is_separate_from_actual_reduction(self):
        graph = self.example("05_climate_target_and_change.rel")
        target = next(rel for rel in graph.relations if rel.name == "merge_SetsClimateTarget")
        actual = next(rel for rel in graph.relations if rel.name == "merge_ReducesEmissions")
        self.assertEqual(target.arguments[-1], "global.target.value")
        self.assertTrue(any(rel.name == "merge_Hypothetical" and rel.arguments == (target.arguments[-1],)
                            for rel in graph.relations))
        self.assertEqual(graph.entities[actual.arguments[-1]].target, "global.actualChange")

    def test_unimported_unknown_and_nonlocal_relations_fail(self):
        for text in (
            "global{node x @merge_IsPerson;}",
            "import merge;global{node x @merge_NotDeclared;}",
            "import merge;global{node a;node b;pair{} merge_Owns(pair,a,b);}",
        ):
            with self.subTest(source=text), self.assertRaises(LanguageError):
                parse_rel(text)

    def test_saved_aggregates_are_internally_consistent(self):
        analysis = self.analysis
        self.assertEqual(analysis["source"]["file"], "news.txt")
        self.assertEqual(analysis["source"]["bytes"], 291_879_510)
        self.assertEqual(len(analysis["source"]["sha256"]), 64)
        self.assertEqual(analysis["records"], 83_916)
        self.assertEqual(analysis["tokens"], 45_646_959)
        self.assertEqual(sum(analysis["word_counts"].values()), analysis["tokens"])
        self.assertEqual(len(analysis["word_counts"]), analysis["unique_surface_forms"])
        self.assertEqual(set(analysis["word_counts"]), set(analysis["document_counts"]))
        self.assertLessEqual(analysis["records"], analysis["nonempty_lines"])
        self.assertLessEqual(analysis["nonempty_lines"], analysis["lines"])
        for term, count in analysis["document_counts"].items():
            self.assertLessEqual(count, analysis["word_counts"][term])
            self.assertLessEqual(count, analysis["records"])
        source = ROOT.parents[1] / "cleannews" / "news.txt"
        if source.exists():
            self.assertEqual(source.stat().st_size, analysis["source"]["bytes"])

    def test_index_and_summary_are_reproducible_and_cover_each_definition_once(self):
        with tempfile.TemporaryDirectory(prefix="news-index-") as directory:
            target = Path(directory)
            with contextlib.redirect_stdout(io.StringIO()):
                summary = build_index.build(target)
            for name in ("vocabulary-index.csv", "vocabulary-summary.json"):
                self.assertEqual((target / name).read_bytes(), (ROOT / name).read_bytes(), name)
        self.assertEqual(summary["definitions"], summary["commented_definitions"])
        self.assertEqual(summary["definitions"], sum(summary["files"].values()))
        with (ROOT / "vocabulary-index.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual({row["relation"] for row in rows}, set(self.world.signatures))
        self.assertEqual(len(rows), len(self.world.signatures))
        readings = build_index.descriptions(self.world)
        for row in rows:
            self.assertEqual(row["reading"], readings[row["relation"]][1])

    def test_missing_or_empty_comments_fail_indexing(self):
        with tempfile.TemporaryDirectory(prefix="news-comments-") as directory:
            source = Path(directory) / "definitions.rel"
            world = World("merge", {"merge_IsPerson": Signature("merge_IsPerson", ("entity",))},
                          (), (), (source,))
            for content in ("Relation IsPerson(entity);\n", "// \nRelation IsPerson(entity);\n"):
                source.write_text(content)
                with self.subTest(content=content), self.assertRaisesRegex(ValueError, "comment"):
                    build_index.descriptions(world)


class ScannerTests(unittest.TestCase):
    def test_full_scan_counts_multiline_blocks_unicode_repetitions_and_exact_bytes(self):
        with tempfile.TemporaryDirectory(prefix="news-scan-") as directory:
            source = Path(directory) / "news.txt"
            output = Path(directory) / "aggregate.json"
            raw = "Café health health.\r\nMarkets café.\r\n \r\nHealth’s report.\n\nHealth’s report.".encode()
            source.write_bytes(raw)
            with contextlib.redirect_stdout(io.StringIO()):
                result = scan(source, output)
            self.assertEqual(result["records"], 3)
            self.assertEqual(result["lines"], 6)
            self.assertEqual(result["nonempty_lines"], 4)
            self.assertEqual(result["tokens"], 9)
            self.assertEqual(result["word_counts"]["café"], 2)
            self.assertEqual(result["document_counts"]["café"], 1)
            self.assertEqual(result["word_counts"]["health"], 2)
            self.assertEqual(result["document_counts"]["health"], 1)
            self.assertEqual(result["word_counts"]["health's"], 2)
            self.assertEqual(result["document_counts"]["health's"], 2)
            self.assertEqual(result["source"]["bytes"], len(raw))
            self.assertEqual(result["source"]["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(result, json.loads(output.read_text()))
            self.assertNotIn("Markets café.", output.read_text())

    def test_invalid_empty_or_missing_input_fails_without_writing_output(self):
        with tempfile.TemporaryDirectory(prefix="news-invalid-") as directory:
            source = Path(directory) / "news.txt"
            output = Path(directory) / "aggregate.json"
            with self.assertRaises(FileNotFoundError):
                scan(source, output)
            for raw, error in ((b"", ValueError), (b"\n \n", ValueError),
                               (b"1234 !!!", ValueError), (b"\xff", UnicodeDecodeError)):
                source.write_bytes(raw)
                with self.subTest(raw=raw), self.assertRaises(error):
                    scan(source, output)
                self.assertFalse(output.exists())

    def test_source_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory(prefix="news-source-") as directory:
            source = Path(directory) / "news.txt"
            source.write_text("Original fixture.")
            with self.assertRaisesRegex(ValueError, "overwrite"):
                scan(source, source)
            self.assertEqual(source.read_text(), "Original fixture.")


if __name__ == "__main__":
    unittest.main()
