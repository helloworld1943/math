"""Compile compact executable Req; legacy inverse helpers are not execution dependencies."""

from __future__ import annotations

from pathlib import PurePosixPath

from nod.language import MAX_SOURCE, LanguageError, parse, run_source

from .reductions import emit, grammar_coverage, lower, term
from .semantic_graph import MAX_REQ as MAX_REQ
from .semantic_graph import SemanticGraph, parse_req
from .direct import DirectDecoder, DirectEncoder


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
        if (not name or len(name) > 255 or name == "main.nod"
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


def build(source: str, sources: dict[str, str] | None = None) -> tuple[SemanticGraph, list[dict[str, str]]]:
    files = source_set(source, sources)
    encoder = DirectEncoder()
    trace = []
    for filename, text in files.items():
        project, reductions = lower(text, filename)
        trace.extend({"file": filename, **reduction} for reduction in reductions)
        if (len(files) == 1 and len(project.members) == 1
                and project.members[0].kind == "package" and project.members[0].value == "main"):
            contents = project.members[0].members
            if len(contents) > 1:
                encoder.encode(term("main", members=contents), "global", "program")
            else:
                for member in contents:
                    encoder.encode(member, "global")
        else:
            encoder.encode(term("unit", filename, members=project.members), "global")
    encoder.link_owners()
    return encoder.graph, trace


def to_req(source: str, sources: dict[str, str] | None = None) -> str:
    try:
        graph, _ = build(source, sources)
        graph.snapshot()
        return graph.render()
    except RecursionError as error:
        raise LanguageError("limit", "Semantic expression nesting is too deep") from error


def compile_req(source: str, sources: dict[str, str] | None = None) -> dict[str, object]:
    """Compile and check executable Req; inverse source generation is not used."""
    try:
        graph, reductions = build(source, sources)
        graph.snapshot()
        text = graph.render()
        result = inspect_req(text)
        return {**result, "req": text, "reqCharacters": len(text), "reductions": reductions}
    except RecursionError as error:
        raise LanguageError("limit", "Req compilation descriptions are too deeply nested") from error


def inspect_req(text: str) -> dict[str, object]:
    from .kernel import execute_req
    try:
        checked = execute_req(text, check_only=True)
        graph = parse_req(text)
        base_stats = graph.snapshot()
        graph.decorate()
        return {
            "baseStats": base_stats, "stats": graph.snapshot(),
            "decorated": graph.render(decorated=True),
            "inferences": [{"rule": rule, "predicate": fact.predicate,
                            "targets": list(fact.targets)} for fact, rule in graph.derived.items()],
            "engine": checked["engine"],
            "validation": "Compact Req checked directly by the shared semantic kernel; no Nod text generated.",
        }
    except RecursionError as error:
        raise LanguageError("limit", "Req execution descriptions are too deeply nested") from error


def generate(graph: SemanticGraph) -> dict[str, str]:
    project = DirectDecoder(graph).root()
    if any(member.kind == "main" for member in project.members):
        if len(project.members) != 1:
            raise LanguageError("req", "An ordered main program cannot mix with other root declarations")
        project = term("project", members=project.members[0].members)
    files = {}
    if any(member.kind == "unit" for member in project.members):
        if not all(member.kind == "unit" for member in project.members):
            raise LanguageError("req", "Source units cannot be mixed with implicit-main declarations")
        for unit in project.members:
            if unit.value in files:
                raise LanguageError("req", "Duplicate filename")
            if any(member.kind != "package" for member in unit.members):
                raise LanguageError("req", "Source units must contain package scopes")
            files[unit.value] = emit(unit)
        if "main.nod" not in files:
            raise LanguageError("req", "A source set needs main.nod")
    elif any(member.kind == "package" for member in project.members):
        if not all(member.kind == "package" for member in project.members):
            raise LanguageError("req", "Explicit package scopes cannot mix with implicit-main declarations")
        files["main.nod"] = emit(project)
    else:
        files["main.nod"] = emit(term("package", "main", members=project.members))
    source_set(files["main.nod"], {name: text for name, text in files.items() if name != "main.nod"})
    for filename, text in files.items():
        try:
            parse(text)
        except LanguageError as error:
            error.file = filename
            raise
    return files


def from_req(text: str) -> dict[str, str]:
    try:
        graph = parse_req(text)
        graph.snapshot()
        files = generate(graph)
        graph.decorate()
        return files
    except RecursionError as error:
        raise LanguageError("limit", "Req or semantic expression nesting is too deep") from error


def analyze_req(text: str) -> dict[str, object]:
    try:
        graph = parse_req(text)
        base_stats = graph.snapshot()
        files = generate(graph)
        graph.decorate()
    except RecursionError as error:
        raise LanguageError("limit", "Req or semantic expression nesting is too deep") from error
    return {
        "source": files["main.nod"],
        "sources": {name: value for name, value in files.items() if name != "main.nod"},
        "files": len(files), "decorated": graph.render(decorated=True),
        "baseStats": base_stats,
        "inferences": [{"rule": rule, "predicate": fact.predicate,
                        "targets": list(fact.targets)} for fact, rule in graph.derived.items()],
        "stats": graph.snapshot(),
        "validation": "Semantic Req roles validated; Nod regenerated without original tokens or source.",
    }


def round_trip(source: str, sources: dict[str, str] | None = None) -> dict[str, object]:
    try:
        graph, reductions = build(source, sources)
        graph.snapshot()
        req = graph.render()
        result = analyze_req(req)
        # Compare normalized semantic constraints, not parser occurrences.
        original_files = source_set(source, sources)
        emitted_files = {"main.nod": result["source"], **result["sources"]}
        for filename, original in original_files.items():
            before, _ = lower(original, filename)
            after, _ = lower(emitted_files[filename], filename)
            if before != after:
                raise LanguageError("reduction", f"Semantic normal-form round trip changed {filename}")
        return {**result, "req": req, "reqCharacters": len(req),
                "reductions": reductions, "coverage": grammar_coverage() | {"grammar": None}}
    except RecursionError as error:
        raise LanguageError("limit", "Semantic expression nesting is too deep") from error


def reference_run(files: dict[str, str]) -> dict[str, object]:
    result = run_source(files["main.nod"], {name: text for name, text in files.items() if name != "main.nod"})
    return {"output": result["output"], "execution": result.get("execution", "Nod runtime"),
            "formalReports": len(result.get("theory", {}).get("reports", []))}
