# Nod → readable annotated u+ → execution

This is a replacement of the old Req representation, not a renaming shim.
It implements the current [meta-grammar](../grammar-meta.txt) and
[computation rules](../grammar-computation.txt) for the Nod domain:

- `import Core;` selects the [Core world](../Rel/Core/).
- `@Core_Class`, `@Core_Call.callee` and `@Core_Integer("7")` annotate entities.
- Signatures have any positive fixed arity and meaningful role names.
- Multi-argument relations group their direct participants in the first
  argument's context.
- Repeated annotations share entities while keeping independent relation
  bindings.
- Local refs preserve identity, receiver-relative fields and invocation-local
  parameters.
- `[...]` preserves statement, parameter and argument order.

The target remains execution, **not translation back to Nod**. The executor
feeds semantic descriptions directly to the shared Nod checker/runtime.
No Nod source is generated or parsed in the execution path. It is not an
independently reimplemented type system.

## Run the demo

From the repository root with the existing Nod dependencies:

```sh
.venv/bin/python -m AI.nod_lan.server --port 8783
```

Open <http://127.0.0.1:8783/>. The default is the full Counter example.

1. **Compile to u+** shows the readable annotated program.
2. **Check u+** validates the edited/pasted graph without runtime effects.
3. **Run u+** takes only the graph; the Nod editor is not consulted.
4. **Compare with original Nod** explicitly runs the separate source reference
   and compares output, exported variables and object/alias state.

### Node diagram

Select **Node diagram** in the **Annotated u+ program** panel. Compile/check/run
loads the current source diagram automatically. **Draw current u+** also works
on handwritten input and performs graph composition only; it does not claim
that a structurally valid graph has passed semantic/type/proof checking.

The diagram expands annotations into actual relation-application nodes.
Nested boxes show contexts; sequence membership indices, reference targets,
literal payloads, argument roles and physical output slots are inspectable.
Arrows are member-to-owner, ref-to-target and relation-to-argument links—not
runtime calls. Only the base source graph is shown, without kernel descriptions,
runtime objects or compiler-derived decorations.

Scroll or use **Zoom +/-**, drag the background to pan, and use **Fit**,
**Neighborhood**, **Show all** and name/path/node-ID search. Click a node to
inspect its record; direct outgoing targets are gold and incoming sources
purple. Keyboard controls and code/diagram tabs are accessible without a mouse.
Edits or failed requests clear the old diagram rather than displaying stale
data as current.

Graphs above 60 nodes initially show a labeled neighborhood. **Show all** is
limited to 2,000 nodes, and SVG rendering to 10,000 nodes, with explicit notices;
these are display limits, not changes to graph semantics or execution budgets.
The viewer reuses [the existing Bridges viewer](../../bridges_layers/grammar_graph.js)
with Rel-specific labels; its original defaults are retained.

The collapsible panels show the exact expanded u+ and explicit u equivalents,
semantic reductions, and actual derived relations. Annotations are real
graph-construction syntax, not a cosmetic view over a hidden old Req program.

Download/open `.rel` to use a graph without its source. Edits invalidate stale
results. Errors publish no partial accepted runtime state or buffered output.
The server is loopback-only, uses an asset allowlist and rejects foreign
hosts/origins. Opening the HTML directly does not start the Python backend.

## What the redesign looks like

This Nod fragment:

```text
class Counter { Int value; }
```

now becomes:

```text
import Core;
global {
    Counter @Core_Class {
        node value @Core_Int;
    }
}
```

An assignment with addition is one operation containing its named operands:

```text
set_value @Core_Assign {
    ref(global.program.Counter.value) target @Core_Assign.target;
    value @Core_Assign.value @Core_Add {
        ref(global.program.Counter.value) left @Core_Add.left;
        ref(global.program.add.params.amount) right @Core_Add.right;
    }
}
```

