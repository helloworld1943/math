"""Public, source-free requirement execution and explicitly separate Nod comparison."""

from __future__ import annotations

import ast
import importlib
import importlib.util
from pathlib import Path

from .language import BridgesError
from .relations import SCHEMAS, parse_relations
from .req_programs import REGISTRY, load
from .req_services import Engine, ExecutionError


SUPPORTED = [
    "Int/Bool/Float/String literals, contextual numeric literals and same-type scalar operators",
    "plain and primitive @@ views; transparent nondependent TypeAlias",
    "ordinary class-owned functions and static methods, recursive ordinary calls",
    "ordered blocks, lexical locals, assignment, if/else, while, return, print, require",
    "global dependency initialization including transitive ordinary-function dependencies",
    "multiple files/packages, exact imports, ancestor-private and public binding lookup",
    "ordinary nominal record literals, ordered fields, default/nil, alias identity, shallow Copy",
    "ordinary instance methods and straight-line same-layout constructors with explicit parameter types",
    "const bindings/fields, explicit receiver and arity/type checking",
]
UNSUPPORTED = [
    "Define semantic families and nontrivial layout/refinement views",
    "dependent Pi binders and named whole-function contracts",
    "inferred constructor schema parameters",
    "higher-universe storage and static beta/delta evaluation",
    "Prop generators, evidence ownership/opacity/totality, proof reports",
    "abstract structural interfaces and exhaustive match narrowing",
    "formal check commands and protected sys.numbers Peano/order programs",
    "general constructor control flow",
]


def _validate(e):
    from .req_programs.graph import index, ExternalReference
    from .req_programs import records, functions, bindings
    index(e)
    if set(REGISTRY) != set(SCHEMAS):
        raise RuntimeError("Rule registry does not cover the relation schema")
    for fact in e.db.facts:
        if not REGISTRY[fact.predicate].supported:
            e.invoke(fact, "validate")
    for fact in e.db.all("Req_ExternalReference"):
        ExternalReference.resolve(e, fact)
    records.prepare(e)
    functions.prepare(e)
    # Every declared symbol must have an explicit semantic role. Provenance,
    # spelling and the original source are never used to fill missing facts.
    for symbol in sorted(e.db.symbols):
        if symbol not in e.definitions:
            e.fail(None, f"Symbol {symbol} has no defining fact", "validation")
        definition = e.definitions[symbol]
        if definition.predicate not in ("Req_Package", "Req_Builtin") and symbol not in e.contexts:
            e.fail(definition, "Every nonbuiltin semantic node requires an explicit lexical context", "validation")
    placements = {}
    for predicate in ("Req_TopLevel", "Req_Statement"):
        for fact in e.db.all(predicate):
            placements.setdefault(fact.args[2], []).append(fact)
    for symbol, definition in e.definitions.items():
        if definition.predicate in ("Req_Assign", "Req_Return", "Req_Print", "Req_Require", "Req_Evaluate",
                                    "Req_If", "Req_While") and len(placements.get(symbol, ())) != 1:
            e.fail(definition, "Executable statements require exactly one ordered placement", "validation")
        if definition.predicate in ("Req_HasType", "Req_TypeAlias", "Req_IsClass", "Req_Method",
                                    "Req_StaticFunction", "Req_Constructor"):
            if symbol not in e.names:
                e.fail(definition, "Every declaration requires an explicit binding name", "validation")
            field = any(row.args[1] == symbol for row in e.db.all("Req_ClassField"))
            class_alias = definition.predicate == "Req_TypeAlias" and e.contexts.get(symbol) in e.fields
            if not field and not class_alias and len(placements.get(symbol, ())) != 1:
                e.fail(definition, "Declarations require exactly one explicit ordered placement", "validation")
    for fact in e.db.facts:
        owner = fact.args[0]
        seen = set()
        while owner not in e.functions and owner in e.contexts and owner not in seen:
            seen.add(owner)
            owner = e.contexts[owner]
        e.current_function = owner if owner in e.functions else None
        e.invoke(fact, "validate")
        e.trace.append({"rule": fact.predicate, "line": fact.line, "status": "validated"})
    e.current_function = None
    # An expression can be unused, but its obligations are still conjunctive.
    for node, fact in e.definitions.items():
        if REGISTRY[fact.predicate].infer is not None:
            e.infer(node)
    bindings.schedule(e)


