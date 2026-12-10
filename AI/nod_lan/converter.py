"""Nod -> readable annotated u+ -> shared semantic-kernel execution."""

from __future__ import annotations

from pathlib import PurePosixPath

from nod.language import MAX_SOURCE, LanguageError

from .codec import Encoder
from .reductions import lower, term
from .semantic_graph import RelGraph, parse_rel


def source_set(source: str, sources: dict[str, str] | None = None) -> dict[str, str]:
    if not isinstance(source, str) or (sources is not None and not isinstance(sources, dict)):
        raise LanguageError("input", "Provide source text and filename-keyed sources")
    additional = {} if sources is None else sources
    if len(additional) > 32:
        raise LanguageError("limit", "At most 32 additional files")
    if any(not isinstance(name, str) or not isinstance(text, str) for name, text in additional.items()):
        raise LanguageError("input", "sources must map filenames to text")
    result = {"main.nod": source}
    for name in sorted(additional):
        if (not name or len(name) > 255 or name == "main.nod" or name != name.strip()
                or PurePosixPath(name).is_absolute()
                or any(part in ("", ".", "..") for part in name.split("/"))
                or any(char in name for char in "\\:")
                or any(ord(char) < 32 or ord(char) == 127 for char in name)):
            raise LanguageError("input", f"Invalid additional filename: {name!r}")
        result[name] = additional[name]
    if any(len(text) > MAX_SOURCE for text in result.values()):
        raise LanguageError("limit", "Source exceeds 32000 characters")
    if sum(map(len, result.values())) > MAX_SOURCE * 4:
        raise LanguageError("limit", "At most 128000 aggregate source characters")
    return result


def build(source: str, sources: dict[str, str] | None = None) -> tuple[RelGraph, list[dict[str, str]]]:
    files = source_set(source, sources)
    encoder = Encoder()
    trace = []
    for filename, text in files.items():
        project, reductions = lower(text, filename)
        trace.extend({"file": filename, **reduction} for reduction in reductions)
        if (len(files) == 1 and len(project.members) == 1
                and project.members[0].kind == "package" and project.members[0].value == "main"):
            members = project.members[0].members
            if len(members) == 1 and members[0].kind == "class":
                encoder.encode(members[0], "global")
            else:
                encoder.encode(term("main", members=members), "global", "program")
        else:
            encoder.encode(term("unit", filename, members=project.members), "global")
    return encoder.graph, trace


def to_rel(source: str, sources: dict[str, str] | None = None) -> str:
    try:
        graph, _ = build(source, sources)
        graph.snapshot()
        return graph.render()
    except RecursionError as error:
        raise LanguageError("limit", "Semantic compilation nesting is too deep") from error


def inspect_rel(text: str) -> dict[str, object]:
    from .kernel import execute_rel
    try:
        checked = execute_rel(text, check_only=True)
        graph = parse_rel(text)
        base_stats = graph.snapshot()
        graph.decorate()
        return {
            "baseStats": base_stats, "stats": graph.snapshot(),
            "diagram": checked["diagram"],
            "expanded": graph.render(annotated=False),
            "explicitU": graph.explicit_u(),
            "decorated": graph.render(decorated=True),
            "inferences": [{"rule": rule, "relation": rel.name, "arguments": list(rel.arguments)}
                           for rel, rule in graph.derived.items()],
            "engine": checked["engine"],
            "validation": "Annotated Rel graph checked directly; no Nod source reconstructed.",
        }
    except RecursionError as error:
        raise LanguageError("limit", "Semantic checking nesting is too deep") from error


def compile_rel(source: str, sources: dict[str, str] | None = None) -> dict[str, object]:
    try:
        graph, reductions = build(source, sources)
        graph.snapshot()
        text = graph.render()
        return {**inspect_rel(text), "rel": text, "characters": len(text), "reductions": reductions}
    except RecursionError as error:
        raise LanguageError("limit", "Semantic compilation nesting is too deep") from error
