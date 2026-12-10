"""Shared indexing and policy checks for the canonical merged vocabulary."""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Callable
from pathlib import Path

from AI.worlds import DEFAULT_REGISTRY, Signature, World


ROOT = Path(__file__).parent
ALLOWED_PAYLOADS = frozenset({
    "merge_Time", "merge_DateTime", "merge_Number", "merge_PersonName",
    "merge_OrganizationName", "merge_CountryName", "merge_CityName", "merge_PlaceName",
})
TermFinder = Callable[[str, dict[str, int]], tuple[str, ...]]
GRAMMAR_MODEL = "partial-role-views"


def binding_contract(signature: Signature) -> tuple[str, str, str]:
    if len(signature.roles) == 1:
        return "", "", "unary-target"
    return signature.roles[0], ",".join(signature.roles[1:]), GRAMMAR_MODEL


def descriptions(world: World) -> dict[str, tuple[str, str]]:
    result: dict[str, tuple[str, str]] = {}
    for source in world.files:
        lines = source.read_text(encoding="utf-8").splitlines()
        for index, line in enumerate(lines):
            match = re.fullmatch(r"Relation (\w+)\(([^)]+)\);", line)
            if match is None:
                continue
            if index == 0 or not lines[index - 1].startswith("// "):
                raise ValueError(f"{source.name}:{index + 1}: missing individual relation comment")
            comment = lines[index - 1][3:].strip()
            if not comment:
                raise ValueError(f"{source.name}:{index + 1}: empty relation comment")
            qualified = world.name + "_" + match[1]
            if qualified in result:
                raise ValueError(f"Duplicate commented definition: {qualified}")
            result[qualified] = (source.name, comment)
    if set(result) != set(world.signatures):
        raise ValueError("Commented declarations do not match registered world signatures")
    return result


def merged_world() -> World:
    world = DEFAULT_REGISTRY.world("merge")
    if world.imports or world.rules:
        raise ValueError("merge must be a self-contained declarative vocabulary")
    payloads = {signature.name for signature in world.signatures.values() if signature.payload}
    if payloads != ALLOWED_PAYLOADS:
        raise ValueError(f"Merged value policy mismatch: {sorted(payloads ^ ALLOWED_PAYLOADS)}")
    return world


def migration_sources() -> dict[str, tuple[str, ...]]:
    manifest = json.loads((ROOT / "migration.json").read_text(encoding="utf-8"))
    result: dict[str, list[str]] = {}
    for source, mapping in manifest["mappings"].items():
        for target in mapping.get("targets", [mapping.get("target")]):
            if target is not None:
                result.setdefault(target, []).append(source.split("_", 1)[1])
    for source, mapping in manifest["partial_role_revision"]["mappings"].items():
        result.setdefault(mapping["target"], []).append(source.split("_", 1)[1])
    return {target: tuple(dict.fromkeys(names)) for target, names in result.items()}


def structure(world: World, readings: dict[str, tuple[str, str]]) -> dict:
    sections = {source.name: 0 for source in world.files}
    for filename, _ in readings.values():
        sections[filename] += 1
    return {
        "world": world.name,
        "grammar_model": GRAMMAR_MODEL,
        "runtime_migrated": False,
        "programs_migrated": False,
        "multi_role_binding_policy": {
            "first_role": "existing non-root context anchor",
            "later_roles": "partial named map; bind only stated participants",
            "minimum_bound_later_roles": 1,
            "participants": "proper descendants; each view needs its own direct-child witness",
            "canonical_identity": ["anchor", "qualified_relation"],
            "merge": "compatible union; conflicting roles or payloads are errors",
            "reference_nodes": False,
        },
        "definitions": len(world.signatures),
        "commented_definitions": len(readings),
        "files": sections,
        "unary_definitions": sum(len(signature.roles) == 1 for signature in world.signatures.values()),
        "multi_argument_definitions": sum(len(signature.roles) > 1 for signature in world.signatures.values()),
        "payload_definitions": sum(signature.payload for signature in world.signatures.values()),
        "allowed_payload_relations": sorted(ALLOWED_PAYLOADS),
        "max_node_arity": max(len(signature.roles) for signature in world.signatures.values()),
        "computation_rules": len(world.rules),
    }


def build_corpus(corpus: str, source: Path, output: Path, finder: TermFinder) -> dict:
    if corpus not in {"news", "tinystory"}:
        raise ValueError(f"Unsupported merged vocabulary corpus: {corpus}")
    analysis = json.loads((source / "corpus-analysis.json").read_text(encoding="utf-8"))
    world = merged_world()
    readings = descriptions(world)
    origins = migration_sources()
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(("file", "relation", "roles", "anchor_role", "bindable_roles", "binding_model",
                     "payload_permitted", "reading",
                     "lexical_evidence_term:tokens:documents"))
    supported = 0
    for qualified, signature in world.signatures.items():
        local = qualified.split("_", 1)[1]
        evidence = tuple(dict.fromkeys(
            term for name in (local, *origins.get(qualified, ()))
            for term in finder(name, analysis["word_counts"])
            if term in analysis["word_counts"]
        ))
        supported += bool(evidence)
        filename, reading = readings[qualified]
        writer.writerow((filename, qualified, ",".join(signature.roles),
                         *binding_contract(signature),
                         str(signature.payload).lower(), reading,
                         "; ".join(f"{term}:{analysis['word_counts'][term]}:"
                                   f"{analysis['document_counts'][term]}" for term in evidence)))
    summary = structure(world, readings)
    summary.update({
        "corpus": corpus,
        "definitions_with_lexical_component_evidence": supported,
        "evidence_warning": "Surface words and selected aliases, not sense-disambiguated semantic coverage.",
    })
    if corpus == "news":
        summary.update({"source": analysis["source"], "text_blocks_scanned": analysis["records"],
                        "word_tokens_scanned": analysis["tokens"]})
    else:
        summary.update({"stories_scanned": analysis["stories"],
                        "json_files_scanned": len(analysis["files"]),
                        "story_tokens_scanned": analysis["story_tokens"]})
    output.mkdir(parents=True, exist_ok=True)
    (output / "vocabulary-index.csv").write_text(buffer.getvalue(), encoding="utf-8")
    (output / "vocabulary-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return summary
