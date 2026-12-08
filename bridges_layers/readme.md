# Bridges Layers: Language X owns its semantics

## Enforced grammar/build boundary: a fixed program graph

The pipeline now finishes grammar/build **before** invoking the program's
semantic obligations:

```text
X text -> generic grammar/build -> immutable FrozenGraph
                                  |
                                  +-> semantic judgments (external state)
                                  +-> runtime values/frames/storage (external state)
```

The frozen graph contains only declared entity nodes and Req-application
nodes, plus the required foundation root. There are no added checker-operation,
evaluation-context, result or runtime-invocation nodes. Source-declared graph
contexts are ordinary addressable entities. Req statements do not return
referenceable node handles.

[frozen_graph.py](./frozen_graph.py) provides a standalone generic builder:

```python
from bridges_layers.frozen_graph import build_graph

graph = build_graph(x_text)
# graph.records, indexes, node payloads and physical links are now read-only.
```

It imports neither Nod nor the semantic/RT rule programs. A different schema
can be supplied with `build_graph(x_text, schema=other_schema)`: tests use
unrelated relation names and classifications to check that no X-specific
dispatch is hidden in the builder.

The `.lark` file is a declarative extension language, not executable Python
or semantic actions. In addition to its templates and graph constraints, it
explicitly declares how to select the entry and interpret ownership:

```text
%ownership Req_InContext 0 1
%entry Req_CheckProgram 0
%reach_skip Req_InContext
%context Req_Context
```

These are schema data interpreted by general operations. The engine does not
hardcode those particular relation names. Cardinality, tuple matching, graph
traversal and freezing are generic interpreter mechanisms; all language-specific
structural policy is in the schema. Mathematical type formation, compatibility,
name-resolution meaning, proof checking and computation are later semantics,
not part of this grammar interpreter.

The evaluator receives a separate frozen data object, not the mutable builder.
All index maps are read-only copies and index sequences are tuples; records,
nodes and the physical GraphSnapshot are immutable. Retaining a builder
dictionary cannot mutate the frozen view. A checker cannot replace its frozen
program reference, and runtime rejects a graph that has not been frozen.
These are application-level immutability guarantees, not a sandbox against
arbitrary malicious Python reflection.

`Req_StaticValue(...)`, other semantic subcalls and `Req_xxx_RT` invocations
are calls made by evaluator programs, **not new program-graph facts**. Their
arguments, computed types, memoized judgments, traces and frames are external
state. The same fixed node can be evaluated repeatedly under different
environments without graph allocation. This is the confirmed frozen-program
design, not a claim that every possible evaluator call is pre-expanded as a
program Req node.

The HTML/API report `programGraph.frozen`, entity/Req counts and a SHA-256
fingerprint of all program payloads and physical links. The fingerprint is
the same after grammar-only checking, semantic checking and execution.
Grammar failure produces no accepted frozen graph and starts no semantic or
runtime phase. A semantic rejection still has a valid frozen input graph.
Invocation logs are displayed separately and are never included in the
program's node count.

### Zoomable grammar/build result

The HTML's **Frozen graph produced by grammar/build** panel visualizes the
actual frozen snapshot, independently of semantic-checking and runtime call
traces. It is available after **Check composition only**, including for a
structurally valid graph whose later type checking fails.

- Green nodes are declared entity identities; blue nodes are Req facts;
  gray is the foundation root.
- Nested boxes show source-declared opaque contexts, including their internal
  entity nodes and Req facts. Context headers are actual selectable entity nodes.
- Arrows are physical output slots, from fact nodes to their argument
  entities and containing context, and from identity nodes to their containing
  context (or the root). Logical argument order,
  repeated argument slots, literal values and incoming uses are visible in
  the node inspector.
- Use the mouse wheel or Zoom +/- buttons, drag background to pan, and
  Fit graph to see the whole view. Keyboard: focus the SVG, +/- to zoom,
  arrow keys to pan and 0 to fit.
- Search by entity name, relation name or `n` ID, then inspect its selected
  neighborhood. Show all nodes restores the complete graph.
- Graphs above 300 nodes initially show a neighborhood for readability, with
  the reduced view explicitly labelled. All nodes are still present in the
  data; Show all does not fetch or create program nodes.
- Clicking a Req node selects its checking/runtime implementation below.
  Selection colors mark the selected node in teal, all direct output targets
  in gold and all direct incoming source nodes in purple, including their
  connecting arrows. These refer to physical graph links, not data-flow guesses.
  Graph JSON can be downloaded with the same fingerprint as the snapshot.

### Opaque lexical graph contexts

```text
node shared;
context parent {
    node local;
    context left {
        node secret;
    }
    context right {
        Req_Example(local, shared, left);
        // Req_Example(left.secret); // Rejected: no qualified member access.
        // Req_Example(secret);      // Rejected: sibling internals are private.
    }
}
```

This illustrates syntax and visibility; `Req_Example` needs a schema declaration
before it can be built. Ordinary nodes still need their schema-required facts.

A name resolves in the current context, then its parent, continuing to the
root. The nearest declaration wins. Declarations must precede use, as in flat X.
The context name is declared in its parent and is visible in its own body.
Child/sibling internals are never searched; `qt.gg` is not valid source syntax.
Separate contexts can reuse local spellings. Qualified identities may appear
in diagnostics or exported JSON to distinguish them; they are not source
access paths. Unique spellings retain their existing trace identities.