This excerpt lives in the method's ordered body. The nested addition IS the
assignment's value: no detached result node or operand-list wrapper is needed.
The local refs satisfy the new context-first grouping rule. A class-field
target selects the current receiver, not shared class storage.

Callable annotations combine meaningful constraints:

```text
add @Core_Method @Core_ReturnType("Int") {
    // owner, ordered params and ordered body fill Core_Method's roles
}
```

This is schematic: all registered roles must be supplied in actual input.
Primitive results use `Core_ReturnType(val|callable)` directly on the
callable. Its required payload is one of `Int`, `Bool`, `Float`, `String`,
`Type`, or `Prop`, not arbitrary type source text. There is no separate node
whose only purpose is to carry that primitive result type.

Named and compound result views use `Core_Returns(callable,type)` with a
local ref or explicit type structure. A callable must not use both return
descriptions. Procedures have neither and use `@Core_Procedure`.

An ordinary constructor whose result is its owner's exact record view can
share one local ref between `Core_Constructor.owner` and `Core_Returns.type`.
The compiler checks that they resolve to the same class before sharing.
Repeated runtime arguments/evaluations are never merged this way.

For example, the method declaration `func A.f() Int {return this.x;}` now
has this shape (inside the program containing class `A`):

```text
f @Core_Method @Core_ReturnType("Int") {
    ref(global.program.A) owner @Core_Method.owner;
    params @Core_Method.params []
    body @Core_Method.body [
        ref(global.program.A.x) return_x @Core_Return;
    ]
}
```

The class-owner and field refs remain explicit. Parameter and body sequences
also remain: they carry callable structure and execution order, even when
the parameter list is empty. The simplification removes only the primitive
type carrier and its extra relation, not semantic scope or identity.

Generated names are source names or semantic descriptions such as
`create_Counter`, `set_value`, `sum`, `left`, `right`, `params`, and `body`.
They are not opaque `_g123` identities. Name collisions receive deterministic
suffixes; `Core_Label` preserves a source identifier when necessary. Renaming
an operation does not change its semantics.

## One graph, three equivalent spellings

Annotated u+:

```text
import Core;
global {
    sum @Core_Add @Core_Print {
        node left @Core_Add.left; Core_Integer("1"|left);
        node right @Core_Add.right; Core_Integer("2"|right);
    }
}
```

Expanded u+:

```text
import Core;
global {
    sum {
        node left; Core_Integer("1"|left);
        node right; Core_Integer("2"|right);
    }
    Core_Add(sum,global.sum.left,global.sum.right);
    Core_Print(sum);
}
```

Both print `3`. `graph.explicit_u()` additionally writes owners before `|`.
The parser can read either notation when selected explicitly; it never
guesses notation per application.

Annotated payloads use `@Core_Integer("3")`. Explicit applications use prefix syntax: `Core_Integer("3"|value)`, not the old
trailing-literal form. `val|` in a signature permits absence at the graph
layer, but Nod's literal/name/file validators require their payload and reject
absence explicitly. An absent payload is not an empty string.

## Architecture

- [reductions.py](./reductions.py) uses the existing Nod frontend and erases
  punctuation, grammar wrappers and source spelling differences into semantic
  forms. There is no inverse source emitter.
- [semantic_graph.py](./semantic_graph.py) implements the graph core, fixed
  signatures, u/u+ readers, multi-role annotations, equivalent expansion and
  physical Node snapshots.
- [codec.py](./codec.py) maps semantic forms to named Rel roles and validates
  those roles back into the shared kernel's input. This is not source recovery.
- [meta_rules.py](./meta_rules.py) implements local positive decoration,
  conjunctions, kind-specific structural patterns, ordered subsequences,
  context/ref checks and atomic failure. It reads actual rules from
  [the Core world](../Rel/Core/decoration.rel).
- [kernel.py](./kernel.py) builds semantic kernel descriptions directly.
  [World.from_programs](../../nod/runtime.py) accepts those compiled units
  without invoking Nod's source parser.

