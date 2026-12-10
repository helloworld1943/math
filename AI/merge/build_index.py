"""Build a single merged vocabulary index with separate evidence for both corpora."""

from __future__ import annotations

import argparse
import csv
import io
import json
import tempfile
from pathlib import Path

from AI.news.build_index import terms as news_terms
from AI.tinystory.build_index import terms as story_terms

from .vocabulary import ROOT, binding_contract, build_corpus, descriptions, merged_world, structure


def build(output: Path = ROOT) -> dict:
    world = merged_world()
    readings = descriptions(world)
    evidence: dict[str, dict[str, str]] = {}
    summaries = {}
    with tempfile.TemporaryDirectory(prefix="merge-index-") as directory:
        for corpus, finder in (("news", news_terms), ("tinystory", story_terms)):
            destination = Path(directory) / corpus
            summaries[corpus] = build_corpus(corpus, ROOT.parent / corpus, destination, finder)
            with (destination / "vocabulary-index.csv").open(newline="", encoding="utf-8") as stream:
                evidence[corpus] = {row["relation"]: row["lexical_evidence_term:tokens:documents"]
                                    for row in csv.DictReader(stream)}
    manifest = json.loads((ROOT / "migration.json").read_text(encoding="utf-8"))
    origins: dict[str, list[str]] = {}
    for source, mapping in manifest["mappings"].items():
        for target in mapping.get("targets", [mapping.get("target")]):
            if target is not None:
                origins.setdefault(target, []).append(source)
    revision = manifest["partial_role_revision"]
    for source, mapping in revision["mappings"].items():
        origins.setdefault(mapping["target"], []).append(source)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(("file", "relation", "roles", "anchor_role", "bindable_roles", "binding_model",
                     "payload_permitted", "reading",
                     "former_relations", "news_term:tokens:blocks", "story_term:tokens:documents"))
    for qualified, signature in world.signatures.items():
        filename, reading = readings[qualified]
        writer.writerow((filename, qualified, ",".join(signature.roles),
                         *binding_contract(signature),
                         str(signature.payload).lower(), reading,
                         "; ".join(origins.get(qualified, ())),
                         evidence["news"][qualified], evidence["tinystory"][qualified]))
    summary = structure(world, readings)
    summary.update({
        "source_definitions": manifest["source_definitions"],
        "mapped_source_definitions": len(manifest["mappings"]),
        "partial_role_revision": {
            key: value for key, value in revision.items() if key != "mappings"
        },
        "corpora": {
            corpus: {key: value for key, value in values.items()
                     if key in {"definitions_with_lexical_component_evidence", "source",
                                "text_blocks_scanned", "word_tokens_scanned", "stories_scanned",
                                "json_files_scanned", "story_tokens_scanned"}}
            for corpus, values in summaries.items()
        },
        "evidence_warning": "Separate lexical evidence only; not semantic coverage or translation accuracy.",
    })
    output.mkdir(parents=True, exist_ok=True)
    (output / "vocabulary-index.csv").write_text(buffer.getvalue(), encoding="utf-8")
    (output / "vocabulary-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT)
    arguments = parser.parse_args()
    build(arguments.output)
