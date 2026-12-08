"""Nod -> Language X transport; checking receives X text, never original Nod text."""

import inspect
import json
import logging
from pathlib import Path

from nod.language import LanguageError
from . import x_language, semantic_x, semantic_model
from . import independent, x_engine, x_rules, x_runtime, x_syntax
from . import x_values, x_object_rules
from . import x_type_rules, x_type_terms
from . import executor
from . import rt_registry, rt_programs, rt_state
from . import composition
from . import composition_constraints
from . import frozen_graph

ROOT = Path(__file__).parent
REPO = ROOT.parent
LOG = logging.getLogger(__name__)
EXAMPLES = {
    "variable": ("Variable & value", "package main {\n    Int x = 3;\n    print(x);\n}"),
    "calls": ("Ordinary calls", """package main {
    class Functions {}
    static func Functions.twice(Int x) Int { return x + x; }
    Int result = Functions.twice(3);
    print(result);
}"""),
    "reject": ("Wrong argument", """package main {
    class Functions {}
    static func Functions.twice(Int x) Int { return x + x; }
    Int result = Functions.twice(true);
}"""),
    "string": ("Scalar strings", 'package main {String message="Hello, X";print(message+"!");}'),
    "loop": ("Mutable loop", "package main {Int n=0;Int total=0;while(n<4){total=total+n;n=n+1;}print(total);}"),
    "records": ("Records & aliasing", """package main {
class Box {Int n;}
Box original=Box{n:2};Box alias=original;
alias.n=9;print(original.n);print(original==alias);
Box copied;copied=original.Copy();copied.n=5;print(original.n);print(copied.n);
}"""),
    "constructor": ("Constructor & method", """package main {
class Counter {const String label;Int value;}
constructor func Counter(String label,Int value) Counter {this.label=label;this.value=value;}
func Counter.add(Int amount) {this.value=this.value+amount;}
Counter counter=Counter("shared",3);Counter alias=counter;
alias.add(4);print(counter.value);print(counter==alias);print(counter);
}"""),
    "nil": ("Shared nil", """package main {
class Link {Int value;Link next;}
Link a;Link b;a.next.value=7;
print(a==b);print(a.next==b.next);print(b.next.value);print(a);
}"""),
    "match": ("View & match", """package main {
class Box {Int value;}
Box box=Box{value:3};@@Box erased=box;
match erased {case Box known {known.value=7;}}
print(box.value);
}"""),
    "full-string": ("Strings & fields", (REPO / "nod/string_example.nod").read_text()),
    "function-values": ("Function values", """package main {
class Functions {}
TypeAlias H=Int->Int;
static func Functions.inc(Int value) Int {return value+1;}
static func Functions.twice(H h,Int value) Int {return h(h(value));}
H callback=Functions.inc;
print(callback(3));print(Functions.twice(callback,3));
}"""),
    "dependent-contract": ("Dependent contract", """package main {
class Functions:Sort(2) {public TypeAlias Identity=((T:Type)->(x:T)->T);}
static func Identity Functions.id {return x;}
print(Functions.id(Int,3));print(Functions.id(Float,2));print(Functions.id(String,"hello"));
}"""),
    "defined-data": ("X data rules / explicit layouts", """package main {
Define Nat:Type;
class Zero {}constructor func Zero() Zero@Nat {}
class Succ {const Nat previous;}constructor func Succ(Nat previous) Succ@Nat {this.previous=previous;}
class Numbers {}static func Numbers.toInt(Nat n) Int {
match n {case Zero z {return 0;}case Succ s {return 1+Numbers.toInt(s.previous);}}}
Nat three=Succ(Succ(Succ(Zero())));print(Numbers.toInt(three));
}"""),
    "formal-check": ("X formal proof check", """package main {
Define Claim:Prop;
class Introduction {}
constructor func Introduction() Introduction@Claim {}
@@Claim evidence=Introduction();
check evidence:Claim;
print("This statement must not execute during formal checking.");
}"""),
    "abstract": ("Abstract dispatch", (REPO / "nod/abstract_example.nod").read_text()),
    "evidence": ("All / Exists evidence", (REPO / "nod/proposition_example.nod").read_text()),
    "named-families": ("Named family cases", (REPO / "nod/named_family_example.nod").read_text()),
    "nat": ("Installed Nat library", (REPO / "nod/nat_example.nod").read_text()),
    "order": ("Installed Nat order", (REPO / "nod/nat_order_example.nod").read_text()),
}