def run_relations(text: str, *, check_only: bool = False) -> dict:
    """Parse canonical facts, independently check all obligations, then execute.

    Unsupported rules raise stage='unsupported'; there is no Nod fallback.
    Successful checking certifies this supported program, not the whole Nod language.
    """
    if not isinstance(text, str) or type(check_only) is not bool:
        raise ExecutionError("input", "text must be a String and check_only a Boolean")
    if len(text) > 4000000:
        raise ExecutionError("limit", "Requirement input exceeds 4000000 characters")
    load()
    parsed = parse_relations(text)
    engine = Engine(parsed)
    _validate(engine)
    if not check_only:
        for package in engine.package_order:
            if package not in engine.reachable:
                continue
            for variable in engine.initialization:
                if engine.package(variable) == package:
                    engine.execute(variable, engine.globals)
            for item in engine.db.ordered("Req_TopLevel", package):
                node = item.args[2]
                if engine.definition(node).predicate not in (
                    "Req_HasType", "Req_IsClass", "Req_TypeAlias", "Req_Method",
                    "Req_StaticFunction", "Req_Constructor",
                ):
                    engine.execute(node, engine.globals)
    variables, objects = engine.serialize()
    functions = []
    for node, fact in engine.functions.items():
        selector = engine.db.one("Req_FunctionName", node, True).args[1]
        result = engine.signatures[node].arguments[-1]
        result_name = engine.type_name(result.name) if result.name in engine.fields else str(result)
        functions.append({
            "name": engine.type_name(fact.args[1]) + ("." + selector if selector else ""),
            "returns": None if result.name == "Void" else result_name,
            "semanticReturns": None if result.name == "Void" else result_name,
            "public": engine.db.has("Req_Public", node),
            "constructor": fact.predicate == "Req_Constructor",
            "static": fact.predicate == "Req_StaticFunction",
            "owner": engine.type_name(fact.args[1]),
        })
    return {
        "output": engine.output, "variables": variables, "objects": objects, "steps": engine.steps,
        "checked": True, "checkOnly": check_only, "execution": "independent requirement programs",
        "ruleTrace": engine.trace, "ruleStats": engine.stats,
        "initializationOrder": list(engine.initialization),
        "functions": functions,
        "proofReports": [],
        "support": {"status": "supported-program", "fullNodEquivalence": False,
                    "supported": SUPPORTED, "unsupported": UNSUPPORTED},
        "fullEquivalence": False,
    }


def _source_entry(module_name):
    module = importlib.import_module(module_name)
    path = Path(module.__file__).resolve()
    root = Path(__file__).resolve().parents[1]
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    lines = set()
    docstrings = set()
    declarations = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if not isinstance(node, ast.Module):
                declarations.add(node.lineno)
            if node.body and isinstance(node.body[0], ast.Expr):
                first = node.body[0]
                if isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                    docstrings.update(range(first.lineno, first.end_lineno + 1))
    for node in ast.walk(tree):
        if isinstance(node, (ast.stmt, ast.expr)) and not isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                continue
            # Count physical lines carrying executable/declarative AST, not blanks.
            if not isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.lineno not in docstrings:
                lines.add(node.lineno)
    return {"file": str(path.relative_to(root)), "source": source, "implementationLines": len(lines),
            "declarationLines": len(declarations),
            "physicalLines": len(source.splitlines()), "sourceRange": [1, len(source.splitlines())],
            "counting": "Distinct AST statement/expression starting lines; complete grouped file; imports/docstrings excluded"}


def program_catalog() -> dict:
    """Only registered files are returned; callers cannot select arbitrary paths."""
    load()
    files = {rule.module: _source_entry(rule.module) for rule in REGISTRY.values()}
    programs = []
    for name, rule in sorted(REGISTRY.items()):
        group = sorted(other.name for other in REGISTRY.values() if other.module == rule.module)
        programs.append({
            "name": name, **files[rule.module], "concepts": list(rule.concepts),
            "dependsOn": list(rule.depends_on), "sharedServices": list(rule.services),
            "groupedWith": group, "implementationUnit": rule.module,
            "validation": rule.supported and rule.validate is not None,
            "execution": rule.supported and (rule.evaluate is not None or rule.execute is not None),
            "typeInterpretation": rule.supported and rule.type_value is not None,
            "supported": rule.supported,
            "sourceAccounting": "Grouped file shared by listed programs; do not sum this file once per predicate",
        })
    shared = [
        {"name": name, **_source_entry(module), "concepts": concepts}
        for name, module, concepts in (
            ("graph-state-dispatch", "bridges.req_services",
             ["fact indexes", "immutable Type", "mutable lexical frames", "bounded dispatch", "serialization"]),
            ("schema-parser", "bridges.relations", ["relation syntax", "structural schemas", "canonical Node graph"]),
            ("registry", "bridges.req_programs", ["declarative hook registry", "explicit grouped implementations"]),
            ("scheduler-and-api", "bridges.execution",
             ["declared phase scheduler", "rule invocation", "explicit comparison oracle", "catalog"]),
        )
    ]
    entries = {entry["file"]: entry for entry in [*files.values(), *shared]}
    module_files = {module: entry["file"] for module, entry in files.items()}
    module_files.update({
        "bridges.req_services": "bridges/req_services.py",
        "bridges.relations": "bridges/relations.py",
        "bridges.req_programs": "bridges/req_programs/__init__.py",
        "bridges.execution": "bridges/execution.py",
    })
    imports, external_imports = {}, {}
    for module, file in module_files.items():
        package = module if module == "bridges.req_programs" else module.rpartition(".")[0]
        dependencies = set()
        external = set()
        for node in ast.walk(ast.parse(entries[file]["source"])):
            if isinstance(node, ast.ImportFrom):
                target = ("." * node.level) + (node.module or "")
                resolved = importlib.util.resolve_name(target, package) if node.level else target
                if resolved in module_files and module_files[resolved] != file:
                    dependencies.add(module_files[resolved])
                elif resolved not in module_files:
                    external.add(resolved)
            elif isinstance(node, ast.Import):
                external.update(alias.name for alias in node.names if alias.name not in module_files)
        imports[file] = sorted(dependencies)
        external_imports[file] = sorted(external)
    for entry in [*programs, *shared]:
        entry["fileDependencies"] = imports[entry["file"]]
        entry["externalModuleDependencies"] = external_imports[entry["file"]]
        closure, pending = set(), [entry["file"]]
        while pending:
            file = pending.pop()
            if file not in closure:
                closure.add(file)
                pending.extend(imports[file])
        entry["dependencyClosureFiles"] = sorted(closure)
        entry["dependencyClosureImplementationLines"] = sum(entries[file]["implementationLines"] for file in closure)
    return {"programs": programs, "sharedServices": shared, "fullNodEquivalence": False,
            "support": {"supported": SUPPORTED, "unsupported": UNSUPPORTED},
            "metrics": {"uniqueProgramFiles": len(files),
                        "uniqueProgramImplementationLines": sum(entry["implementationLines"] for entry in files.values()),
                        "sharedServiceImplementationLines": sum(entry["implementationLines"] for entry in shared)}}


