"""Bounded reference matching for specification tests, not the playground runtime."""

from dataclasses import replace
from itertools import permutations
import unittest

from .meta_format import Application, Context, Ordinary, Reference
from .scene_patterns import STRUCTURED_PATTERNS


def matches(pattern: Context, source: Context, bindings: dict[str, str] | None = None,
            pattern_path: str = "", source_path: str = "") -> bool:
    if pattern.ordered != source.ordered:
        return False
    pattern_path = pattern_path or pattern.name
    source_path = source_path or source.name
    bound = dict(bindings or {})
    bound[pattern_path] = source_path
    members = [item for item in pattern.statements if not isinstance(item, Application)]
    candidates = [item for item in source.statements if not isinstance(item, Application)]

    def path(name, owner, mapping):
        return mapping.get(name if "." in name else owner + "." + name)

    for indices in permutations(range(len(candidates)), len(members)):
        if pattern.ordered and list(indices) != sorted(indices):
            continue
        mapping = dict(bound)
        pairs = list(zip(members, (candidates[index] for index in indices), strict=True))
        if any(type(left) is not type(right) for left, right in pairs):
            continue
        for left, right in pairs:
            mapping[pattern_path + "." + left.name] = source_path + "." + right.name
        valid = True
        for left, right in pairs:
            if isinstance(left, Context):
                if not matches(left, right, mapping, pattern_path + "." + left.name, source_path + "." + right.name):
                    valid = False
                    break
            elif isinstance(left, Reference):
                resolved = right.target if "." in right.target else source_path + "." + right.target
                if path(left.target, pattern_path, mapping) != resolved:
                    valid = False
                    break
        if not valid:
            continue
        source_facts = {
            (item.predicate, tuple(arg if "." in arg else source_path + "." + arg for arg in item.arguments),
             item.literal)
            for item in source.statements if isinstance(item, Application)
        }
        if all(
            (item.predicate, tuple(path(arg, pattern_path, mapping) for arg in item.arguments), item.literal)
            in source_facts
            for item in pattern.statements if isinstance(item, Application)
        ):
            return True
    return False


def modify_context(root: Context, name: str, operation) -> Context:
    if root.name == name:
        return operation(root)
    return replace(root, statements=tuple(
        modify_context(item, name, operation) if isinstance(item, Context) else item
        for item in root.statements
    ))


class StructuredMatchingTests(unittest.TestCase):
    def test_every_structural_pattern_has_a_matching_witness(self):
        for spec in STRUCTURED_PATTERNS:
            with self.subTest(pattern=spec.predicate):
                self.assertTrue(matches(spec.body, spec.body))

    def test_ordered_members_allow_noise_but_not_reversal_or_wrong_context_kind(self):
        for spec in STRUCTURED_PATTERNS:
            if not spec.predicate.startswith("Req_IsOrdered"):
                continue
            with self.subTest(pattern=spec.predicate):
                pattern = spec.body
                def insert_noise(block):
                    items = list(block.statements)
                    items.insert(1, Ordinary("noise"))
                    return replace(block, statements=tuple(items))
                noisy = modify_context(pattern, "c", insert_noise)
                self.assertTrue(matches(pattern, noisy))
                def reverse_members(block):
                    members = [item for item in block.statements if not isinstance(item, Application)]
                    facts = [item for item in block.statements if isinstance(item, Application)]
                    return replace(block, statements=tuple(reversed(members)) + tuple(facts))
                self.assertFalse(matches(pattern, modify_context(pattern, "c", reverse_members)))
                self.assertFalse(matches(pattern, modify_context(pattern, "c",
                                                                  lambda block: replace(block, ordered=False))))
                def reverse_decorations(block):
                    members = [item for item in block.statements if not isinstance(item, Application)]
                    facts = [item for item in block.statements if isinstance(item, Application)]
                    return replace(block, statements=tuple(members) + tuple(reversed(facts)))
                self.assertTrue(matches(pattern, modify_context(noisy, "c", reverse_decorations)))

    def test_temporal_sequence_requires_before_even_if_members_are_in_source_order(self):
        pattern = next(item.body for item in STRUCTURED_PATTERNS
                       if item.predicate == "Req_IsReadingThenEatingScene")
        for replacement in (None, Application("Req_Before", ("eating", "reading"))):
            def change(block):
                statements = [item for item in block.statements
                              if not isinstance(item, Application) or item.predicate != "Req_Before"]
                if replacement is not None:
                    statements.append(replacement)
                return replace(block, statements=tuple(statements))
            self.assertFalse(matches(pattern, modify_context(pattern, "c", change)))

    def test_shared_actor_requires_same_explicit_reference_target(self):
        pattern = next(item.body for item in STRUCTURED_PATTERNS
                       if item.predicate == "Req_IsSharedActorRoutine")
        source = replace(pattern, statements=(Ordinary("other_person"),) + pattern.statements)
        def change(block):
            return replace(block, statements=tuple(
                replace(item, target="g.other_person") if isinstance(item, Reference) else item
                for item in block.statements
            ))
        self.assertFalse(matches(pattern, modify_context(source, "eating", change)))
        self.assertTrue(matches(pattern, source))

    def test_quoted_claim_cannot_supply_an_asserted_scene_summary(self):
        pattern = next(item.body for item in STRUCTURED_PATTERNS
                       if item.predicate == "Req_IsReadingThenEatingScene")
        def quote(block):
            return replace(block, statements=tuple(
                replace(item, predicate="Req_IsAttributedClaim")
                if isinstance(item, Application) and item.predicate == "Req_IsAssertedContext"
                else item for item in block.statements
            ))
        self.assertFalse(matches(pattern, modify_context(pattern, "c", quote)))

    def test_quoted_reading_is_a_report_pattern_not_an_asserted_reading_scene(self):
        spec = next(item for item in STRUCTURED_PATTERNS if item.predicate == "Req_IsReportedReadingScene")
        self.assertTrue(matches(spec.body, spec.body))
        def remove_report_status(block):
            return replace(block, statements=tuple(
                item for item in block.statements if not isinstance(item, Application)
                or item.predicate != "Req_IsAttributedClaim"
            ))
        self.assertFalse(matches(spec.body, modify_context(spec.body, "c", remove_report_status)))


if __name__ == "__main__":
    unittest.main()
