"""Scan every blank-line-delimited news text block into aggregate lexical evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
TOKEN = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*", re.UNICODE)


def scan(source: Path, output: Path) -> dict:
    if source.resolve() == output.resolve():
        raise ValueError("The aggregate output must not overwrite the source dataset")
    words: Counter[str] = Counter()
    documents: Counter[str] = Counter()
    record_words: set[str] = set()
    digest = hashlib.sha256()
    byte_count = characters = lines = nonempty_lines = records = tokens = 0
    in_record = False
    with source.open("rb") as stream:
        for raw in stream:
            digest.update(raw)
            byte_count += len(raw)
            text = raw.decode("utf-8")
            lines += 1
            characters += len(text)
            if not text.strip():
                if in_record:
                    records += 1
                    documents.update(record_words)
                    record_words.clear()
                    in_record = False
                continue
            nonempty_lines += 1
            in_record = True
            found = TOKEN.findall(text.casefold().replace("\u2019", "'"))
            words.update(found)
            record_words.update(found)
            tokens += len(found)
    if in_record:
        records += 1
        documents.update(record_words)
    if records == 0 or tokens == 0:
        raise ValueError(f"No nonempty news text records with word tokens in {source}")
    result = {
        "method": "Full streaming scan; records are nonempty text blocks separated by blank lines.",
        "record_warning": "Text blocks are not verified article boundaries; no deduplication or semantic extraction.",
        "tokenization": "Casefolded Unicode letter words with internal apostrophes; curly apostrophes normalized.",
        "source": {"file": source.name, "bytes": byte_count, "sha256": digest.hexdigest()},
        "records": records,
        "lines": lines,
        "nonempty_lines": nonempty_lines,
        "characters": characters,
        "tokens": tokens,
        "unique_surface_forms": len(words),
        "word_counts": dict(sorted(words.items(), key=lambda item: (-item[1], item[0]))),
        "document_counts": dict(sorted(documents.items(), key=lambda item: (-item[1], item[0]))),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items()
                      if key not in {"word_counts", "document_counts"}}, indent=2))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "cleannews" / "news.txt")
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("corpus-analysis.json"))
    arguments = parser.parse_args()
    scan(arguments.input, arguments.output)
