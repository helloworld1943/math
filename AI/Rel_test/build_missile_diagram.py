"""Embed the exact physical u+ graph, without projections or collapsed references."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from AI.nod_lan.semantic_graph import parse_rel


ROOT = Path(__file__).parent
SOURCE = ROOT / "australia_china_missile_test.u+"
PAGE = ROOT / "australia_china_missile_test.html"


def build(output: Path = PAGE) -> dict:
    source = SOURCE.read_text(encoding="utf-8")
    graph = parse_rel(source)
    physical = graph.diagram()
    nodes = physical["nodes"]
    by_id = {node["id"]: node for node in nodes}
    if len(by_id) != len(nodes):
        raise ValueError("Physical node identifiers must be unique")
    edges = []
    for node in nodes:
        if len(node["outputs"]) != len(node["outputRoles"]):
            raise ValueError(f"Output roles do not match slots on physical node {node['id']}")
        for slot, (target, role) in enumerate(zip(node["outputs"], node["outputRoles"])):
            if target not in by_id:
                raise ValueError(f"Missing target node {target}")
            edges.append({
                "id": f"{node['id']}:{slot}", "source": node["id"],
                "target": target, "slot": slot, "role": role,
            })
    if len(edges) != physical["edges"]:
        raise ValueError("Physical edge count does not match explicit output slots")
    data = {
        "source": source, "sourceFile": SOURCE.name,
        "sha256": hashlib.sha256(source.encode()).hexdigest(),
        "physical": physical,
        "edges": edges,
    }
    template = PAGE.read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=True).replace("<", "\\u003c").replace("&", "\\u0026")
    pattern = r'(<script id="story-data" type="application/json">)[\s\S]*?(</script>)'
    rendered, replacements = re.subn(pattern, lambda match: match[1] + payload + match[2], template)
    if replacements != 1:
        raise ValueError("Expected exactly one embedded story-data block")
    output.write_text(rendered, encoding="utf-8")
    print(f"Built {output.name}: {len(nodes)} physical nodes, {len(edges)} exact output-slot edges")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=PAGE)
    arguments = parser.parse_args()
    build(arguments.output)
