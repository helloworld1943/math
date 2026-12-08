import json
from pathlib import Path
import re
import unittest

from .language import parse, run_source
from .server import ASSETS


ROOT = Path(__file__).parent
EXPECTED = {
    "/example.nod": ["0", "-5", "true", "1.5", "10", "10", "20", "120"],
    "/string_example.nod": ["Hello, Nod!", "true", 'quoted: "text"', "Unicode: \u03bb", "true", "line one\nline two"],
    "/abstract_example.nod": ["box", "9", "true"],
    "/dependent_example.nod": ["6", "true", "4", "<proof Any(a=sys.numbers.Nat, b=predicate)>", "9", "5"],
    "/layout_example.nod": ["numbers.Nat{}", "numbers.Nat{}", "false", "<proof choice.Choice>", "3"],
    "/named_family_example.nod": ["true", "true", "<proof AnyBuilder(a=Int, b=truth)>", "<proof AnyBuilder(a=Int, b=truth)>"],
    "/any_evidence_example.nod": ["<proof AnyBuilder(a=Int, b=truth)>", "<proof AnyBuilder(a=Bool, b=another)>"],
    "/family_example.nod": ["<proof AnyBuilder(a=Int, b=truth)>", "<proof AnyBuilder(a=Bool, b=truthBool)>"],
    "/nat_example.nod": ["5", "0", "6", "1", "1", "true", "true", "2"],
    "/package_example.json": ["10", "10", "20", "42", "1000000000000000000000000000001", "-5", "1.5", "true"],
    "/package_dependency_example.json": ["merged", "5", "<proof evidence.AnyBuilder(a=Int, b=always)>",
                                         "<proof evidence.AnyBuilder(a=Bool, b=other)>"],
    "/proposition_example.nod": ["logic.AnyBuilder(a=sys.numbers.Nat, b=always)", "sys.numbers.Nat", "logic.Truth",
                                "<proof logic.AnyBuilder(a=sys.numbers.Nat, b=always)>", "true",
                                "logic.AnyBuilder(a=sys.numbers.Nat, b=never)",
                                "logic.ExistsBuilder(a=logic.Packed.pair@logic.Packed, b=project)",
                                "<proof logic.ExistsBuilder(a=logic.Packed.pair@logic.Packed, b=project)>"],
}


class PlaygroundExampleTests(unittest.TestCase):
    def examples(self):
        return re.findall(r'\["([^"]+)", "(/[^"]+)", (true|false)\]', (ROOT / "app.js").read_text())

    def test_every_offered_example_is_allowlisted_loadable_and_runs(self):
        examples = self.examples()
        self.assertEqual(len(examples), 14)
        for button, path, is_json in examples:
            with self.subTest(button=button):
                self.assertIn(f'id="{button}"', (ROOT / "playground.html").read_text())
                filename, _ = ASSETS[path]
                text = (ROOT / filename).read_text()
                data = json.loads(text) if is_json == "true" else {"source": text}
                result = run_source(data["source"], data.get("sources", {}))
                if path in EXPECTED:
                    self.assertEqual(result["output"], EXPECTED[path])
                elif path == "/nat_bound_example.nod":
                    self.assertEqual(result["output"][0], "For every Nat n: n + 2 >= 1")
                    self.assertEqual(len(result["output"]), 3)
                    self.assertTrue(all(line.startswith("<proof ") for line in result["output"][1:]))
                else:
                    self.assertEqual(path, "/nat_order_example.nod")
                    self.assertEqual(result["output"][0], "7 > 5 = 5 < 7 = 6 <= 7")
                    self.assertTrue(any("seven_gt_five" in proof["names"] for proof in result["proofReports"]))

    def test_active_construction_examples_use_named_cases_not_legacy_families(self):
        for filename in ("dependent_example.nod", "proposition_example.nod", "layout_example.nod",
                         "named_family_example.nod", "package_dependency_example.json"):
            with self.subTest(filename=filename):
                text = (ROOT / filename).read_text()
                project = json.loads(text) if filename.endswith(".json") else {"source": text}
                sources = [project["source"], *project.get("sources", {}).values()]
                kinds = {info.kind for source in sources for info in parse(source).descriptions.values()}
                self.assertIn("named_family", kinds)
                self.assertNotIn("family_class", kinds)
                self.assertFalse(any(re.search(r"\bconstructor\s+func\b", source) for source in sources))

    def test_legacy_family_examples_are_only_inside_legacy_section(self):
        html = (ROOT / "playground.html").read_text()
        legacy = html.split('<details class="example-legacy">', 1)[1].split("</details>", 1)[0]
        for button in ("any-evidence-example", "family-example"):
            self.assertIn(f'id="{button}"', legacy)
            self.assertEqual(html.count(f'id="{button}"'), 1)
        self.assertIn("Current examples", html)
        self.assertIn("Installed library examples", html)


if __name__ == "__main__":
    unittest.main()
