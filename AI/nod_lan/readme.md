# Nod → named-view u+ → execution

The Nod profile implements the [named relationship view meta-grammar](../grammar-meta.txt)
and [computation rules](../grammar-computation.txt):

- `import Core;` selects the authoritative [Core world](../Rel/Core/).
- Declarations create identities and containment; `<group @Core_R>` views
  describe relationships among existing identities.
- Every standalone view binds each supplied role explicitly, including the first.
  Participants need not be direct children of an operation or view owner.
- Context/node attachments expand into ordinary views in the declaration's parent.
- Graph role maps may be partial; **Nod requires complete maps for semantic
  checking and execution**.
- `Core_Reference(expression,declaration)` connects an ordinary read/access
  occurrence to a shared declaration. There are **no physical reference nodes**.
- `[...]` preserves statement, parameter and argument order.

The target is execution, **not translation back to Nod**. The executor feeds
semantic descriptions directly to the shared Nod checker/runtime. It neither
generates nor parses Nod source and is not an independent type system.

## Run the demo

From the repository root with the existing Nod dependencies:

```sh
.venv/bin/python -m AI.nod_lan.server --port 8783
```

Open <http://127.0.0.1:8783/>. The default is the full Counter example.

1. **Compile to u+** shows the readable named-view program.
2. **Check u+** validates the edited/pasted graph without runtime effects.
3. **Run u+** takes only the graph; the Nod editor is not consulted.
4. **Compare with original Nod** explicitly runs the separate source reference
   and compares output, exported variables and object/alias state.

Download/open `.rel` to use a graph without its source. Edits invalidate stale
results. Errors publish no partial accepted runtime state or buffered output.
The server is loopback-only, uses an asset allowlist and rejects foreign
hosts/origins. Opening the HTML directly does not start the Python backend.

### Node diagram

Select **Node diagram** in the **Named-view u+ program** panel. Compile/check/run
loads the current source diagram automatically. **Draw current u+** composes
handwritten graphs without invoking semantic/type/proof checks or execution.
A partial view can therefore be drawn even when Nod cannot execute it.

The diagram exports every ordinary entity, context and relation application,
including entities not selected by any view. Nested boxes show contexts;
ordered membership indices, literal payloads, group identity, declared roles,
bound roles and missing roles are inspectable. A group name is metadata, not
an entity or physical view node.

An entity/context's slot 0 is its owner (`global` has no outputs). A relation's
slot 0 is its view owner; later slots contain **only bound roles in signature
order**, labeled with the exact declared role name. Omitting an earlier role
does not relabel a later slot and creates no placeholder. Arrows are ownership
and relation-to-argument links, **not runtime calls**. `Core_Reference` is drawn
as an ordinary relation, never as a reference-kind node or `referenceTarget`
edge. Only the base source graph is shown, without kernel descriptions,
runtime objects or compiler-derived decorations.

Scroll or use **Zoom +/-**, drag the background to pan, and use **Fit**,
**Neighborhood**, **Show all** and name/path/node-ID search. Click a node to
inspect its record; direct outgoing targets are gold and incoming sources
purple. Keyboard controls and code/diagram tabs are accessible without a mouse.
Edits or failed requests clear the old diagram rather than displaying stale
data as current.

Graphs above 60 nodes initially show a labeled neighborhood. **Show all** is
limited to 2,000 nodes, and SVG rendering to 10,000 nodes, with explicit notices;
these are display limits, not graph semantics or execution budgets.
The viewer reuses [the existing Bridges viewer](../../bridges_layers/grammar_graph.js)
with Rel-specific labels; its defaults remain unchanged for other consumers.

Collapsible panels show expanded u+, explicit u with owners/groups/named roles,
semantic reductions and actual derived relations. Named views are real graph
construction syntax, not a cosmetic display of a hidden old representation.

## Named views and declaration attachments

This Nod fragment:

```text
class Counter { Int value; }
```

has this graph shape:

```text
import Core;
global {
    Counter <class_view @Core_Class> {
        node value <value_type @Core_Int>;
    }
}
```

The node attachment is unary-only. A context attachment supplies its new
context as each header's first role; direct child declarations may supply
later roles. It expands into declarations followed by a standalone named view
in the new context's **parent**, not inside that context.

Standalone views use absolute existing paths beginning `global`. They bind
the first role just like any other role. They may select nodes in siblings,
ancestors, descendants or another branch without moving or copying them.
There is no first-context anchor, direct-child participant restriction or
lowest-common-ancestor ownership rule for ordinary views.

Names of nodes, contexts and views share one local namespace. A view name is
declared once and cannot be selected or traversed as a path. Targets must
already exist. The view owner and all bound role targets must be pairwise
distinct. A role suffix on a direct child in an attachment belongs only to
that immediately owning attachment; grandchildren cannot fill an outer role.