`context qt { ... }` declares one real entity and emits `Req_Context(qt)`,
selected by `%context` in the composition schema. An existing semantic entity
(package, function, block, etc.) may also be a context; it is not duplicated.
The entity/context distinction is represented directly by Layer 0's immutable
`Entity(Node)` and `Context(Entity)` classes, not inferred from JSON values.
Ordinary X identities use `create_entity`; context identities use
`create_context`; Req applications and the foundation root remain generic
nodes. Exported `layer0Kind` exposes that marker and the graph fingerprint
includes it. No incoming/member counters or new Layer 0 visibility rules
are introduced.
Each contained entity physically points to its container. Contained Req facts
carry an additional deduplicated output to their container, identified by
`contextSlot` in their payload. These are structural membership links, not
extra logical relation arguments. Both entity and fact containment are fixed
before freezing and exported as `context` IDs; entity `isContext` marks headers.

Graph containment does **not** implicitly create runtime frames, change
semantic lexical ownership, execute internal facts or distribute an external
relation over all members. `Req_InContext` remains the explicit semantic
ownership relation. The Nod translator now groups program/unit/package,
class/function/body, dependent-binder and control-flow scopes into nested
contexts, keeping every existing semantic relation and explicit ordering.
Flat handwritten X remains supported.
- Input edits mark the displayed graph as previous/not current. Build failure
  clears it; semantic failure retains the valid grammar result. No invalid
  graph is presented as an accepted frozen output.

The API exposes this detached visualization as `grammarGraph`, with exact
node IDs and ordered physical outputs. Modifying the exported JSON does not
modify the frozen graph. Plain CLI output remains program output;
`--json` omits this potentially large view while `--trace` includes it.

```sh
.venv/bin/python -m unittest bridges_layers.test_grammar_graph
```

```sh
.venv/bin/python -m unittest bridges_layers.test_frozen_graph
```

## Declarative composition and explicit assertions

[composition.lark](./composition.lark) is the source of the graph's argument
shapes, classification metadata, multiplicity flags and allowed connection
templates. The HTML page displays this exact file, provides a download, expands
the alternative groups, and shows the selected rule's composition above its
semantic implementation. It is a **Lark-style graph-schema notation**, not a
directly runnable Lark text-parser grammar. The existing tiny node/Req parser
is unchanged, and the independent checker still needs no Lark or Nod imports.

```text
%group Req_PackageItem
Req_PackageItem: Req_IsVar | Req_IsFunction | Req_IsClass | Req_Print | ...

Req_Item:
    (Req_IsPackage, integer, Req_PackageItem)
  | (Req_IsBlock, integer, Req_StatementItem)
  | (Req_IsClass, integer, Req_ClassMember)
```

The actual file contains all alternatives, not the illustrative ellipsis above.
Each tuple is a complete allowed combination. The generic matcher does not
accept arbitrary cross-products of independent argument lists.

Users may write composition assertions explicitly:

```text
node x;
Req_IsVar(x);
Req_PackageItem(x);
```

`Req_PackageItem(x)` requires an **earlier supporting fact about that same x**
matching one of its declared alternatives. An absent, later, wrong-kind, or
different-entity supporting fact gives a composition error. The assertion is
itself an internal fact node, but returns no entity handle. It is not a
second definition of x and does not replace x's required concrete classification.
Translation emits these assertions before package/block/class item placements.

For compatibility, a relation template can also recognize its named group
directly from the concrete classification (old graphs need not add redundant
assertions). But a user-written group assertion is always validated in source
order: a later classification cannot retroactively justify it.

`Req_ValueNode`, `Req_TypeNode`, `Req_ScopeNode` and `Req_NamedNode` are additional
declarative groups and may also be asserted explicitly. Accepting a
`Req_ValueNode` composition does not establish its mathematical type; `Bool`
and `Int` initializers can have the same valid structural template while only
one fits a particular declared type.

`%entity` declares a concrete definition, its internal role and argument
shape. `%relation` declares a fact with optional `repeat`; `%group` declares a
unary assertion plus named alternatives. Shape letters are `n` (node identity),
`s` (literal text), and `i` (literal nonnegative integer); `n*` is an ordered
variadic node tail. Write one space-separated marker per argument:
`%entity Req_IntegerLiteral integer n i` and
`%relation Req_Item n i n repeat`. Joined spellings such as `ni` are rejected
in the schema file. This preserves current `Req_Item(package, 0, x)` syntax.
It does **not** silently turn `0` into a `Req_Integer` node.

[composition.py](./composition.py) is generic schema parsing, named-group
expansion and tuple matching. [semantic_model.py](./semantic_model.py) obtains
its schema metadata from that file rather than maintaining a second handwritten
vocabulary. [composition_constraints.py](./composition_constraints.py)
interprets graph-wide structural directives:

```text
%owned Req_Body 0 1
%require Req_IsFunction !Req_Required : Req_Body
%oneof Req_IsFunction !Req_Contract : Req_Result | Req_NoResult
%ordered Req_Item 0 1
%owned Req_Item 0 2 placement
```

Slots are zero-based. `%owned` requires the referenced child's explicit
`Req_InContext(parent, child)`; `%ordered` checks contiguous unique positions.
`placement` edges introduce an entity exactly once. `%placed` declares the
entities requiring a placement; `%owner` constrains the owner classification.
`%ownerfact` requires a flag on the owning entity, such as an abstract owner
for a required method.
`%require`, `%oneof` and `%forbid` declare mandatory, exclusive and disallowed
facts. Selectors can depend on existing flags or `owner=` / `owner!=`.
`%children` restricts member kinds (for example abstract classes cannot store
fields). `%unique` checks repeated unit identities.

