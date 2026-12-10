"""Scan local TinyStories records into aggregate evidence, without copying stories."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
TOKEN = re.compile(r"[a-z]+(?:'[a-z]+)?")


def scan(directory: Path, output: Path) -> None:
    paths = sorted(directory.glob("*.json"))
    if not paths:
        raise ValueError(f"No JSON story files in {directory}")
    words: Counter[str] = Counter()
    documents: Counter[str] = Counter()
    prompts: Counter[str] = Counter()
    features: Counter[str] = Counter()
    sources: Counter[str] = Counter()
    records = []
    total = characters = tokens = 0
    for path in paths:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        rows = json.loads(raw)
        if not isinstance(rows, list):
            raise ValueError(f"{path.name}: expected an array")
        for index, row in enumerate(rows):
            if not isinstance(row, dict) or not isinstance(row.get("story"), str):
                raise ValueError(f"{path.name}[{index}]: expected a story string")
            instruction = row.get("instruction")
            if not isinstance(instruction, dict):
                raise ValueError(f"{path.name}[{index}]: expected instruction metadata")
            prompt_words = instruction.get("words")
            labels = instruction.get("features")
            source = row.get("source")
            if (not isinstance(prompt_words, list) or not all(isinstance(item, str) for item in prompt_words)
                    or not isinstance(labels, list) or not all(isinstance(item, str) for item in labels)
                    or not isinstance(source, str)):
                raise ValueError(f"{path.name}[{index}]: invalid concept/feature/source metadata")
            story_words = TOKEN.findall(row["story"].lower())
            words.update(story_words)
            documents.update(set(story_words))
            prompts.update(word.lower() for word in prompt_words)
            features.update(labels)
            sources.update((source,))
            characters += len(row["story"])
            tokens += len(story_words)
        total += len(rows)
        records.append({"file": path.name, "bytes": len(raw), "sha256": digest, "stories": len(rows)})
        print(f"{path.name}: {len(rows):,} stories; {total:,} total", flush=True)
        del raw, rows
    result = {
        "method": "Every story and instruction record in every top-level JSON file; no sampling.",
        "tokenization": "Lowercase ASCII words with optional internal apostrophes; surface forms, not lemmas.",
        "limitations": "Word/document frequencies are lexical evidence, not semantic extraction or graph coverage.",
        "files": records,
        "stories": total,
        "story_characters": characters,
        "story_tokens": tokens,
        "unique_surface_forms": len(words),
        "source_counts": dict(sources.most_common()),
        "feature_counts": dict(features.most_common()),
        "prompt_word_counts": dict(prompts.most_common()),
        "word_counts": dict(words.most_common()),
        "document_counts": dict(documents.most_common()),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    print(f"Wrote aggregates for {total:,} stories to {output}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "TinyStories_all_data")
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("corpus-analysis.json"))
    arguments = parser.parse_args()
    scan(arguments.input, arguments.output)