Within one group, each qualified relation has its own role map. Compatible
rows merge by union; repeating an identical binding is idempotent, while
conflicting targets for one role are errors. Application identity is
`(owner, group name, qualified relation)`. Distinct groups remain distinct
even when their role maps are equal.

### One graph, three equivalent spellings

Attached u+:

```text
import Core;
global {
    sum <calculation @Core_Add @Core_Print> {
        node left @Core_Add.left <left_literal @Core_Integer("1")>;
        node right @Core_Add.right <right_literal @Core_Integer("2")>;
    }
}
```

Expanded u+:

```text
import Core;
global {
    sum {
        node left;
        <left_literal @Core_Integer("1")> {
            global.sum.left @Core_Integer.expression;
        }
        node right;
        <right_literal @Core_Integer("2")> {
            global.sum.right @Core_Integer.expression;
        }
    }
    <calculation @Core_Add @Core_Print> {
        global.sum @Core_Add.expression @Core_Print.expression;
        global.sum.left @Core_Add.left;
        global.sum.right @Core_Add.right;
    }
}
```

Explicit u:

```text
import Core;
global {
    ctx(global,sum);
    node(global.sum,left);
    view(global.sum,left_literal);
    Core_Integer(global.sum,left_literal,"1"|expression=global.sum.left);
    node(global.sum,right);
    view(global.sum,right_literal);
    Core_Integer(global.sum,right_literal,"2"|expression=global.sum.right);
    view(global,calculation);
    Core_Add(global,calculation|expression=global.sum,left=global.sum.left,right=global.sum.right);
    Core_Print(global,calculation|expression=global.sum);
}
```

These spell the same graph. The expression is the sum itself, not a detached
result. To execute it as a package, place its statement occurrence in a main
program's ordered context. Select explicit u with `notation="u"`; the parser
does not guess notation per application. Its contributions use named roles,
not positional argument tuples.

Payloads use JSON-escaped strings in headers, for example
`node value <literal @Core_Integer("7")>;`. `val|` permits absence at the
graph layer, but Nod's literal/name/file validators require their payload.
Absence is not an empty string. Payloads are not roles or physical output slots.

### Partial views versus complete programs

```text
import Core;
global {
    node left <literal @Core_Integer("1")>;
    <partial @Core_Add> {
        global.left @Core_Add.left;
    }
}
```

This is a valid, nonempty partial graph map; `expression` and `right` remain
unspecified. Drawing it does not allocate those missing targets or establish
a semantic judgment. Nod checking/execution rejects incomplete applications
before decoding them. A context attachment can likewise omit later roles
at the graph layer, but not in an executable Nod application.

## Occurrences, declarations and runtime identity

Operation roles select known lexical declarations **directly** when a
separate occurrence is unnecessary. For example, a constructor assignment
uses the existing field and parameter:

```text
body [
    node set_value;
    <assignment @Core_Assign> {
        global.program.create_Counter.body.set_value @Core_Assign.statement;
        global.program.Counter.value @Core_Assign.target;
        global.program.create_Counter.params.value @Core_Assign.value;
    }
]
```

Only the statement identity is needed for sequence order; no local target
or value proxies are allocated. The shared kernel still reads the parameter
from the current invocation and writes the current receiver's field.

`Core_Reference(expression,declaration)` remains for actual expression
occurrences that must be represented separately: ordered argument/statement
members, effect-bearing reads, projections, and repeated use of one
declaration in roles requiring distinct physical targets. This schematic
graph describes two separate reads of the same field:

```text
import Core;
global {
    A <class_view @Core_Class> {
        node x <field_type @Core_Int>;
    }
    reads [
        node first;
        node second;
    ]
    <first_read @Core_Reference> {
        global.reads.first @Core_Reference.expression;
        global.A.x @Core_Reference.declaration;
    }
    <second_read @Core_Reference> {
        global.reads.second @Core_Reference.expression;
        global.A.x @Core_Reference.declaration;
    }
}
```

This is an occurrence/identity illustration, not a complete callable/program.
There are no physical reference nodes, aliases, proxy copies or graph-level
dereferencing. Selecting a declaration directly for a structural role shares
that identity; the operation's role supplies the evaluation position.
Separate occurrences are created only where their identity or sequence
position is needed. In a callable,
field reads/writes select the **current receiver** and parameter uses select
the **current invocation**. Foreign parameters, mismatched receiver fields
and accidental shadow rebinding are rejected. Declaration identity is neither
runtime value equality nor runtime object aliasing.