The unified phase also rejects ownership cycles, invalid placements and orphan
entities and records validated ordering indexes. These grammar checks run
**once before any semantic checking**, even if a derived semantic rule is
invoked directly through the checker. Semantic rules consume those established
facts; they do not repeat role tests, expected-parent tests, contiguous-order
checks or signature-presence checks. Early shape checks needed to safely build
the graph indexes remain input validation, not a second semantic checker.

In particular, the `Req_Body` semantic implementation no longer checks that
the body is a block, exists, or belongs to the function. Those are schema
guarantees. It still checks the body under its signature/receiver assumptions
and requires a value function to return on every path. Type compatibility,
dynamic scope-sensitive reference use, resolved-member visibility, constructor
authority, duplicate resolved names and proof safety remain semantic rules:
they are **not** implied by valid composition.

The page's **Check composition only** action (and CLI `--composition-only`)
checks only the graph grammar:

```sh
.venv/bin/python -m bridges_layers program.x --composition-only --json
```

The API accepts `{"text":"...","composition_only":true}`. A successful result
sets `compositionAccepted:true` but `staticAccepted:null` and does not run
statements. Full semantic checking includes this same phase automatically.
A malformed graph reports `stage:"composition"` and no semantic or runtime
execution follows. A well-formed graph with a wrong initializer type can pass
composition-only checking but fail semantic checking.

Checks record `Req_CompositionTemplate` and the explicit assertion's
`Req_CompositionSupport` fact link, plus generic `Req_CompositionConstraint`
and `Req_CompositionOwnership` / `Req_CompositionTopology` judgments. These are structural judgments only.
Composition assertions have no RT handler or runtime effect.

## Run Language X directly

The default package command now executes **Language X**, not the earlier
`fn`/`let` experiment. No Nod file, translator, site packages or compiler is
needed for a saved X program.

```sh
.venv/bin/python -m bridges_layers bridges_layers/direct_example.x
# 15
```

The [handwritten example](./direct_example.x) declares an integer variable,
builds `sum = x + 5` with `Req_Operation`, and prints it with `Req_Print`.
Its unit name `"main.nod"` is existing language metadata, not a loaded file.
The actual executable file is `direct_example.x`.

```sh
.venv/bin/python -m bridges_layers program.x
.venv/bin/python -m bridges_layers program.x --check-only
.venv/bin/python -m bridges_layers program.x --json
.venv/bin/python -m bridges_layers program.x --trace
cat program.x | .venv/bin/python -m bridges_layers -
```

Default stdout contains only the program's printed output. Errors go to
stderr and return a nonzero exit code. JSON is explicit; `--trace` also
includes the real checking dependency record, not an instruction debugger.
Formal `Req_Check` programs report that runtime was suppressed rather than
pretending their ordinary statements executed. No partial runtime output is
returned on execution failure.

The Python API uses the same checker/runtime:

```python
from bridges_layers.executor import execute

report = execute(x_text)
assert report["accepted"]
print(report["summary"]["output"])
```