def _failure(error):
    return {"ok": False, "error": {"stage": getattr(error, "stage", "internal"),
            "message": getattr(error, "message", str(error)),
            "line": getattr(error, "line", 1), "column": getattr(error, "column", 1)}}


def _observable(result):
    """Canonical rooted alias graph; generated object IDs do not affect equality."""
    objects = {item["id"]: item for item in result.get("objects", [])}
    seen = {}
    def value(item):
        if isinstance(item, dict) and ("object" in item or "ref" in item):
            number = item.get("object", item.get("ref"))
            if number in seen:
                return {"alias": seen[number]}
            seen[number] = len(seen) + 1
            obj = objects[number]
            return {"id": seen[number], "type": obj["type"], "nil": obj["nil"],
                    "fields": {name: value(child) for name, child in sorted(obj["fields"].items())}}
        return item
    functions = [function for function in result.get("functions", ()) if not function.get("implicit")]
    return {
        "output": result.get("output", []),
        "variables": {name: value(item) for name, item in sorted(result.get("variables", {}).items())},
        "publicResultTypes": sorted(
            (function["name"], function.get("semanticReturns", function["returns"]))
            for function in functions if function["public"]
        ),
        "constructorRelationships": sorted(
            (function["owner"], function.get("semanticReturns", function["returns"]))
            for function in functions if function["constructor"]
        ),
    }


def compare_nod(source: str, sources: dict | None = None) -> dict:
    """Nod is an explicit comparison ORACLE only, never an execution dependency."""
    from .nod_adapter import translate
    from nod.language import LanguageError, run_source as nod_oracle
    from .language import BridgesError
    try:
        lowered = translate(source, sources=sources, check=False)
        requirement = {"ok": True, **run_relations(lowered["text"])}
    except (BridgesError, LanguageError) as error:
        requirement = _failure(error)
    try:
        original = {"ok": True, **nod_oracle(source, sources=sources)}
    except LanguageError as error:
        original = _failure(error)
    differences = []
    if requirement["ok"] and original["ok"]:
        left, right = _observable(requirement), _observable(original)
        differences = [key for key in left if left[key] != right[key]]
    elif requirement["ok"] != original["ok"]:
        differences = ["acceptance"]
    else:
        left, right = requirement["error"]["stage"], original["error"]["stage"]
        semantic = {"semantic", "binding", "checker", "type", "visibility", "ownership"}
        # Unsupported and resource failures are not equivalent static rejection.
        if left != right or left in {"unsupported", "internal", "limit", "input"}:
            if not (left in semantic and right in semantic):
                differences = ["failureStage"]
    return {"requirementRun": requirement, "originalRun": original,
            "equivalent": not differences, "differences": differences,
            "comparisonScope": "output, rooted global alias/state graphs, public semantic result types, constructor relationships, or failure stage; not full proof/type equivalence",
            "fullNodEquivalence": False}


def main() -> int:
    """Run a saved node/Req program without loading the Nod parser or runtime."""
    import argparse
    import json
    import sys

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("program", type=Path, help="Explicit path to a node/Req description")
    parser.add_argument("--check-only", action="store_true", help="Validate without executing statements")
    parser.add_argument("--trace", action="store_true", help="Include the complete rule trace and counters")
    args = parser.parse_args()
    try:
        result = run_relations(args.program.read_text(encoding="utf-8"), check_only=args.check_only)
        if not args.trace:
            result = {key: value for key, value in result.items() if key not in ("ruleTrace", "ruleStats")}
        print(json.dumps(result, indent=2))
        return 0
    except (BridgesError, OSError, UnicodeError) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
