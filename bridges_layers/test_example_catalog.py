import unittest

from nod.language import LanguageError
from .executor import execute
from .semantic_x import translate
from .x_server import example_catalog


class ExampleCatalogTests(unittest.TestCase):
    def test_every_example_matches_its_advertised_independent_result(self):
        examples = example_catalog()
        self.assertEqual(len({example["id"] for example in examples}), len(examples))
        for example in examples:
            with self.subTest(example=example["id"]):
                try:
                    text = translate(example["source"])["text"]
                except LanguageError as error:
                    self.assertEqual(example["expectedStatus"], "unsupported")
                    self.assertEqual(error.stage, "unsupported")
                    continue
                result = execute(text)
                status = ("accepted" if result["accepted"] else
                          "unsupported" if result["error"]["stage"] == "unsupported" else "rejected")
                self.assertEqual(status, example["expectedStatus"], result["error"])
                if status == "unsupported":
                    self.assertEqual(result["execution"]["status"], "not-run")

    def test_supported_rejections_and_references_have_separate_groups(self):
        examples = example_catalog()
        expected = {"accepted": "Supported X examples", "rejected": "Expected rejections",
                    "unsupported": "Nod-only references"}
        for example in examples:
            self.assertEqual(example["group"], expected[example["expectedStatus"]])
        self.assertEqual(next(example["group"] for example in examples if example["id"] == "named-families"),
                         "Nod-only references")


if __name__ == "__main__":
    unittest.main()
