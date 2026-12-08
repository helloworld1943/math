from itertools import permutations
import re
import unittest

from node import Graph

from .catalog import BY_NAME, describe_rules
from .scene_patterns import CONJUNCTIVE_PATTERNS, SCENE_PATTERNS


class ScenePatternTests(unittest.TestCase):
    def test_every_signature_and_rule_has_a_comment(self):
        lines = describe_rules().splitlines()
        for index, line in enumerate(lines):
            if line.startswith(("Req_", "[")):
                self.assertGreater(index, 0)
                self.assertTrue(lines[index - 1].startswith("// "), line)

    def test_structural_patterns_only_decorate_existing_child_contexts(self):
        names = set()
        for pattern in SCENE_PATTERNS:
            with self.subTest(pattern=pattern.predicate):
                self.assertNotIn(pattern.predicate, names)
                names.add(pattern.predicate)
                text = pattern.render()
                left, right = text.split("\n    <=\n", 1)
                self.assertTrue(left.endswith(f"    g {{\n        {pattern.predicate}(c);\n    }}"))
                self.assertNotIn("node ", left)
                self.assertEqual(re.findall(r"node (\w+);", right), list(pattern.members))
                self.assertEqual(
                    re.findall(r"(Req_\w+)\(([^()]+)\)", right),
                    [(name, ", ".join(args)) for name, args in pattern.premises],
                )
                self.assertEqual(len(pattern.members), len(set(pattern.members)))
                kinds = {}
                for name, args in pattern.premises:
                    self.assertIn(name, BY_NAME)
                    self.assertEqual(len(args), len(BY_NAME[name].inputs))
                    self.assertEqual(len(args), len(set(args)))
                    for arg, allowed in zip(args, BY_NAME[name].kinds, strict=True):
                        self.assertIn(arg, pattern.members)
                        kinds.setdefault(arg, set(allowed)).intersection_update(allowed)
                self.assertEqual(set(kinds), set(pattern.members))
                self.assertTrue(all(kinds.values()))
                connected = {pattern.members[0]}
                for _ in pattern.members:
                    for _, args in pattern.premises:
                        if connected.intersection(args):
                            connected.update(args)
                self.assertEqual(connected, set(pattern.members))

    def test_structural_outputs_satisfy_layer_zero_without_ownership_cycles(self):
        for pattern in SCENE_PATTERNS:
            with self.subTest(pattern=pattern.predicate):
                graph = Graph()
                owner = graph.create_context()
                graph.edit_link(owner, 0, graph.root)
                context = graph.create_context()
                graph.edit_link(context, 0, owner)
                members = {}
                for name in pattern.members:
                    member = graph.create_entity()
                    graph.edit_link(member, 0, context)
                    members[name] = member
                for _, args in pattern.premises:
                    fact = graph.create_node(1 + len(args))
                    graph.edit_link(fact, 0, context)
                    for index, arg in enumerate(args, 1):
                        graph.edit_link(fact, index, members[arg])
                conclusion = graph.create_node(2)
                graph.edit_link(conclusion, 0, owner)
                graph.edit_link(conclusion, 1, context)
                snapshot = graph.commit()
                self.assertEqual(snapshot.get_output(conclusion, 0), owner)
                self.assertEqual(snapshot.get_output(conclusion, 1), context)

    def test_conjunctions_require_all_premises_about_the_same_bound_nodes(self):
        for name, _, text in CONJUNCTIVE_PATTERNS:
            left, right = text.strip("[]").split("<=")
            self.assertTrue(left.startswith(name + "("))
            self.assertIn(" && ", right)
            head_args = re.search(r"\(([^()]+)\)", left)[1].split(", ")
            atoms = re.findall(r"(Req_\w+)\(([^()]+)\)", right)
            self.assertGreater(len(atoms), 1)
            self.assertTrue(any(set(head_args) <= set(args.split(", ")) for _, args in atoms))
            for predicate, args in atoms:
                self.assertEqual(len(args.split(", ")), len(BY_NAME[predicate].inputs))

    def test_reading_pattern_rejects_missing_split_reported_and_foreign_evidence(self):
        pattern = next(item for item in SCENE_PATTERNS if item.predicate == "Req_IsReadingScene")
        base = {("c", name, args, "positive", "asserted") for name, args in pattern.premises}

        def matches(records):
            nodes = {"e", "a", "b", "other"}
            for targets in permutations(nodes, len(pattern.members)):
                binding = dict(zip(pattern.members, targets, strict=True))
                if all(("c", name, tuple(binding[arg] for arg in args), "positive", "asserted")
                       in records for name, args in pattern.premises):
                    return True
            return False

        self.assertTrue(matches(base))
        self.assertTrue(matches(base | {("c", "Req_IsTree", ("other",), "positive", "asserted")}))
        for fact in base:
            self.assertFalse(matches(base - {fact}))
            for polarity, mode in (("negative", "asserted"), ("positive", "attributed"),
                                   ("positive", "uncertain"), ("positive", "conditional")):
                replacement = (*fact[:3], polarity, mode)
                self.assertFalse(matches((base - {fact}) | {replacement}))
            self.assertFalse(matches((base - {fact}) | {("elsewhere", *fact[1:])}))
        theme = ("c", "Req_Theme", ("e", "b"), "positive", "asserted")
        self.assertFalse(matches((base - {theme}) | {
            ("c", "Req_IsReading", ("other",), "positive", "asserted"),
            ("c", "Req_Theme", ("other", "b"), "positive", "asserted"),
        }))


if __name__ == "__main__":
    unittest.main()
