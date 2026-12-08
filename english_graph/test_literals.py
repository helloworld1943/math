import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from .ai import extract
from .catalog import LITERAL_REQUIREMENTS, describe
from .model import DemoError, build, validate
from .sample import TEXT, PROPOSAL


def proposal(name, value=None, *, has_value=True, polarity="positive", mode="asserted"):
    entity = {"id": "x", "label": "Literal candidate", "kind": "value",
              "mentions": [{"start": 0, "end": 1, "quote": "x"}]}
    if has_value:
        entity["value"] = value
    return {"entities": [entity], "requirements": [{
        "predicate": name, "arguments": ["x"], "polarity": polarity, "mode": mode,
        "evidence": {"start": 0, "end": 1, "quote": "x"}}]}


class LiteralTests(unittest.TestCase):
    def test_all_six_permit_matching_values(self):
        for name, value in (("Req_IsNumber", 4), ("Req_IsNumber", 9), ("Req_IsNumber", 1.23),
                            ("Req_IsNumber", -2.1), ("Req_IsName", "Jack"), ("Req_IsName", "Lucy"),
                            ("Req_IsCountry", "France"), ("Req_IsCity", "Paris"),
                            ("Req_IsDate", "2024-02-29"), ("Req_IsTime", "19:00")):
            with self.subTest(name=name, value=value):
                result = build("x", proposal(name, value))
                self.assertEqual(result["proposal"]["entities"][0]["value"], value)
                node = next(node for node in result["graph"]["nodes"] if node["kind"] == "entity")
                self.assertEqual(node["value"], value)
                self.assertIn(f"node x = {json.dumps(value)};", result["xText"])
                self.assertTrue(result["structuralAccepted"])

    def test_values_are_optional_for_all_six(self):
        for name in LITERAL_REQUIREMENTS:
            with self.subTest(name=name):
                self.assertNotIn("value", validate("x", proposal(name, has_value=False))["entities"][0])

    def test_unlisted_requirements_do_not_permit_a_value(self):
        for name in ("Req_IsCountryName", "Req_IsCityName", "Req_IsPersonName", "Req_HasAttribute"):
            data = proposal(name, "France")
            if name == "Req_HasAttribute":
                data["requirements"][0]["arguments"] = ["x", "x"]
            with self.subTest(name=name), self.assertRaisesRegex(DemoError, "whitelist"):
                build("x", data)
        data = proposal("Req_IsNumber", 4)
        data["requirements"].clear()
        with self.assertRaisesRegex(DemoError, "whitelist"):
            build("x", data)

    def test_permit_must_be_positive_asserted_on_same_entity(self):
        for polarity, mode in (("negative", "asserted"), ("positive", "attributed"),
                               ("positive", "uncertain"), ("positive", "conditional")):
            with self.subTest(polarity=polarity, mode=mode), self.assertRaisesRegex(DemoError, "whitelist"):
                build("x", proposal("Req_IsNumber", 5, polarity=polarity, mode=mode))
        data = proposal("Req_IsNumber", 5)
        other = copy.deepcopy(data["entities"][0])
        other["id"] = "other"
        del other["value"]
        data["entities"].append(other)
        data["requirements"][0]["arguments"] = ["other"]
        with self.assertRaisesRegex(DemoError, "whitelist"):
            build("x", data)

    def test_mismatched_and_invalid_literal_shapes_reject(self):
        values = {
            "Req_IsNumber": ["5", True, None, float("nan"), float("inf"), float("-inf"), {}, []],
            "Req_IsName": ["", " ", 5, True, None, "x" * 121, {}, []],
            "Req_IsCountry": ["", 4],
            "Req_IsCity": ["", False],
            "Req_IsDate": ["2025-02-29", "2026-13-01", "0000-01-01", "2026-1-1", "2026-12-06T00:00", 4],
            "Req_IsTime": ["24:00", "19:60", "9:00", "19:00:00", "19:00Z", 4],
        }
        for name, invalid in values.items():
            for value in invalid:
                with self.subTest(name=name, value=value), self.assertRaisesRegex(DemoError, "literal"):
                    build("x", proposal(name, value))

    def test_all_positive_permitting_classifications_must_fit(self):
        data = proposal("Req_IsNumber", 5)
        data["requirements"].append({**data["requirements"][0], "predicate": "Req_IsName"})
        with self.assertRaisesRegex(DemoError, "Req_IsName"):
            build("x", data)

    def test_unrelated_entity_values_remain_unchanged(self):
        data = copy.deepcopy(PROPOSAL)
        data["entities"][0]["value"] = "Alice"
        data["requirements"].append({**data["requirements"][0], "predicate": "Req_IsName"})
        result = build(TEXT, data)
        self.assertEqual(result["proposal"]["entities"][0]["value"], "Alice")
        self.assertTrue(all("value" not in row for row in result["proposal"]["entities"][1:]))

    def test_req_application_cannot_have_a_literal_value(self):
        data = proposal("Req_IsNumber", 5)
        data["requirements"][0]["value"] = 5
        with self.assertRaisesRegex(DemoError, "exactly"):
            build("x", data)

    def test_literal_value_affects_fingerprint_and_export_is_detached(self):
        data = proposal("Req_IsNumber", 5)
        first = build("x", data)
        second = build("x", proposal("Req_IsNumber", 6))
        self.assertNotEqual(first["graph"]["fingerprint"], second["graph"]["fingerprint"])
        first["proposal"]["entities"][0]["value"] = 9
        self.assertEqual(data["entities"][0]["value"], 5)

    def test_ai_prompt_contains_the_same_six_kind_rule(self):
        with patch("english_graph.ai.completion", return_value=proposal("Req_IsNumber", 5)) as call:
            extract("unused", "unused", "x")
        prompt = call.call_args.args[2]
        for name in LITERAL_REQUIREMENTS:
            self.assertIn(name, prompt)
        self.assertIn("Other entities must omit value", prompt)

    def test_workspace_text_grammar_matches_live_specification(self):
        path = Path(__file__).parent.parent / "AI/nature_lan/grammar-rules.text"
        self.assertEqual(path.read_text(), describe())


if __name__ == "__main__":
    unittest.main()
