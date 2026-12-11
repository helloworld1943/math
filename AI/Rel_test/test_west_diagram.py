import hashlib
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path

from .angle_view_graph import parse_angle_view_graph


ROOT = Path(__file__).resolve().parents[2] / "2west"


class WestDiagramTests(unittest.TestCase):
    def test_built_html_preserves_current_physical_graph_and_explanations(self):
        spec = importlib.util.spec_from_file_location("west_diagram", ROOT / "build_diagram.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "diagram.html"
            module.build(output)
            html = output.read_text(encoding="utf-8")
        embedded = re.search(r'<script id="story-data" type="application/json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(embedded)
        data = json.loads(embedded[1])
        source = (ROOT / "chapters_01_10.u+").read_text(encoding="utf-8")
        graph = parse_angle_view_graph(source)
        self.assertEqual(data["source"], source)
        self.assertEqual(data["sha256"], hashlib.sha256(source.encode()).hexdigest())
        self.assertEqual(data["physical"], graph.diagram())
        self.assertEqual(data["chapters"], graph.members["global.x1"])
        expected = [
            {"source": node["id"], "target": target, "slot": slot, "role": role}
            for node in data["physical"]["nodes"]
            for slot, (target, role) in enumerate(zip(node["outputs"], node["outputRoles"]))
        ]
        self.assertEqual(data["edges"], expected)
        self.assertEqual(len(expected), data["physical"]["edges"])
        for node in data["physical"]["nodes"]:
            if node["kind"] == "relation":
                definition = data["definitions"][node["label"]]
                self.assertTrue(definition["description"], node["label"])
                self.assertIn(node["label"].removeprefix("merge_"), definition["signature"])
        self.assertNotIn("__GRAPH_DATA__", html)
        self.assertNotRegex(html, r'<script[^>]+src=')


if __name__ == "__main__":
    unittest.main()
