import copy
import json
from pathlib import Path
import re
import unittest

from .catalog import BY_NAME, EXAMPLES_MARKER, LITERAL_REQUIREMENTS, describe, implication_rules
from .corpus import TOTAL_CLIPS, build_corpus, compiled_rules, corpus_metrics, local_rules
from .meta_format import Application, Context, Ordinary, Reference, parse_example, validate_example
from .model import answer, build, validate


class CorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clips = build_corpus()

    def test_exact_count_and_meaningful_diversity(self):
        metrics = corpus_metrics(self.clips)
        self.assertEqual(metrics["clips"], TOTAL_CLIPS)
        self.assertEqual(TOTAL_CLIPS, 1500)
        self.assertEqual(metrics["unique_english"], TOTAL_CLIPS)
        self.assertEqual(len({clip.tag for clip in self.clips}), TOTAL_CLIPS)
        self.assertGreaterEqual(metrics["unique_graphs_ignoring_names_and_values"], 1450)
        self.assertGreaterEqual(metrics["structural_families"], 150)
        self.assertGreaterEqual(len(metrics["domains"]), 15)
        self.assertGreaterEqual(metrics["source_urls"], 20)
        self.assertGreaterEqual(metrics["origins"]["source-grounded"], 40)
        self.assertGreaterEqual(metrics["fact_polarities"]["negative"], 20)
        for mode in ("attributed", "uncertain", "conditional"):
            self.assertGreaterEqual(metrics["fact_modes"][mode], 20)

    def test_every_predicate_is_exercised_as_fact_or_deduction(self):
        used = {fact.predicate for clip in self.clips for fact in clip.facts}
        used.update(name for clip in self.clips for rule in clip.rules
                    for name in re.findall(r"(Req_\w+)\(", rule))
        self.assertEqual(used, set(BY_NAME))

    def test_all_clips_admit_without_expanding_existing_limits(self):
        for clip in self.clips:
            with self.subTest(tag=clip.tag):
                proposal = clip.proposal()
                self.assertEqual(validate(clip.english, proposal), proposal)
                self.assertTrue(1 <= len(clip.entities) <= 12)
                self.assertTrue(1 <= len(clip.facts) <= 24)
                self.assertLessEqual(len(clip.rules), 3)
                referenced = {arg for fact in clip.facts for arg in fact.arguments}
                self.assertEqual(referenced, {entity.symbol for entity in clip.entities})
                for entity in clip.entities:
                    if entity.value is not None:
                        self.assertTrue(any(
                            fact.predicate in LITERAL_REQUIREMENTS and fact.arguments == (entity.symbol,)
                            and fact.polarity == "positive" and fact.mode == "asserted"
                            for fact in clip.facts
                        ))

    def test_serialized_clips_preserve_scope_values_modes_and_text(self):
        for clip in self.clips:
            with self.subTest(tag=clip.tag):
                text = clip.render()
                self.assertNotIn("<-", text)
                self.assertNotIn("<=", text)
                self.assertNotRegex(text, r"node \w+\s*=")
                self.assertNotRegex(text, r"@(negative|attributed|uncertain|conditional)")
                root = parse_example(text)
                self.assertEqual(root, clip.meta_context())
                definitions, records = validate_example(root)
                self.assertEqual(
                    [path.rsplit(".", 1)[1] for path, item in definitions.items()
                     if isinstance(item, Ordinary)],
                    [entity.symbol for entity in clip.entities],
                )
                decoded, values = [], {}
                for record in records:
                    if record.predicate not in BY_NAME:
                        continue
                    polarity, mode = "positive", "asserted"
                    if record.owner != "global.scene":
                        markers = {item.predicate for item in records if item.arguments == (record.owner,)}
                        polarity = "negative" if "Req_IsNegativeClaim" in markers else "positive"
                        for label in ("attributed", "uncertain", "conditional"):
                            if f"Req_Is{label.capitalize()}Claim" in markers:
                                mode = label
                        for path in record.arguments:
                            ref = definitions[path]
                            self.assertIsInstance(ref, Reference)
                            self.assertEqual(ref.target, "global.scene." + path.rsplit(".", 1)[1])
                    args = tuple(path.rsplit(".", 1)[1] for path in record.arguments)
                    decoded.append((record.predicate, args, polarity, mode))
                    if record.literal is not None:
                        values[args[0]] = (json.loads(record.literal) if record.predicate == "Req_IsNumber"
                                           else record.literal)
                self.assertEqual(decoded, [(fact.predicate, fact.arguments, fact.polarity, fact.mode)
                                           for fact in clip.facts])
                self.assertEqual(values, {entity.symbol: entity.value for entity in clip.entities
                                          if entity.value is not None})
                self.assertIn(f"// text: {clip.english}\n", text)
                self.assertIn(f"// origin: {clip.origin};", text)
                for url in clip.sources:
                    self.assertIn(f"// source: {url}\n", text)

    def test_local_deductions_are_instantiations_of_global_rules(self):
        patterns = compiled_rules()
        self.assertEqual(len(patterns), len(implication_rules()))
        for clip in self.clips:
            with self.subTest(tag=clip.tag):
                known = {(fact.predicate, fact.arguments) for fact in clip.facts
                         if fact.polarity == "positive" and fact.mode == "asserted"}
                for rule in clip.rules:
                    atoms = re.findall(r"(Req_\w+)\(([^()]+)\)", rule)
                    (head, head_args), (body, body_args) = atoms
                    head_tuple, body_tuple = tuple(head_args.split(", ")), tuple(body_args.split(", "))
                    self.assertIn((body, body_tuple), known)
                    supported = False
                    for head_name, head_vars, body_name, body_vars in patterns:
                        if (head_name, body_name) == (head, body):
                            bindings = dict(zip(body_vars, body_tuple, strict=True))
                            supported |= tuple(bindings[var] for var in head_vars) == head_tuple
                    self.assertTrue(supported, rule)
                    known.add((head, head_tuple))

    def test_travel_example_contains_input_facts_not_compiler_decorations(self):
        clip = next(clip for clip in self.clips if clip.tag == "traveling-to-school")
        self.assertIn("Req_IsTraveling(x1);", clip.render())
        self.assertTrue(any("Req_IsMoving(x1)" in rule for rule in clip.rules))
        self.assertNotIn("Req_IsMoving(", clip.render())
        self.assertNotIn("Req_IsEvent(", clip.render())

    def test_uncertain_negative_and_reported_links_are_not_promoted(self):
        for polarity, mode in (("negative", "asserted"), ("positive", "uncertain"),
                               ("positive", "attributed"), ("positive", "conditional")):
            candidates = [
                (clip, fact) for clip in self.clips for fact in clip.facts
                if fact.polarity == polarity and fact.mode == mode and len(fact.arguments) == 2
            ]
            self.assertTrue(candidates)
            clip, fact = candidates[0]
            response = answer(clip.english, clip.proposal(),
                              {"predicate": fact.predicate, "arguments": list(fact.arguments)})
            self.assertEqual(response["answer"], "no" if polarity == "negative" else "unknown")
            self.assertFalse(any(f"{fact.atom}" in rule for rule in local_rules((fact,))))

    def test_building_a_clip_keeps_derived_facts_outside_the_snapshot(self):
        clip = next(clip for clip in self.clips if clip.rules)
        original = clip.proposal()
        result = build(clip.english, original)
        self.assertEqual(len(result["proposal"]["requirements"]), len(clip.facts))
        self.assertEqual(len(result["graph"]["nodes"]), 1 + len(clip.entities) + len(clip.facts))
        copied = copy.deepcopy(original)
        copied["entities"][0]["label"] = "Changed display label"
        self.assertEqual(clip.proposal(), original)

    def test_generated_grammar_has_exactly_1500_inputs_and_matches_workspace(self):
        text = describe()
        examples = text.split(EXAMPLES_MARKER + "\n\n", 1)[1]
        self.assertEqual(len(re.findall(r"^global \{$", examples, re.M)), TOTAL_CLIPS)
        self.assertEqual(len(re.findall(r"^// text: ", examples, re.M)), TOTAL_CLIPS)
        self.assertNotIn("<-", examples)
        self.assertNotIn("<=", examples)
        path = Path(__file__).resolve().parent.parent / "AI/nature_lan/grammar-rules.text"
        self.assertEqual(path.read_text(encoding="utf-8"), text)


if __name__ == "__main__":
    unittest.main()
