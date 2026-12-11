"""Build a self-contained, exact physical graph of the current chapters."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from AI.Rel_test.angle_view_graph import parse_angle_view_graph


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "chapters_01_10.u+"
OUTPUT = ROOT / "chapters_01_10.html"
TEMPLATE = ROOT / "diagram.template.html"
DEFINITIONS = ROOT.parent / "AI/Rel/merge"


def build(output: Path = OUTPUT) -> dict:
    source = SOURCE.read_text(encoding="utf-8")
    graph = parse_angle_view_graph(source)
    physical = graph.diagram()
    definitions = {}
    for path in sorted(DEFINITIONS.glob("*.rel")):
        description = ""
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("//"):
                description = line[2:].strip()
            elif match := re.fullmatch(r"Relation (\w+)\(([^;]*)\);", line):
                name = "merge_" + match[1]
                definitions[name] = {
                    "description": description,
                    "signature": match[0],
                    "file": str(path.relative_to(ROOT.parent)),
                }
                description = ""
            elif line.strip():
                description = ""
    nodes = physical["nodes"]
    by_id = {node["id"]: node for node in nodes}
    edges = []
    for node in nodes:
        if len(node["outputs"]) != len(node["outputRoles"]):
            raise ValueError(f"Unmatched output roles on node {node['id']}")
        if node["kind"] == "relation" and node["label"] not in definitions:
            raise ValueError(f"Missing explanation for {node['label']}")
        for slot, (target, role) in enumerate(zip(node["outputs"], node["outputRoles"])):
            if target not in by_id:
                raise ValueError(f"Missing physical target {target}")
            edges.append({
                "source": node["id"], "target": target, "slot": slot, "role": role,
            })
    if len(edges) != physical["edges"]:
        raise ValueError("Output-slot edge count mismatch")
    data = {
        "sourceFile": SOURCE.name, "source": source,
        "sha256": hashlib.sha256(source.encode()).hexdigest(),
        "physical": physical, "edges": edges, "definitions": definitions,
        "chapters": graph.members["global.x1"],
    }
    payload = json.dumps(data, ensure_ascii=True).replace("<", "\\u003c").replace("&", "\\u0026")
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count("__GRAPH_DATA__") != 1:
        raise ValueError("Expected one graph data placeholder")
    output.write_text(template.replace("__GRAPH_DATA__", payload), encoding="utf-8")
    print(f"Built {output}: {len(nodes)} nodes, {len(edges)} exact output-slot links")
    return data


if __name__ == "__main__":
    build()
