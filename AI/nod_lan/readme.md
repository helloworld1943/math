# Nod → compact Req → execution

The target is now **a compact executable graph**, not reconstruction of Nod
source. Req is checked and executed directly through the **shared Nod semantic
kernel**, as selected for full-language compatibility. No Nod source is emitted
or parsed on the Req execution path.

This reuses Nod's checker/value machinery. It is **not** an independent
reimplementation of Nod's type theory or runtime.

## Run the demo

From the repository root, using the existing Nod dependencies:

```sh
.venv/bin/python -m AI.nod_lan.server --port 8783
```

Open <http://127.0.0.1:8783/>. The default example is the complete mutable
`Counter` program:

1. **Compile Nod → Req** lowers source, resolves available bindings and checks
   the Req graph directly. It does not perform an inverse source round trip.
2. **Check Req** validates the edited/pasted graph without runtime effects.
3. **Run Req** takes only the Req text. The Nod editor is not consulted.
4. **Compare with original Nod** is an explicit, separate reference action;
   it compares output, exported variables and object/alias state.

Download/open Req to run a graph without its original source. Edits invalidate
stale results. Errors do not return partial runtime state or buffered output.
The server binds only to loopback and rejects foreign hosts/origins.

## Direct locations instead of name-use scaffolding

For:

```text
class Counter { Int value; }
constructor func Counter(Int value) Counter { this.value=value; }
```

the constructor's body is:

```text
body[
    _g2{
        Req_Assign(global.program.Counter.value,
                   global.program._g1.parameters.value);
    }
]
```

There are no `target`/`value` temporary nodes, `Req_NameReference`,
`Req_SetTarget` or `Req_SetValue` in that assignment. The paths name actual
field/parameter descriptors:

- `Counter.value` is a field **on the current receiver**. It is not shared
  singleton storage on the class.
- `_g1.parameters.value` is an argument **in the current invocation**. Calls
  have separate parameter bindings, including recursion.
- Two different `Counter` objects keep independent fields. Object aliases
  still share the same runtime object.
- A reference to another function's parameter or a class field without a
  matching receiver is rejected, not rebound by spelling.

The full `Counter` graph contains no `Req_NameReference` facts. Its output
remains `5`, `5`, `true`.

For object projections such as `counter.value`, the graph uses
`Req_Member(receiver,result,"value")`: an ordinary runtime object binding is
not a graph context with addressable children. Projections retain the selected
receiver and do not collapse into the class-field prototype.

Resolved variables, parameters, types and callables are used directly.
Ordered argument positions use distinct refs when a binding is supplied
multiple times. A self-assignment uses a distinct RHS ref to obey the
meta-grammar's pairwise-distinct physical output slots.

External/forward/schema-dependent names that cannot safely be bound during
lowering remain explicit lexical name obligations for the shared checker.
They are validated identifiers/paths, never strings containing executable Nod.

## Execution architecture

```text
Nod input                         Handwritten/edited Req
    |                                      |
existing Nod front end                     |
    |                                      |
semantic lowering + direct bindings ------>|
                                           v
                              validated Req graph
                                           |
                              semantic kernel descriptions
                                           |
                        shared checker and managed runtime
                                           |
                           output / variables / objects
```

[kernel.py](./kernel.py) builds the kernel's description ABI directly from
Req semantics. Its internal symbol/literal leaves are not token occurrences,
and no source emitter, source tokenizer or source parser is invoked.
[World.from_programs](../../nod/runtime.py) accepts these precompiled
description units without changing the existing source API's behavior.

Full-language behavior includes ordinary records/functions, constructors,
control flow, aliases, views, dependent contracts, named/legacy families,
generated propositions, opaque evidence and formal checking. The same shared
checker enforces ownership, visibility, initialization, totality and proof
restrictions. Successful graph composition alone is not evidence.

`check` commands and **Check Req** suppress runtime effects. Pure decoration
using `<! ... <= ... !>` remains separate from execution and proof checking.

### Standard modules

The allowlisted standard modules are shipped as precompiled Req under
[lib/](./lib/). Execution consumes those graphs. It only hashes the installed
Nod source bytes to check their recorded SHA-256; it does not parse that source.
A change causes an explicit stale-library diagnostic instead of a parser
fallback.

After intentionally changing a Nod standard module, regenerate:

```sh
.venv/bin/python -m AI.nod_lan.kernel --build-stdlib
```

That is a compilation/development step, not part of Req execution.

## Graph conventions

The language follows [grammar-meta.txt](../grammar-meta.txt):

- `global{...}` is the unique outer unordered context.
- `[...]` records direct-member order; Req facts occupy no sequence positions.
- Names share one namespace per owner. Nonlocal paths begin with `global`.
- Every node/fact points only to already existing targets; Req applications
  are not addressable entities.
- Owners and argument targets must be pairwise distinct.
- Signatures have one/two node arguments and their declared required `v`
  or optional `{v}` literal. Duplicate identical facts bypass.
- Compact rule premises match local members only. Structural sequence
  patterns are subsequences, not adjacency or exact-coverage productions.

The single-class example remains:

```text
global{
    Counter{
        node value;
        Req_IsInt(value);
    }
    Req_IsClass(Counter);
}
```

Contexts needed for parameters, lexical bodies and guarded branches remain;
they express actual execution scopes, not parser wrappers. Redundant markers,
`After` chains, primitive type helpers and simple effect-wrapper contexts
are omitted. There is no token/slot representation in the user language.

See sections 15–16 of [the catalogue](./grammar-rules-nod.text) for the compact
and bound-execution profiles. Existing source-regeneration Python helpers
remain legacy compatibility utilities only; the demo and direct execution
do not depend on them, and inverse translation is no longer a design target.

## APIs

```python
from AI.nod_lan.converter import compile_req, to_req
from AI.nod_lan.kernel import execute_req

req = to_req("package main{print(1+2);}")
result = execute_req(req)  # ["3"], without original source
checked = compile_req("class Counter{Int value;}")
```

- `POST /api/compile`: `{"source":"...", "sources":{"lib.nod":"..."}}`
- `POST /api/check`: `{"req":"global{...}"}`
- `POST /api/execute`: `{"req":"global{...}"}`
- `POST /api/compare`: `{"source":"...", "sources":{}, "req":"global{...}"}`

The old `/api/from-req` endpoint is retired. Source limits apply during Nod
compilation; Req and kernel-description budgets apply during execution.
Diagnostics identify logical source units/bindings rather than preserving
original Nod byte offsets or formatting.

## Validation

```sh
.venv/bin/python -m unittest AI.nod_lan.test_execution AI.nod_lan.test_server
.venv/bin/python -m unittest AI.nod_lan.test_meta_rules AI.nod_lan.test_converter
node --check AI/nod_lan/app.js
```

Tests compare output, variable state, object identities/aliases and
initialization plans across all shipped single- and multi-file examples.
Dedicated tests cover multiple receiver objects, call-frame isolation,
shadowing, self-assignment, repeated arguments and forged foreign references.

A proof/library test disables Nod source parsers, the inverse emitter and
the old round-trip helpers during Req execution. A separate compilation test
disables inverse generation. These guard the execution boundary, not just
whether the final output happens to look correct.
