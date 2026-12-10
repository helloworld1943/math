"""Load experimental domain vocabularies without changing the core grammar."""

from __future__ import annotations

from pathlib import Path

from nod.language import LanguageError

from AI.nod_lan.semantic_graph import RelGraph, Signature, parse_rel
from AI.worlds import DEFAULT_REGISTRY


ROOT = Path(__file__).parent
DOMAINS = ("javascript", "cpp", "human")
WORLDS = {"javascript": "JavaScript", "cpp": "Cpp", "human": "Human"}


def load_schema(domain: str) -> dict[str, Signature]:
    if domain not in DOMAINS:
        raise ValueError(f"Unknown experiment domain: {domain}")
    return dict(DEFAULT_REGISTRY.world(WORLDS[domain]).signatures)


def examples():
    return tuple((domain, path) for domain in DOMAINS for path in sorted((ROOT / domain).glob("*.rel")))


def load_example(domain: str, filename: str) -> RelGraph:
    if Path(filename).name != filename or not filename.endswith(".rel"):
        raise ValueError("Select an experiment's local .rel filename")
    graph = parse_rel((ROOT / domain / filename).read_text())
    validate_payloads(graph)
    graph.snapshot()
    return graph


def validate_payloads(graph: RelGraph) -> None:
    """Only these profiles require payloads; meta val| still permits absence."""
    for relation in graph.relations:
        if graph.schema[relation.name].payload and relation.payload is None:
            raise LanguageError("experiment", f"{relation.name} needs a payload in this experimental profile")


def final_target(graph: RelGraph, path: str) -> str:
    while graph.entities[path].target is not None:
        path = graph.entities[path].target
    return path


def roles(graph: RelGraph, relation: str, subject: str) -> dict[str, str]:
    matches = [item for item in graph.relations if item.name == relation and item.arguments[0] == subject]
    if len(matches) != 1:
        raise AssertionError(f"Expected exactly one {relation} at {subject}")
    return dict(zip(graph.schema[relation].roles[1:], matches[0].arguments[1:]))


def relation_names(graph: RelGraph, subject: str) -> set[str]:
    return {item.name for item in graph.relations if item.arguments[0] == subject}


def statistics(graph: RelGraph) -> dict[str, int]:
    snapshot = graph.snapshot()
    return {
        **snapshot,
        "refs": sum(entity.kind == "ref" for entity in graph.entities.values()),
        "maxDepth": max(path.count(".") for path in graph.entities),
        "characters": len(graph.render()),
    }


if __name__ == "__main__":
    print("Graph composition only; no JavaScript/C++/natural-language interpreter is implemented.")
    for domain, path in examples():
        graph = load_example(domain, path.name)
        stats = statistics(graph)
        print(f"{domain}/{path.name}: {stats['entities']} entities, {stats['relations']} relations, "
              f"{stats['refs']} refs, depth {stats['maxDepth']}")
