# Nod / semantic Req reduction lab

This replaces the token/slot prototype with **semantic lowering and structural
Nod regeneration**, plus an executable `<=` decoration engine.

## Run

From the repository root with the existing Nod dependencies:

```sh
.venv/bin/python -m AI.nod_lan.server --port 8783
```

Open <http://127.0.0.1:8783/>. The server is loopback-only, serves an explicit
asset allowlist and rejects foreign hosts/origins. Opening the HTML directly
does not start its Python backend.

The default example is:

```text
class Counter { Int value; }
```

It translates **exactly** to:

```text
global{
    Counter{
        node value;
        Req_IsInt(value);
    }
    Req_IsClass(Counter);
}
```

Paste that handwritten Req into the middle editor and press **Req → Nod**:
it regenerates the declaration inside `package main` without original source,
tokens or parser trees. Change `Req_IsInt` to `Req_IsBool` to change the field
type. The default example accepts a declaration fragment explicitly; complete
programs still use Nod package blocks.

## Demo

- **Nod → Req + round trip** reduces actual Lark productions, generates a
  semantic graph, regenerates Nod and compares normalized semantic structure.
- **Req → Nod** accepts handwritten/edited graphs and emits from their semantic
  roles. There is no token sequence to keep synchronized.
- **Run Req via Nod reference** regenerates Nod and explicitly invokes Nod's
  checker/runtime. It is not independent Req execution.
- The expandable panels show actual **Lark → semantic reductions**, applied
  **`<=` rules**, and the **decorated graph**.
- The other examples exercise constructors/mutation, named families, dependent
  contracts, formal checks and multiple source files.
- Download/open Req to move a program independently of its original editor.
  Edits invalidate stale results. Errors clear generated/derived results.
  Browser persistence is not provided.

## Implementation

- [reductions.py](./reductions.py) uses the real
  [Nod grammar](../../nod/grammar.lark), dispatches semantic construction
  actions and implements inverse source emission. It handles all current
  concrete production families and composer aliases; unknown actions fail
  explicitly. Parser wrappers, parentheses, punctuation and repetitions
  allocate no semantic entities.
- [semantic_graph.py](./semantic_graph.py) builds/parses nested u+ contexts,
  entities, refs and fixed-signature facts, and maps meaningful roles both
  ways. It loads the compact `<=` rules and the four guarded scalar-field
  patterns from [the catalogue](./grammar-rules-nod.text), validates their
  signatures and bindings, and evaluates them to a fixed point.
- [converter.py](./converter.py) orchestrates projects, validates physical
  graphs using the existing Node foundation, and checks semantic round trips.
- [server.py](./server.py), [index.html](./index.html) and [app.js](./app.js)
  provide the local demo.

The graph has classes, fields, aliases, parameter lists, bodies, dependent
binders, type/layout views, expression results, operation inputs and guarded
control flow—not `NAME`, `INTEGER`, generic child slots or `TokenSequence`.
Literal strings are decoded Unicode values. Identifier paths are lexical
name-resolution obligations, not arbitrary source payloads.

## Graph conventions

The outer context is `global`. Names are unique within each owner. Cross-scope
paths are explicit (`global.Counter.value`); outer names are not silently
searched by the u+ parser. `global`, `node` and `ref` cannot be local graph
identifiers. The encoder uses a fresh legal name and `Req_SourceName` when a
Nod name cannot be a graph name. Qualified callable selectors also retain
their source name; locally known class owners are linked with
`Req_InstanceMethod`, `Req_StaticOwner` or `Req_ConstructorClass`.

Every fact has one/two entity targets plus its declared optional literal.
Owner and targets are pairwise distinct; targets must already exist.
Req applications are never addressable. Duplicate identical facts bypass;
conflicting singleton roles/types, unknown predicates, forged checked facts,
unconnected entities, invalid modifiers and cyclic expressions fail explicitly.

Primitive fields are direct class members, as in the minimal example. Extra
field classifications are inferred rather than required. Nonprimitive types
have semantic type/name/view descriptions connected by `Req_HasType`.
Flags qualify the same entity instead of adding wrapper declarations.

`Req_After(later,earlier)` records actual list order. Explicit contradictory
or ambiguous ordering fails. Handwritten declaration lists with no ordering
facts use their declaration order. The encoder emits the explicit ordering
needed for full programs. Operand contexts hold ordered expressions/ref
positions; an operation such as `Req_Add(inputs,result)` connects them to a
separate result entity. Its arithmetic is not performed by decoration.

One main package can live directly in `global`. For multiple packages/files,
source-unit provenance and package contexts preserve filenames, package-block
boundaries, entry ownership and initializer tie-breaking. Additional filenames
are virtual relative paths, never filesystem import requests.

The executable details and additional role signatures are in section 14 of
[the rule catalogue](./grammar-rules-nod.text). Catalogue predicates not used
by the executable emission profile are not silently accepted as successful
programs: unsupported/unjustified extra facts fail regeneration.

## Scope and trust boundary

This is a full-grammar **program-description converter**, not a new independent
Nod type checker or runtime. In particular:

- Name/import visibility, transparent type normalization, constructor
  completeness/authority, dependent contracts and proof totality/opacity are
  checked by the explicitly invoked **Nod reference**.
- `Req_NameReference` carries a validated identifier/path that must resolve in
  its lexical context. It is not a claim that the name is already bound or
  type-checked. Selected family metadata has a separate reference role.
- A `<=` conclusion is an abstraction/classification of existing constraints,
  not successful evaluation, a registered builder or evidence.
- The inverse preserves named/legacy families separately instead of exporting
  private `__family` compiler expansions.
- Some syntactically valid but semantically contradictory Nod inputs can be
  rejected during graph validation; successful conversion alone does not
  establish semantic validity.
- Formatting, comments and original source locations are not preserved.
  Regenerated diagnostics use regenerated positions. Whitespace/parentheses
  and colon/type-first binding spellings may be canonicalized.

Nod's existing source/token/depth budgets remain in force. Req input is
limited to 12 million characters, 150,000 entities and one million facts.
HTTP request bodies are limited to 24 MB. Req contexts have a depth limit of
80 and inverse semantic expressions a depth limit of 200. Regenerated files
must fit the same per-file and aggregate source limits.

## APIs

```python
from AI.nod_lan.converter import to_req, from_req, round_trip, analyze_req

req = to_req("class Counter { Int value; }")
files = from_req(req)  # {"main.nod": regenerated_source, ...}
report = analyze_req(req)  # includes actual derived facts and decorated text
result = round_trip("package main {print(1+2);}")
```

- `POST /api/to-req`: `{"source":"...", "sources":{"lib.nod":"..."}}`
- `POST /api/from-req`: `{"req":"global{...}"}`
- `POST /api/reference`: `{"req":"global{...}"}`

## Validation

```sh
.venv/bin/python -m unittest AI.nod_lan.test_converter AI.nod_lan.test_server
node --check AI/nod_lan/app.js
```

Tests cover the exact Counter shape, handwritten/edited Req, real decoration,
negative guards, decoded strings, binding equivalences, recursive records,
operators/control flow, modifiers, refs, malformed graphs, physical graph
constraints, grammar dispatch inventory, all shipped single-file examples and
the shipped multi-file projects. Reference comparisons check output, exported
variables and object/alias state; multi-file tests also compare initialization
order. These are regression checks, not a proof of all-program equivalence.