def example_catalog():
    unsupported = {"evidence", "named-families", "nat", "order"}
    return [
        {"id": key, "name": label, "source": source,
         "expectedStatus": "unsupported" if key in unsupported else "rejected" if key == "reject" else "accepted",
         "group": "Nod-only references" if key in unsupported else
                  "Expected rejections" if key == "reject" else "Supported X examples"}
        for key, (label, source) in EXAMPLES.items()
    ]


def catalog(grammar_debug=False):
    if not grammar_debug:
        programs = independent.program_catalog()
        return {
            **programs, "grammar": [],
            "vocabulary": [{"name": name, "role": schema.role or "relation",
                            "arguments": schema.arguments, "rest": schema.rest}
                           for name, schema in semantic_model.SCHEMAS.items()],
            "examples": example_catalog(),
            "standaloneExample": (ROOT / "direct_example.x").read_text(encoding="utf-8"),
            "composition": composition.COMPOSITION.report(),
            "shared": [{"name": title, "source": inspect.getsource(module)} for title, module in (
                ("Independent node/Req syntax", x_syntax),
                ("Shared immutable semantic graph and schemas", semantic_model),
                ("Generic composition-schema loader and template matcher", composition),
                ("Generic graph-wide composition constraints", composition_constraints),
                ("Frozen grammar/build output and independent graph builder", frozen_graph),
                ("X judgment scheduling, contexts and fact access", x_engine),
                ("Nominal views and immutable access/call contracts", x_values),
                ("Independent record and construction rules", x_object_rules),
                ("Universe/Pi terms, alpha equality and binder substitution", x_type_terms),
                ("Independent type formation, contracts and formal checking", x_type_rules),
                ("Independent scalar storage and function runtime", x_runtime),
                ("Runtime registry, actual RT dispatch and bounded traces", rt_registry),
                ("Complete registered Req_xxx_RT execution programs", rt_programs),
                ("Runtime cell/frame/instance representation", rt_state),
                ("Independent check/report API", independent),
            )],
            "largeRules": sum(rule["large"] for rule in programs["rules"]),
            "structuralRules": {},
            "mode": "Every written X relation has a real independent core implementation. This is NOT a full Nod coverage claim: advanced unsupported forms remain listed explicitly.",
        }
    from . import nod_rules, semantic_backend
    rules = nod_rules.catalog()
    return {
        "rules": rules,
        "grammar": [{"name": name, "kind": kind} for name, kind in x_language.grammar_predicates().items()] if grammar_debug else [],
        "vocabulary": [{"name": name, "role": schema.role or "relation", "arguments": schema.arguments,
                        "rest": schema.rest} for name, schema in semantic_model.SCHEMAS.items()],
        "examples": example_catalog(),
        "shared": [
            {"name": "Semantic graph vocabulary and relation validation", "source": inspect.getsource(semantic_model)},
            {"name": "Nod-to-semantic-graph lowering", "source": inspect.getsource(semantic_x)},
            {"name": "Semantic graph to backend structures (internal compiler)", "source": inspect.getsource(semantic_backend)},
            {"name": "Actual-call tracing / per-world Req dispatch / bootstrap", "source": inspect.getsource(nod_rules)},
            {"name": "Original Nod World bootstrap", "source": inspect.getsource(nod_rules.World.__init__)
             + "\n" + inspect.getsource(nod_rules.World.add_source)},
            {"name": "Shared dependent type and static-term operations", "source": (REPO / "nod/type_terms.py").read_text()},
            {"name": "Complete Nod grammar", "source": (REPO / "nod/grammar.lark").read_text()},
        ],
        "largeRules": sum(rule["large"] for rule in rules),
        "structuralRules": {
            name: {"source": inspect.getsource(function), "line": inspect.getsourcelines(function)[1],
                   "file": "bridges_layers/semantic_model.py",
                   "physicalLines": len(inspect.getsourcelines(function)[0])}
            for name, function in ((name, semantic_model.validate_record) for name in semantic_model.SCHEMAS)
        },
        "mode": "Existing semantics extraction; complete small-rule decomposition is not yet achieved",
    }