`Core_Print`, `Core_Return`, `Core_Require`, `Core_Eval` and `Core_Check`
classify the same expression occurrence that they consume. Known lexical
bindings select declarations directly where possible; unresolved imported, forward or schema-dependent
names may remain validated `Core_Name` obligations. Those contain identifier
paths, never executable code strings. `Core_Select` projects a field path
from a value; `Core_Project` plus `Core_Label` handles computed receivers.

### Callable and ordering contracts

`Core_Method`/`Core_Constructor` bind the callable, owner class, ordered params
and ordered body. Primitive results use `@Core_ReturnType("Int")` inside a
named group header, with payload `Int`, `Bool`, `Float`, `String`, `Type` or
`Prop`; no primitive result carrier is needed. Named/compound results instead
use `Core_Returns(callable,type)` with explicit role bindings. These result
descriptions are exclusive. Procedures use `Core_Procedure`.

Actual list roles (params, args, bodies, record fields and match cases) are
sequences. View applications create no hidden sequence positions. A main
program may use `program <main_view @Core_Main> [...]`. Source-unit/package
boundaries retain multi-file entry ownership and initializer tie-breaking.
Generated semantic names remain readable and collision-safe; `Core_Label`
preserves source names where needed. Names do not determine operation behavior.

## Architecture and trusted modules

- [reductions.py](./reductions.py) uses the existing Nod frontend and erases
  punctuation/grammar wrappers into semantic forms; there is no inverse emitter.
- [semantic_graph.py](./semantic_graph.py) implements declarations, named views,
  partial role maps, equivalent u/u+ expansion and physical Node snapshots.
- [codec.py](./codec.py) validates complete Nod roles and maps them directly
  into the shared kernel's input, without source recovery.
- [meta_rules.py](./meta_rules.py) matches the real rules in
  [Core/decoration.rel](../Rel/Core/decoration.rel), including conjunctions,
  structural/context patterns, ordered subsequences and atomic failure.
- [kernel.py](./kernel.py) builds semantic kernel descriptions directly;
  [World.from_programs](../../nod/runtime.py) consumes compiled units without
  invoking Nod's source parser.

The kernel retains constructor authority/completeness, view, alias, universe,
abstract method, named/legacy family, dependent-contract and opaque-proof
behavior. Decoration adds only safe classifications; it cannot establish a
proof, authorize an introduction, execute arithmetic or bypass the checker.

Allowlisted standard modules are shipped as named-view `.rel` programs under
[lib/](./lib/). Execution consumes those graphs and only hashes installed Nod
source bytes to validate source/signature hashes; it does not parse that source.
After intentionally changing standard source or profile signatures:

```sh
.venv/bin/python -m AI.nod_lan.kernel --build-stdlib
```

Missing/stale modules fail explicitly, without a parser fallback.

## API, migration and limits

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
- `POST /api/check`: `{"rel":"import Core; global{...}"}`
- `POST /api/graph`: `{"rel":"import Core; global{...}"}` — composition only
- `POST /api/execute`: `{"rel":"import Core; global{...}"}`
- `POST /api/compare`: `{"source":"...", "sources":{}, "rel":"import Core; global{...}"}`

This is an intentional format break. Bare `ctx @Core_R {}`, bare
`node x @Core_Int;`, physical `ref(...)` declarations, ungrouped applications
and positional explicit-u tuples are not accepted. The only declaration role
suffixes are direct-child bindings in an immediately owning context attachment.
Legacy `Req_`, `.req`, `req` JSON fields, binary cross-context role links and
reverse-Nod helpers are also removed. Recompile existing Nod source rather
than mechanically renaming prefixes or replacing references with copies.

Rel input is limited to 12 million characters, 150,000 entities, one million
relations and 80 context levels. Semantic expressions have a 200-level limit;
decoration has a bounded matching budget. Profile roles/names/literals,
semantic ownership and unconsumed graph members remain validated.

## Validation

```sh
.venv/bin/python -m unittest AI.nod_lan.test_meta_rules AI.nod_lan.test_converter AI.nod_lan.test_execution AI.nod_lan.test_server
.venv/bin/python -m unittest AI.nod_lan.test_diagram
node --test AI/nod_lan/test_graph_viewer.cjs bridges_layers/test_grammar_graph.cjs
node --check AI/nod_lan/app.js
```

Regression checks cover named-view expansion, u/u+ equivalence, partial maps
versus Nod completeness, explicit role slots, shared declarations and distinct
occurrences, ordering, failed-check rollback and endpoint safety. Execution
tests compare single-/multi-file examples, receiver/frame isolation, shadowing,
repeated effects and proof checks. A library test disables Nod source frontend
functions during Rel execution. These are regression tests, not a mathematical
proof of all-program equivalence.
