"""Public independent Language X checker. Nod is not a dependency of this module."""

from . import x_rules
from .semantic_model import Model, SCHEMAS
from .x_engine import Checker, catalog
from .x_runtime import Runtime
from .x_syntax import XError
from .x_engine import summary as describe
from . import rt_registry
from .frozen_graph import FrozenGraph

SUPPORTED = [
    "Opaque nested graph contexts with local/ancestor name lookup and no external member access",
    "Int, Bool, finite Float and String; scalar operators and contextual numeric literals",
    "Explicit lexical variables, const bindings, assignment and scalar defaults",
    "Class-owned static functions and instance methods, typed inputs/results, procedures and ordinary recursion",
    "Ordered blocks, if/else, while, return, print and runtime require",
    "User compilation units, exact package imports, public declarations and global dependency initialization",
    "Transparent nondependent scalar/nominal aliases, scalar annotations and nominal layout/type-only views",
    "Ordered records, defaults, alias identity, typed mutable nil, const fields and shallow Copy",
    "Straight-line same-layout constructors, named constructors and ordinary inferred field inputs",
    "Single-layout nominal data match, including explicit narrowing of a type-only view",
    "Numeric Int/Float conversion calls",
    "Structural abstract method contracts and identity-preserving dynamic dispatch for ordinary signatures",
    "Nominal Define types, package-owned introduction layouts, universe formation and opaque proposition evidence",
    "Function types, dependent Pi binders, alpha-equivalent contracts and first-class named static function values",
    "Class-owned complete function contracts, type-argument substitution, higher-order calls and contract partial application",
    "Named formal checks with actual type reports and no runtime effects",
    "Bounded, single-return, effect-free static type computation",
]
UNSUPPORTED = [
    "Recursive/variant structural method signatures, abstract matching and general constructor control flow",
    "General dependent record-field projections, generated proposition schemas and general symbolic term-index normalization",
    "Higher-order proof-call totality, partial arithmetic evidence, zero-input function-value types and mutable type-binding dependency invalidation",
    "Dependent schema-input inference and standard Nat/order library authority/porting",
]


def check(text: str, *, check_only: bool = True, focus: str | None = None,
          composition_only: bool = False):
    if type(check_only) is not bool:
        raise XError("check_only must be Boolean")
    if type(composition_only) is not bool:
        raise XError("composition_only must be Boolean")
    model = Model(text, graph_checks=False)
    if focus is not None and focus not in model.definitions:
        raise XError("The selected trace subject is not a semantic X node")
    checker = Checker(model)
    error, accepted, summary = None, False, {}
    try:
        checker.require("Req_GraphWellFormed", model.goal)
        if not composition_only:
            checker.require("Req_CheckProgram", model.goal)
    except XError as failure:
        error = failure.as_dict()
    else:
        accepted = True
    model = checker.m
    static_accepted = None if composition_only else accepted
    formal_only = any(model.role(node) == "check" for node in model.definitions)
    execution = "not-run" if check_only or composition_only or formal_only or not accepted else "completed"
    runtime = None
    if accepted and not check_only and not composition_only and not formal_only:
        runtime = Runtime(checker)
        try:
            summary = runtime.run()
        except (XError, RecursionError) as failure:
            accepted, execution = False, "failed"
            error = failure.as_dict() if isinstance(failure, XError) else {
                "stage": "limit", "message": "Runtime nesting limit exceeded", "line": 1, "column": 1}
    if checker.formal_reports:
        summary["formalReports"] = describe(checker.formal_reports)
    records = []
    for row in model.records:
        subject, target = row.arguments[0].name, row.arguments[0].name
        if row.name in ("Req_Initialize", "Req_DeclaredType", "Req_Result", "Req_Body", "Req_SortOf", "Req_InContext"):
            target = row.arguments[1].name
        elif row.name in ("Req_Item", "Req_Parameter"):
            target = row.arguments[2].name
        records.append({"id": row.id, "predicate": row.name, "line": row.line, "subject": subject,
                        "focus": target, "role": model.role(subject)})
    events = [{key: value for key, value in event.items() if key != "_value"} for event in checker.events]
    return {
        "accepted": accepted, "staticAccepted": static_accepted, "checkOnly": check_only or composition_only or formal_only,
        "compositionOnly": composition_only, "error": error,
        "compositionAccepted": model.structure_validated, "compositionReport": dict(model.structure_report),
        "programGraph": model.describe() if isinstance(model, FrozenGraph) else {"frozen": False},
        "grammarGraph": model.export() if isinstance(model, FrozenGraph) else None,
        "execution": {"status": execution}, "events": events,
        "roots": [event["id"] for event in events if event["parent"] is None],
        "runtimeTrace": runtime.rt_events if runtime else [],
        "runtimeTraceOmitted": runtime.rt_omitted if runtime else 0,
        "runtimeTraceComplete": not runtime or not runtime.rt_omitted,
        "records": records, "goal": model.goal, "focus": focus, "summary": summary,
        "omittedCalls": 0, "filteredCalls": 0, "traceComplete": True,
        "semantics": "Independent Language X rules; no Nod imports, source generation or semantic fallback",
        "support": {"supported": SUPPORTED, "unsupported": UNSUPPORTED, "fullNodEquivalence": False},
        "decompositionComplete": False,
    }


def program_catalog():
    entries = catalog()
    runtime_entries = rt_registry.catalog()
    for entry in entries:
        entry["runtime"] = rt_registry.for_checking_rule(entry["name"], runtime_entries)
    return {"rules": entries, "supported": SUPPORTED, "unsupported": UNSUPPORTED,
            "runtimePrograms": runtime_entries,
            "writtenRules": len(SCHEMAS),
            "implementedWrittenRules": sum(rule["supported"] for rule in entries if rule["writtenInX"])}