def post(handler):
    if handler.headers.get_content_type() != "application/json":
        handler.close_connection = True
        handler.json_reply(415, {"ok": False, "error": "Expected application/json"})
        return
    try:
        length = int(handler.headers.get("Content-Length", "0"))
    except ValueError:
        length = 0
    if not 0 < length <= 10_000_000 or handler.headers.get("Transfer-Encoding"):
        handler.close_connection = True
        handler.json_reply(413, {"ok": False, "error": "Invalid or oversized request"})
        return
    try:
        payload = json.loads(handler.rfile.read(length).decode("utf-8"))
        if not isinstance(payload, dict):
            raise x_syntax.XError("Expected a JSON request object")
        grammar_debug = handler.path.startswith("/api/grammar-x/")
        language = x_language if grammar_debug else semantic_x
        if handler.path.endswith("/translate"):
            if set(payload) - {"source", "sources"} or not isinstance(payload.get("source"), str):
                raise x_syntax.XError("Provide Nod source and optional filename-keyed sources")
            result = language.translate(payload["source"], payload.get("sources"))
        elif handler.path == "/api/reference-nod/check":
            if set(payload) - {"source", "sources"} or not isinstance(payload.get("source"), str):
                raise x_syntax.XError("Provide Nod reference source and optional sources")
            from nod.language import run_source
            try:
                oracle = run_source(payload["source"], sources=payload.get("sources"), check_only=True)
            except LanguageError as error:
                result = {"accepted": False, "error": error.as_dict(), "reference": "Nod specification checker only"}
            else:
                result = {"accepted": True, "reference": "Nod specification checker only",
                          "output": oracle["output"], "classes": len(oracle["classes"]),
                          "functions": len(oracle["functions"])}
        else:
            independent_request = handler.path == "/api/x/check"
            allowed = {"text", "check_only", "focus"} | ({"composition_only"} if independent_request else set())
            if (set(payload) - allowed or not isinstance(payload.get("text"), str)
                    or type(payload.get("check_only", True)) is not bool
                    or type(payload.get("composition_only", False)) is not bool):
                raise x_syntax.XError("Provide Language X text, optional Boolean check_only, and optional focus node")
            if grammar_debug or handler.path == "/api/reference-x/check":
                from . import nod_rules
                checker = nod_rules.check_grammar if grammar_debug else nod_rules.check
            else:
                checker = executor.execute
            options = {"check_only": payload.get("check_only", True), "focus": payload.get("focus")}
            if independent_request:
                options["composition_only"] = payload.get("composition_only", False)
            result = checker(payload["text"], **options)
    except (LanguageError, x_syntax.XError) as error:
        handler.json_reply(400, {"ok": False, "error": str(error), "details": error.as_dict()})
    except (ValueError, UnicodeError) as error:
        handler.json_reply(400, {"ok": False, "error": f"Invalid request: {error}"})
    except RecursionError:
        handler.json_reply(400, {"ok": False, "error": "Checking / description nesting limit exceeded"})
    except Exception:
        LOG.exception("Unexpected Language X checker failure")
        handler.json_reply(500, {"ok": False, "error": "Internal error; see server log"})
    else:
        handler.json_reply(200, {"ok": True, **result})