Start [the playground](http://127.0.0.1:8772/?mode=x) with:

```sh
.venv/bin/python -m bridges_layers.server --port 8772
```

Open <http://127.0.0.1:8772/?mode=x> for the X-first editor, or choose
**Standalone X example** / **Open X file** on the normal page. This mode does
not translate the Nod editor. It accepts a local UTF-8 X file or pasted X,
then executes only that graph through the existing X endpoint.
**Show optional Nod translator** restores the separate translation view
without changing the X program.

Nod-like drafts (`package`, `class`, placeholder syntax such as `P*`) are not
silently treated as Language X. The executor rejects them and asks for a
valid separate translation. It does not repair incomplete drafts or provide
semantics that the X engine has not implemented.

```sh
.venv/bin/python -m unittest bridges_layers.test_executor
```

## Current primary playground: semantic Language X

Original Nod also accepts owned family declarations with class/instance
`[...]` sections and explicit named or inline evidence receivers; see the
[Nod family example](../nod/family_example.nod). These forms are **not yet
ported to independent Language X**. Both the primary translator and the
legacy grammar-X serializer reject them with an explicit Unsupported error;
they do not emit partial X or fall back to Nod. Existing flat/opaque-context
Language X syntax and previously supported Nod translation remain unchanged.
This boundary also covers named `class F@Type/Prop { cls: {...}, case: {...} }`
declarations, including parameterless families with no `cls` block. See
[the runnable named-case example](../nod/named_family_example.nod).

The example picker is grouped by actual independent X support:

- **Supported X examples** should check and execute (or perform a formal check).
- **Expected rejections** intentionally demonstrate a semantic error.
- **Nod-only references** contain unported named families or library semantics;
  use the separate Nod-reference action, never an implicit fallback.

Catalog entries expose `expectedStatus` and `group`, tested against every
example's actual result. Selecting a sample resets additional sources to an
empty project so files from a previous sample cannot change its meaning.
Nod's own picker separately groups current examples, installed-library APIs
and collapsed legacy syntax demonstrations.

The primary page now implements the requested pipeline:

1. **Real Nod source**, including filename-keyed additional sources.
2. **Editable semantic Language X**, containing `node x;` declarations
   and `Req_xxx(...);` statements grouped in opaque `context name { ... }`
   blocks, describing variables, values, types, functions, scopes and their
   relationships. No parser-reduction nodes are exposed.
3. **Click-to-inspect actual semantic calls**, with their nested invocations,
   argument summaries, results/errors and exact existing implementation code.

The primary checker is now **independent Language X**, as requested after
rejecting the earlier extraction shortcut. Its parser, graph, rule engine and
runtime do not import Nod, generate Nod source, construct a Nod World, or call
the previous backend. A subprocess test blocks all those imports and runs a
handwritten X program successfully.

Nod is used only by the explicit input translator and a separately invoked
reference action. Unsupported X features return `stage: "unsupported"`:
there is no semantic fallback. Full Nod equivalence is **not** claimed.

Every written X relation has an actual catalog entry, including
`Req_IsFunction`. Its implementation is in [x_rules.py](./x_rules.py), not
silently replaced by a similarly named Nod method. Shared subrules are listed
alongside the written relations, with their meanings and primitive work.

### Independent coverage

Implemented, with documented restrictions:

- Int, Bool, finite Float, String; same-type scalar operators and contextual
  numeric literals, scalar defaults and annotations.
- Lexical mutable variables, const bindings, assignment, if/else, while,
  return, print, and runtime `require`.
- Class-owned static functions, instance methods, scalar/nominal input and
  result contracts, procedures and ordinary recursion.
- Ordinary nominal records; exact user-package imports, explicit public
  declarations and transitive global-initializer dependencies.
- Transparent nondependent scalar/nominal aliases, including class-owned aliases.
- Ordered record literals, checked field defaults, alias identity, typed
  shared nil, const fields and shallow Copy.
- Named and unnamed same-layout constructors with straight-line complete
  field initialization, plus ordinary unnamed/inferred field inputs.
- Layout/type-only views with one-way erasure; nominal data match explicitly
  narrows a type-only view without bypassing visibility.
- Structural abstract method contracts and alias-preserving dynamic dispatch
  for ordinary, non-recursively-variant signatures.
- Native Int/Float numeric conversion calls.
- Nominal `Define` declarations in concrete universes, package-owned
  introduction layouts, multi-layout nominal data and exhaustive data match.
- First-class named static function values, higher-order calls, stored
  callbacks, function results and contract partial application.
- Ordinary and dependent Pi formation, universe calculation, alpha-equivalent
  binder comparison, and capture-safe type-argument substitution.
- Class-owned named complete contracts with explicit symbolic binders.
- Named formal type judgments that suppress runtime effects.
- Bounded single-return, effect-free static type computation.

Not independently ported:

- General dependent record-field projections, generated proposition schemas
  and general symbolic term-index normalization.
- General branching constructor bodies, recursive/variant structural method
  signatures and matching an open abstract contract.
- Higher-order proof-call totality, zero-input function-value types, mutable
  type-binding dependency invalidation, dependent record-schema inference,
  and installed Nat/order library authority/porting.

The original 58 relation kinds have real core implementations, and the schema
adds seven explicit composition-assertion relations and `Req_Context` for
source-declared opaque graph containers. This count is
**not a full Nod coverage claim**: supported forms are listed above and
unsupported advanced forms still reject explicitly. The `Define & data`
example implements recursive Nat-like data in X without a standard library;
this is distinct from admitting the installed `sys.numbers` library units.

A supported predicate may still reject unsupported forms: for example,
`Req_Constructor` supports complete straight-line field initialization, not
general control flow; `Req_Abstract` does not yet support recursive structural
signature variance.
The page displays these gaps prominently. Advanced Nod examples remain
available to demonstrate explicit Unsupported results and independent
comparison with the separately requested Nod reference.

```sh
.venv/bin/python -m bridges_layers.server --port 8772
```

Open <http://127.0.0.1:8772/>. The previous small layered-language demo remains
available at <http://127.0.0.1:8772/slice>.

### A real semantic graph, not filtered parser output

For `Int x = 3`, the variable-related part of the actual translation is:

```text
node x;
node Int;
node integer;
Req_IsVar(x);
Req_Name(x, "x");
Req_BuiltinType(Int, "Int");
Req_DeclaredType(x, Int);
Req_IntegerLiteral(integer, 3);
Req_Initialize(x, integer);
```

This is the variable fragment, not a complete program: package/unit ownership,
ordered placement, and a program entry request are also explicit relations.
`Req_Name` is the lexical binding name; the node identifier is an identity,
not necessarily the source spelling. An unnamed hand-written variable can
use its node label as its binding name. `Req_Anonymous` marks an inferred
parameter/field concept that currently returns Unsupported.

The translator performs real semantic lowering. Tokens, punctuation, grammar
categories, argument-list wrappers and expression-precedence reductions are
absent from X, not merely hidden by CSS or a viewer filter. A call has direct
ordered operands, for example `Req_Apply(result, target, arg1, arg2)`.
Builtin types are shared. String literals contain decoded strings, integers
contain numerical values, and Float constants use a decimal value representation.

The roles differ despite the common `Req_` spelling:

- **Classifications:** `Req_IsVar`, `Req_IsClass`, `Req_IsFunction`.
- **Contracts:** `Req_DeclaredType`, `Req_Result`, `Req_Contract`.
- **Relationships and computation:** initialization, references, calls,
  operators, fields, assignment, control flow, match cases.
- **Contextual obligations:** descriptions such as calls are checked in the
  environments established by their program, function and statement owners.
- **Program request:** performs the actual traversal over the described units.
- **Recorded invocations:** existing semantic operations such as
  `Req_Apply -> Req_Expression -> Req_TypeCompatible`, whose results are visible.

`Req_IsVar` registers a binding entity; it does not claim that its initializer
has the expected type. Parameters and stored fields use the same classification
with explicit placement and ownership. `Req_Parameter` gives function-input
order. Case binders derive their views from `Req_Case`; they do not carry a
second, potentially contradictory type annotation.

`Req_InContext` gives lexical ownership. `Req_Item` gives declaration/statement
order in packages, blocks and classes. `Req_Unit` groups package fragments
from one file; `Req_Program` groups units; exactly one `Req_CheckProgram`
selects the semantic program. A user unit named `main.nod` remains required.
`Req_Reference(value, scope, "name.or.path")` requests contextual name lookup.
Already-identified variables can also be direct expression operands, such as
`Req_Operation(sum, "+", x, x)`, within their visible lexical scope.
References may not silently move to a different scope or capture a shadowing
declaration.

### No original-source repair, compilation or fallback

The checker endpoint receives **X text only**, never Nod source or a hidden
AST from the translator.
[x_syntax.py](./x_syntax.py) parses node/context/Req syntax using the standard library.
[semantic_model.py](./semantic_model.py) builds identities, fact indexes and
an immutable Node graph. [x_engine.py](./x_engine.py) records context-sensitive
judgments, dependencies and failures. [x_rules.py](./x_rules.py) defines X's
core semantics; [x_object_rules.py](./x_object_rules.py) defines record,
construction, view, data-match and abstract-contract rules.
[x_values.py](./x_values.py) holds immutable view/access/call contracts.
[x_type_terms.py](./x_type_terms.py) holds universe, binder, Pi and type-value
terms; [x_type_rules.py](./x_type_rules.py) implements the corresponding
formation, substitution, static computation, contract and formal-check rules.
[x_runtime.py](./x_runtime.py) executes only after the static root succeeds.

No original source, cached parser tree, opaque AST blob or hidden token sidecar
is used. Raw grammar records are rejected by the semantic X checker.
Conflicting classifications, orphan entities, invalid relation roles,
placement mistakes, ownership cycles, invalid signatures and failed
compatibility obligations reject explicitly.

Imports need explicit units in X. The translator can expand installed standard
sources, but the independent checker rejects library units until their semantics
are ported. A filename or authority flag does not enable a Nod checker.

**Reference-only legacy code:** [semantic_backend.py](./semantic_backend.py)
and [nod_rules.py](./nod_rules.py) preserve the earlier extraction experiment.
They are accessible through explicit reference/debug entry points only.
They are not imported by the independent checker and cannot fill coverage gaps.

X can be downloaded, checked in another process, and edited without the Nod
source. Changing `Req_IntegerLiteral(integer, 3)` to use `4` changes execution.
Editing `Req_DeclaredType` changes the actual expected type.
Missing required relations, duplicate classifications, contradictory placement,
forged library authority, orphan nodes, and expression/ownership cycles reject.
Names, operators and scalar values are validated by X rules; relation text
is never evaluated as Python or compiled into Nod source.

## Checking and runtime programs

### Runtime programs: `Req_xxx_RT`

Runtime now uses a real separate registry of executable Req programs, not a
code viewer over the old monolithic `evaluate`/`statement` methods.
[rt_programs.py](./rt_programs.py) contains the actual `Req_Print_RT`,
`Req_Apply_RT`, `Req_Operation_RT`, `Req_Initialize_RT`, `Req_IsVar_RT`,
`Req_Item_RT`, branch/loop/match programs, constructor allocation, storage,
formatting and serialization programs. [x_runtime.py](./x_runtime.py) holds
the initial execution state and aliases that dispatch through the registry.
[rt_state.py](./rt_state.py) is only the cell/frame/instance representation;
[rt_registry.py](./rt_registry.py) owns registration, dispatch, inspection and
bounded real execution traces.

Select an X checking rule on the page. Its **runtime programs are displayed
directly underneath its checking implementation**, with exact source,
prerequisites and clickable registered subcalls. The shared runtime-program
picker exposes infrastructure too, so state access, budgets and serialization
are not hidden behind tiny handler wrappers.

Examples of actual chains:

```text
Req_IsVar_RT -> Req_Initialize_RT -> Req_Value_RT -> expression-specific RT
                                -> Req_StoreInitial_RT
Req_Print_RT -> Req_Value_RT -> Req_Operation_RT -> operand RT programs
             -> Req_Display_RT -> append output
Req_Apply_RT -> receiver/argument evaluation -> Req_Invoke_RT -> Req_Body_RT
Req_Body_RT -> Req_Item_RT -> each reached statement RT
```

These are not a run-once dependency DAG. No RT result is memoized. The same
node may execute repeatedly in a loop or in different call frames. Reading
storage never triggers reinitialization. If/while/short-circuit programs choose
which subcalls actually happen; unselected branches do not run.

Not every written relation has its own runtime action. `Req_DeclaredType`
supplies checked metadata; function declarations do not execute bodies until
`Req_Invoke_RT` is reached; `Req_Check` suppresses runtime entirely. The page
states that explicitly rather than inventing no-op RT programs.

The **Actual Req_xxx_RT execution calls** section records the genuine nested
calls, current node identity, bounded argument/result summaries and output
counts before/after each call. Function return is a `return-control` signal,
not an execution failure. Runtime failures retain their failed handler paths
while still withholding partial success-shaped program output.

`runtimeTrace` is distinct from static `events`. `--trace` includes both;
ordinary `--json` omits both large trace arrays. Trace recording stops at
5000 runtime calls, but execution continues under the existing runtime budget.
`runtimeTraceOmitted` and `runtimeTraceComplete` explicitly mark incompleteness.
Object identity numbers in trace summaries are process-local diagnostic IDs,
not serialized object IDs or stable cross-run identities.

```sh
.venv/bin/python -m unittest bridges_layers.test_rt_programs
```

### Static judgments and shared subchecks

[x_engine.py](./x_engine.py) records actual calls to the X rule registry.
For example:

```text
Req_IsFunction -> Req_InContext + Req_FunctionPath
Req_FunctionSignature -> Req_IsFunction + Req_FunctionOwner + inputs + result
Req_FunctionValid -> Req_FunctionSignature + Req_Body
Req_Apply -> Req_Callable + Req_InstantiateCall + Req_ArgumentsFit
Req_ArgumentsFit -> Req_SameArity + each Req_ArgumentFits
Req_ArgumentFits -> Req_ExpressionFits
Req_ExpressionFits -> Req_TypeOf + Req_TypeCompatible
Req_ClassValue -> Req_ConstructionAllowed + Req_InitializerField + Req_Defaultable
Req_Constructor -> Req_ConstructorTarget + Req_Assign + complete ordered initialization
Req_Member -> Req_MemberAccess -> Req_FieldInView + visibility
Req_StructuralFits -> required/actual signatures + accessible methods + type compatibility
Req_Define -> concrete universe + explicit nominal identity (no inhabitant)
Req_FunctionType -> formed domain/codomain + Req_PiLevel
Req_DependentFunctionType -> Req_BinderAssumption + codomain under that assumption
Req_Contract -> class-owned Pi alias + named input/result assumptions
Req_Check -> actual expression type + a recorded formal judgment (no runtime)
```

Function classification, callable interface validity, and implementation
validity are distinct. Calls may assume declared checked interfaces while
every function body is separately required by the program root. This permits
ordinary recursion without assuming the entire program is already valid.

The checker retains lexical context in memoization keys. Its dependency
record can share a judgment between callers, but runtime evaluations are
never memoized or skipped. The trace preserves these distinctions:

- A returned `False` may be a negative predicate used by a larger decision.
- A failed premise propagates through its actual parents.
- A returned type is the actual type result, not a fabricated `satisfied` label.
- Runtime control signals are distinguishable from static checking results.
- Summarized inputs deliberately bound large environments; source identities
  link calls back to semantic X identities. Translator provenance separately
  links X rows to Nod file/line positions.
- Semantic node identities link directly to the checking instances.
- Selecting an initialization follows its initializer; selecting a declared
  type follows its type formation; selecting a function input can follow its
  checked owning contract. This relation-specific focus is explicit.

Consequently this is an operational trace, not an independently checkable
proof certificate. It is not correct to conclude that every raised child
rejects the whole program. The top-level checking outcome remains authoritative.

Checking is bounded to 20000 distinct judgments and 140 nested obligations.
Exceeding the bound is an explicit resource error, never a successful partial
check. Clicking a semantic X row inspects the actual retained dependency
record; no Nod call or reconstruction occurs. The UI expands children lazily.
Unreached rules still show their actual definition, explicitly without a
successful-instance claim. Unsupported handlers are clearly marked.

Learning layers group graph facts, names, types, expressions, function
contracts and program obligations. Recursion follows expression structure
and explicit assumptions, not a naive numeric layer ordering. Some independent
rules remain larger than ideal and are marked honestly. Shared fact access,
contexts, scheduling and runtime code are inspectable rather than hidden.
The selected subset is compared with Nod on tested observable cases; identical
error strings, resource use or full language equivalence are not promised.
Global initialization conservatively includes referenced global bindings in
called bodies. Unknown abstract dispatch inside an initializer requires a
sequential assignment rather than guessing its dependency graph.
Runtime is bounded to 20000 visits / 64 calls, 4096-bit integers,
finite Floats and 32000-character Strings.

### Object semantics and construction boundaries

- Declarations with omitted ordinary record initializers get fresh records.
  Nominal fields default to the shared mutable typed-nil object for that class.
  Recursive defaults register the nil object before descending.
- Nil is contextual and never a universal untyped object. Its nil marker is
  retained when fields mutate, matching the reference's observable behavior.
- Ordinary assignment and parameter passing preserve object identity.
  Implicit Copy duplicates the outer record/cells but shares nested object
  values. Copying nil produces a fresh non-nil record.
- A const binding fixes the reference, not the entire reachable object graph.
  Const fields cannot be reassigned, except their one checked introduction
  inside an owning constructor.
- Declared constructors block direct field literals, defaults, nil and implicit
  Copy. Explicit Copy methods can construct through authorized constructors.
- Constructors initialize direct `this` fields once in declaration order.
  Reads of uninitialized fields and escape of partial `this` reject.
- Instance calls evaluate receivers once and retain identity. Abstract views
  dispatch through the actual object's implementation but expose only their
  checked required methods, not hidden fields.
- Erasing layout knowledge does not restore it through assignment or casting.
  Nominal data match may explicitly establish the known case layout.
- Private fields, private construction layouts and private exported signature
  dependencies are checked independently, including transparent type aliases.

Record and structural-layer reference/negative/independence tests:

```sh
.venv/bin/python -m unittest bridges_layers.test_x_objects bridges_layers.test_independent
```

### Universe, function and proof boundaries

The five formerly unimplemented relations have substantive independent
programs, not wrappers around a Nod checker:

```nod
package main {
    class Functions:Sort(2) {
        public TypeAlias Identity = ((T:Type) -> (x:T) -> T);
    }
    static func Identity Functions.id { return x; }
    print(Functions.id(Int, 3));
}
```

Its Language X contains `Req_DependentFunctionType` and `Req_Contract`.
Actuals are checked in order; an earlier type argument substitutes into later
inputs/results. Binder identities are compared modulo alpha-renaming.
Normal dependent interfaces use explicit static class-owned contracts rather
than silently turning an ordinary function signature into a dependent one.
Whole contracts require named distinct binders and cannot add a second
parameter/result list.

Universe terms are explicit: `Sort(n)` inhabits `Sort(n+1)`, and function
universes use the domain/codomain maximum except that proposition-valued Pi
types remain in `Sort(0)`. Universe compatibility is exact, with `SortU` an
explicit classifier rather than a self-typed universe. Unknown-universe
formation is not guessed. Field storage respects class universe bounds;
opaque proposition layouts may contain introduction payloads.

```nod
package main {
    Define Claim:Prop;
    class Introduction {}
    constructor func Introduction() Introduction@Claim {}
    @@Claim evidence = Introduction();
    check evidence:Claim;
    print("Not executed during formal checking.");
}
```

`Define` creates a type only. Construction requires an explicit owning-package
introduction rule; foreign layouts cannot introduce another package's type.
One layout's constructors must agree on their normalized semantic result.
Proof values do not expose fields, equality or data match, including through
refined layout views. Native Bool values are not proof evidence.

Proof-producing functions/constructors are audited independently: recursion,
loops, runtime requirements, effects and mutable global dependence reject.
The audit also follows actual data arguments and record initializers, so a
divergent data function cannot be smuggled into an evidence constructor.
Division needs a statically nonzero literal divisor; floating-point evidence
computations remain Unsupported until their totality is checked.
Unknown dynamic proof-call totality remains explicitly Unsupported.
These checks do **not** make this a Lean kernel or prove consistency:
authorized primitive introduction rules remain a trust boundary, and there
is no general inductive positivity or arbitrary termination proof checker.

Formal `Req_Check` requests establish named term/alias type judgments; they
do not assert the truth of a Boolean. A program containing formal checks is
checked without executing its ordinary statements, even when execution was
requested. Reports contain actual checked types and are separate from output.

Type formation may reduce a bounded, single-return, effect-free static type
function. It cannot read mutable storage, loop, recursively normalize itself,
or guess an unknown symbolic branch. General dependent record projections
and generated proposition layouts remain future work.

```sh
.venv/bin/python -m unittest bridges_layers.test_x_types
```

### X APIs and command line

```text
GET  /api/x/catalog    semantic vocabulary, actual semantic code, shared code, examples
POST /api/x/translate  {"source":"...","sources":{}}
POST /api/x/check      {"text":"...","check_only":true,"focus":"optionalNode"}
POST /api/reference-nod/check {"source":"...","sources":{}}  # Explicit separate oracle
```

Translation does not require the program to pass semantic checking.
HTTP `ok:true` means a report was produced; inspect `accepted` and `error`.
Unrecorded local branches and external helper functions are not represented
as invented Req calls.

```sh
.venv/bin/python -m bridges_layers.x_cli bridges_layers/example.nod --translate > /tmp/example.x
.venv/bin/python -m bridges_layers.x_cli /tmp/example.x
.venv/bin/python -m bridges_layers.x_cli /tmp/example.x --run --trace
.venv/bin/python -m unittest bridges_layers.test_independent
```

Every declared node needs exactly one semantic classification or expression
definition. Declare identities before referring to them; relation order is
otherwise independent of parser reduction order. Positions in ordered lists
must be contiguous from zero. X accepts at most 8 million characters and
200000 identities. The independent program rule accepts at most 33 user units;
library units remain Unsupported. Original Nod translation retains Nod's
per-source and 128000 aggregate character limits. The independent runtime and
checker have the explicit budgets above, not Nod instruction-count equivalence.

The original grammar-level encoding is preserved only as an explicit debug
format at `/api/grammar-x/catalog`, `/api/grammar-x/translate` and
`/api/grammar-x/check`, with `--grammar-debug` for saved debug files.
It is not the primary Language X and is not accepted by `/api/x/check`.

## Earlier small layered slice (preserved)

This is a new bounded prototype, not a rewrite or replacement of
`bridges_req` or `bridges`. It imports neither those experiments nor Nod.
It reuses the [Node foundation](../node/layer0.py) for source descriptions.

The first vertical slice is ordinary function-call checking. Rather than
independent programs that each know the whole language, higher-level
requirements compose shared lower-level judgments. The actual dependency
record explains why each instance passed, failed, or could not conclude.

## Run the playground

```sh
.venv/bin/python -m bridges_layers.server --port 8772
```

Open <http://127.0.0.1:8772/slice>. Ports 8770 and 8771 belong to earlier experiments.

- Edit a source and run, or check without invoking runtime.
- Open requirement branches one level at a time.
- Click a rule name to inspect meaning, inputs, assumptions, conclusion,
  primitive work, the particular instance, and **only that rule's code**.
- Follow shared-judgment links instead of duplicated subtrees.
- Open failure paths to find the violated primitive and its blocked parents.
- Compare a static rejection with a static pass followed by division by zero.
- Inspect shared infrastructure and runtime source separately.

The page exposes only visited premises. A failed prerequisite stops that
branch: absent descendants are **not** counted as passed. Other top-level
roots are still checked. Edits and input errors clearly mark prior results
as not current. A successfully returned report is not necessarily a
successfully checked or executed program.

## The small language

```text
let offset:Int = 10
fn addOffset(x:Int) -> Int = x + offset
fn twice(x:Int) -> Int = x + x
let result:Int = twice(addOffset(3))
print result
print twice(4)
```

Output: `26`, `8`.

Syntax is line-oriented, with optional trailing semicolons and `#` comments.
Expressions support exact integer literals, `True`/`False`, value names,
`+`, `-`, unary minus, `*`, floor division `//`, parentheses and positional
calls. Python AST is a parser only; source is never passed to `eval` or `exec`.
Bindings and function bodies can refer to earlier values and functions.
Types are nominal atoms; type declarations are collected across the source.
`Int` and `Bool` are built in. Local parameter annotations are explicit
assumptions, whereas binding annotations and function results create
obligations to check; they do not establish themselves.

```text
type Token
fn identity(x:Token) -> Token = x
```

This checks a body under a symbolic assumption without constructing a
`Token` value. Calling `identity(3)` rejects via `Int`/`Token` incompatibility.

No recursion, forward value/function references, function values, closures
over local parameters, mutation, subtyping, coercions, dependent types,
proof checking, classes or full Nod compatibility are promised.

## Actual rule composition

The rules in [rules.py](./rules.py) call `Checker.require` for their premises:

```text
Req_ValidCall(call)
  Req_Callable(target)
    Req_FunctionValid(target)
      formed parameter/result types
      Req_ExpressionFits(body, declared result)
  Req_ArgumentsFit(arguments, inputs)
    Req_SameArity(actual count, expected count)
    Req_ArgumentFits(argument, expected input) for each pair
      Req_ExpressionFits(argument, expected input)
        Req_TypeOf(argument)
        Req_TypeCompatible(actual, expected)
          Req_TypeFormed(actual)
          Req_TypeFormed(expected)
```

The call's result classification is read from the validated contract. No
function body executes during this check. Function body results, annotated
bindings, and arguments reuse the same expression-fit and compatibility rules.
Compatibility is exact nominal equality and is defined only once.

The five displayed groups are **learning layers**, not a strict numerical
dependency ordering: expression typing can ask for call validity on a nested
expression, and checking a function body synthesizes its type. In this small
nonrecursive language these traversals terminate by earlier function
dependencies and smaller expression descriptions. Resource bounds also apply.

These are operationally recorded derivations, not an independently verified
proof certificate. The primitive rules, parser/binder, and scheduler are
trusted parts of the implementation.

## Four different kinds of information

1. **Descriptions:** immutable Node expressions, signatures, source lines and
   parameter annotations. Repeated operands retain logical multiplicity while
   sharing physical links.
2. **Requirements:** requests to establish a named judgment for specific
   inputs. Construction of a request does not establish it.
3. **Judgments:** satisfied, violated, or blocked results with actual premise
   dependencies. `blocked` means a premise did not succeed; `violated` is
   the local failed check.
4. **Runtime:** separate evaluation after all static roots pass. Its events
   are not typing evidence. Runtime failure does not retroactively falsify
   a valid static type judgment.

The obligation DAG is a separate memoized record graph, not the physical
source Node graph. Both are inspectable. Identical `(rule, inputs)` checks
reuse one judgment within a run. Distinct expressions have distinct node
identities and therefore distinct expression judgments.

Common definitions and their uses are different: one `Int`-to-`Int`
compatibility judgment can have many incoming premise references. Argument
positions still appear as explicit uses; memoization does not remove list
arity checks or pretend distinct expressions are equal.

## What code remains shared?

- [model.py](./model.py): syntax, name resolution, descriptions, Node links.
- [engine.py](./engine.py): dispatch, memoization, dependency collection,
  status propagation, root scheduling, rule contracts and source catalog.
- [rules.py](./rules.py): the actual static semantics, with declared primitive
  boundaries. Literal classification and parameter assumptions are not
  hidden in the generic engine.
- [runtime.py](./runtime.py): call-by-value evaluation, fresh parameter
  frames, exact integer arithmetic, resource limits.
- [language.py](./language.py): check-then-execute orchestration and reports.
- [server.py](./server.py): bounded loopback HTTP transport and allowlisted
  source inspection.

This exposes, rather than eliminates, the cost of semantics. It is not a
universal constraint solver, consistency proof, or guarantee that arbitrary
new rules compose soundly. Layer numbers are not a complexity metric.

## API, CLI and limits

```python
from bridges_layers.language import analyze

report = analyze("fn twice(x:Int)->Int=x+x\nprint twice(3)")
assert report["accepted"]
assert report["output"] == [6]
```

```sh
.venv/bin/python -m bridges_layers.slice_cli bridges_layers/example.bridge
.venv/bin/python -m bridges_layers.slice_cli bridges_layers/example.bridge --check-only
.venv/bin/python -m unittest bridges_layers.test_layers
```

```text
GET  /api/catalog  -> rule contracts/code, shared files, examples
POST /api/analyze  <- {"source":"...","check_only":false}
```

HTTP `ok:true` means an analysis report was produced. Check `accepted`
for static validity and `execution.status` for runtime outcome.
On static rejection, runtime has zero visits. Check-only also has zero
runtime visits. Runtime failures expose their error and any partial runtime
events, but discard partial output/bindings rather than return success-shaped
values. Invalid syntax/input/resource failures return explicit errors, not
successful judgments.

Bounds: source 32000 characters; expression 250 AST nodes; source graph
6000 descriptions; checker 10000 distinct obligations / depth 160; runtime
20000 visits / depth 64; integers 4096 bits. Pure expressions may be evaluated
more than once. There is no implicit solving, mutation, or I/O inside functions.