The kernel retains the existing constructor, view, alias, universe, abstract
method, named/legacy family, dependent-contract and opaque-proof behavior.
Decoration adds only safe classifications; it cannot establish a proof,
authorize an introduction, execute arithmetic or bypass the shared checker.

### Names, scopes and ordering

Graph names resolve locally; nonlocal paths start with `global`. Refs point
to existing ordinary entities, contexts or other refs, never relation facts.
Every application's owner and argument targets are pairwise distinct.
For arity > 1, all arguments after the first must be that context's direct
members. Ref targets do not become members.

Nod identifiers that can be bound safely lower to local refs. Imported,
forward or schema-dependent names may remain validated `Core_Name` obligations;
they contain identifier paths, never executable code strings.

The source-language receiver and call frame are retained when a ref reads a
field or parameter. Foreign parameters, mismatched receiver fields and
accidental shadow rebinding are rejected.

Actual list roles (`params`, `args`, bodies, record fields and match cases)
use sequences. All executable main items live in `program @Core_Main[...]`.
Several ordered fields can likewise use an ordered class context. Pure
type/callable root sets do not imply execution order. Multiple files retain
source-unit/package boundaries and deterministic initialization tie-breaking.

### Trusted standard modules

The allowlisted modules are shipped as annotated `.rel` programs under
[lib/](./lib/). Execution consumes those graphs. It only hashes the installed
Nod source bytes to validate their recorded source and signature hashes;
it does not parse that source.

After intentionally changing the standard source or profile signatures:

```sh
.venv/bin/python -m AI.nod_lan.kernel --build-stdlib
```

Missing/stale modules fail explicitly, without a parser fallback.

## API and migration

```python
from AI.nod_lan.converter import compile_rel, inspect_rel, to_rel
from AI.nod_lan.kernel import execute_rel
from AI.nod_lan.semantic_graph import parse_rel

text = to_rel("package main{print(1+2);}")
result = execute_rel(text)
report = inspect_rel(text)
graph = parse_rel(text)
same_graph = parse_rel(graph.explicit_u(), notation="u")
```

- `POST /api/compile`: `{"source":"...", "sources":{"part.nod":"..."}}`
- `POST /api/check`: `{"rel":"global{...}"}`
- `POST /api/graph`: `{"rel":"global{...}"}` — composition-only source diagram
- `POST /api/execute`: `{"rel":"global{...}"}`
- `POST /api/compare`: `{"source":"...", "sources":{}, "rel":"global{...}"}`

This is an intentional format/API break. `Req_`, old `.req` modules, old
`req` JSON fields, binary cross-context role links and reverse-Nod helpers
are removed. Recompile existing Nod source rather than mechanically renaming
the prefix; that would not enforce the new ownership/role rules.

Source and runtime budgets remain explicit. Rel input is limited to 12 million
characters, 150,000 entities, one million relations and 80 context levels.
Semantic expressions have a 200-level limit; decoration has a bounded matching
budget. Profile roles/names/literals and unconsumed graph members are validated.

## Validation

```sh
.venv/bin/python -m unittest AI.nod_lan.test_meta_rules AI.nod_lan.test_converter AI.nod_lan.test_execution AI.nod_lan.test_server
.venv/bin/python -m unittest AI.nod_lan.test_diagram
node --test AI/nod_lan/test_graph_viewer.cjs bridges_layers/test_grammar_graph.cjs
node --check AI/nod_lan/app.js
```

Tests cover exact annotated output, the actual meta-grammar's shared-relation
example, annotation/expanded-u+/u equivalence, arbitrary high arity, missing/
duplicate/nested roles, local refs, sequence matching and failed-check rollback.
Execution tests compare all shipped single- and multi-file examples, receiver
and frame isolation, shadowing, repeated effects and proof checks. A proof/
library test disables all Nod source frontend functions during Rel execution.
These are regression checks, not a mathematical proof of all-program equivalence.
