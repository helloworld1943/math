# Bridges: small systems and explicit interpretations

## Status and scope

This folder starts a new design experiment. It is independent of
[Nod](../nod/): it does not change Nod's language, checker, runtime, or
playground.

We reuse the existing [Node foundation](../node/readme.md) and
[implementation](../node/layer0.py).
The first runnable prototype now implements integer expression graphs,
`Req_` requirements, fixed per-evaluation input bindings, and lexical contexts.
It uses Python's standard library and the existing Node implementation; it
does not import Nod or need its parser dependencies. A separate external
[Nod adapter](./nod_adapter.py) now uses Nod's parser and optional checker to
translate source into explicit relation descriptions. It does not change
Nod or introduce a dependency from the integer subsystem to Nod.

An independent requirement checker/interpreter now executes a deliberately
bounded ordinary-program subset. It does not import Nod on its execution
path. It is not a full Nod implementation: dependent contracts, propositions
and proof rules, abstract dispatch, semantic families, and Nat/match remain
unsupported by that independent engine and are rejected explicitly.
The original integer experiment, translator, and executable relation engine
are separate entry points; the integer evaluator does not interpret class
relationships. Broader proof contexts and automatic constraint solving remain
design ideas, not implemented services.

## Executable Req programs: inspection milestone

The current milestone is **a runnable, inspectable foundation, not complete
Nod equivalence**. It lets us measure where rule independence works and
where shared semantic machinery is unavoidable before porting the remaining
language.

On the [HTML page](http://127.0.0.1:8770/):

1. Load **Run a program**, or enter a supported ordinary Nod program.
2. Translate it to node/Req descriptions.
3. Use **Run Req programs** to check and execute that description alone.
4. Use **Compare with Nod** to run the original separately as an explicit
   reference.
5. Select a Req line or catalog entry to inspect implementation source,
   concepts, rule dependencies, shared services, and tracked import-closure
   code size.

The [execution example](./execution_example.nod) exercises a global input,
function application, object construction, instance-method mutation, alias
identity, and String output. Both paths produce:

```text
15
true
Req programs execute this graph.
```

### Execution boundary

```text
Nod text + explicitly supplied/standard files
    -> parser adapter
    -> serialized node/Req text
    -> independent Req checker/interpreter
    -> values, object state, output, rule trace
```

Running the right side does not receive Nod text or source graph metadata.
It does not recreate Nod source/grammar nodes or call Nod's checker/runtime.
A subprocess test blocks every `nod`/`nod.*` import and executes the serialized
description successfully. Source provenance can explain an error, but cannot
grant execution authority or fill in missing semantic facts.

The translation's **Check Nod specifications first** option is an explicitly
labelled oracle check, not independent checking. Turn it off to test whether
the Req programs themselves reject an invalid program.

The relation format now includes explicit facts for lexical contexts, binding
names, package fragments/entry, declaration ordering, and function selectors.
These are not derived from source spelling or line numbers at execution time.
Imports are resolved against described package declarations. Standard library
sources are expanded by the adapter, although their advanced Req rules are
not yet executable by the independent subset.

### What currently runs?

Implemented and differentially tested:

- Int, Bool, Float, String; same-type operators and contextual integer literals.
- Ordinary class-owned functions/methods, procedures, recursion, and explicit
  ordinary constructors with typed parameters.
- Lexical locals, ordered statements, if/while, return, print, and require.
- Package imports, public/private/ancestor visibility, multiple files, and
  dependency-based global initialization.
- Nondependent transparent aliases and native type-only views.
- Ordinary records, field defaults, mutable aliases, const bindings/fields,
  shared typed nil, and shallow Copy.

Some supported predicates still have restricted argument forms. Registering
a predicate is not a promise that every Nod construct using it is supported.
For example, higher universes, dependent types, and nontrivial layout
refinements may be rejected explicitly.

Not implemented by the independent runner:

- Semantic `Define` families and general type/layout refinements.
- Dependent arrows/contracts, schema-inferred constructor parameters,
  static beta/delta conversion, or higher-universe storage.
- Prop generation/evidence checking and its ownership, opacity, and totality.
- Structural abstract dispatch and exhaustive match narrowing.
- Formal check statements and the advanced standard Nat/order programs.
- General branching constructor bodies.

The original Nod still supports those features. Its successful result does not
hide a Req rejection: comparison reports the mismatch.

### Each rule's program and its extra concepts

The [registry](./req_programs/__init__.py) associates each relation with explicit
validation/type/operation hooks. Implementations are grouped into small,
inspectable files:

- [Graph and binding-context rules](./req_programs/graph.py).
- [Type and alias rules](./req_programs/types.py).
- [Value and primitive operation rules](./req_programs/values.py).
- [Typed storage and initialization rules](./req_programs/bindings.py).
- [Function, method, and constructor rules](./req_programs/functions.py).
- [Record, field, nil, and Copy rules](./req_programs/records.py).
- [Sequential control-flow rules](./req_programs/statements.py).
- [Explicit unsupported-rule rejection](./req_programs/unsupported.py).

Shared services in [req_services.py](./req_services.py) supply fact indexes,
type values, mutable frames, state, bounded dispatch, and serialization.
[execution.py](./execution.py) coordinates validation and evaluation and
contains the separate, explicitly invoked Nod comparison oracle.
The [relation parser](./relations.py) and registry are also listed as shared
services. They are not omitted from the complexity view.

Rules are not independent mathematical universes. For example, application
needs arity, argument compatibility, call frames, and the invoked function.
The registry lists those dependencies; the HTML catalog additionally derives
tracked transitive import dependencies from actual implementation source.

The catalog reports complete grouped files, not misleadingly tiny wrappers.
Do not sum one shared file once per predicate. It reports unique-file totals
and tracked dependency-closure sizes, with other imports separately visible.
Line counts use distinct AST statement/expression starting lines, excluding
imports/docstrings; they are code-size measurements, not semantic complexity
or a proof of independence.

### Equivalence is measured, not assumed

The explicit oracle compares:

- Printed output.
- Rooted global object state and alias relationships, ignoring incidental IDs.
- Public semantic result types and constructor relationships.
- Acceptance or rejection and corresponding failure-stage categories.

It does not certify all possible programs, proof semantics, identical error
messages, instruction counts, or full type-theoretic equivalence.
Unsupported or resource-limit failures are not counted as matching semantic
rejections. Success on one test case remains a case-specific result.

The runner validates all requirements before executing statements. Unknown
rules, conflicting facts, missing contexts/signatures/order, invalid mutations,
and unsupported rules fail explicitly. No unsupported case falls back to Nod.
Resource failures are explicit errors, not false constraints.

### APIs and command-line execution

```python
from bridges.nod_adapter import translate
from bridges.execution import run_relations, compare_nod, program_catalog

source = "package main {Int x=5;print(x*2);}"
text = translate(source, check=False)["text"]
run = run_relations(text)
assert run["output"] == ["10"]

comparison = compare_nod(source)
assert comparison["equivalent"]  # This supplied program, not the whole language.
```

Download a description from the page, then run only that file:

```sh
.venv/bin/python -m bridges.execution description.bridge
.venv/bin/python -m bridges.execution description.bridge --check-only
.venv/bin/python -m bridges.execution description.bridge --trace
```

The loopback server adds:

```text
GET  /api/programs             registered source, dependencies, metrics, coverage
POST /api/run-requirements     {"text":"...","check_only":false}
POST /api/compare              {"source":"...","sources":{}}
```

The first execution request accepts no source text or hidden program object.
Only the separate comparison endpoint deliberately calls the original Nod.
The page can edit Req text directly; a comparison of the left-hand source is
not presented as validation of independently edited right-hand code.

```sh
.venv/bin/python -m unittest bridges.test_execution bridges.test_execution_ui
```

## Side-by-side Nod to Req translator

Start the separate loopback-only HTML server from the repository root:

```sh
.venv/bin/python -m bridges.server --port 8770
```

Open `http://127.0.0.1:8770/`. Nod source is on the left; generated
`node` and `Req_` descriptions are on the right. Source must use Nod package
blocks; the checker can inspect a library specification without a main block.
The [AnyBuilder input](./translation_example.nod) contains AnyBuilder, its
dependent predicate alias, const fields, and a constructor.

This adapter needs the existing Nod parser dependency from
[nod/requirements.txt](../nod/requirements.txt). The integer experiment below
still uses only Python's standard library and Node.

The page provides:

- Editable input, automatic translation, and explicit Translate.
- Optional Nod semantic checking, always with execution disabled.
- AnyBuilder, dependent-evidence, and abstract-method examples.
- Generated relation source that can be copied, downloaded, edited, and run
  when it belongs to the supported execution subset.
- Clickable output lines linked to source ranges and actual graph nodes.
- A graph inspector with direct dependencies or the complete graph.
- A vocabulary table listing each used relation and its implied facts.
- Explicit error reporting; invalid edits retain the last accepted output.

### Canonical nonredundant relation vocabulary

For these input declarations:

```text
public class AnyBuilder : Sort(2) {
    public const Type a;
    public TypeAlias B = a -> Prop;
    public const B b;
}
```

the important output relationships are:

```text
Req_IsClass(main.AnyBuilder, builtin.Sort_2);
Req_ClassField(main.AnyBuilder, main.AnyBuilder.a, 0);
Req_HasType(main.AnyBuilder.a, builtin.Sort_1);
Req_Const(main.AnyBuilder.a);

Req_FunctionType(main.AnyBuilder._function_type_1,
                 main.AnyBuilder.a, builtin.Sort_0);
Req_TypeAlias(main.AnyBuilder.B, main.AnyBuilder._function_type_1);

Req_ClassField(main.AnyBuilder, main.AnyBuilder.b, 1);
Req_HasType(main.AnyBuilder.b, main.AnyBuilder.B);
Req_Const(main.AnyBuilder.b);
```

This excerpt omits node declarations, visibility and context relations for
readability; the page emits the complete flat source. The generated syntax
places each statement on one line. Type and Prop are references to the
built-in Sort(1) and Sort(0), not new unrelated type declarations.

Redundancy is avoided by documented schema meaning, not by guessing:

| Relation | Facts already included |
|---|---|
| `Req_IsClass(C,S)` | C is a class/type/context with sort or target S |
| `Req_ClassField(C,f,i)` | f is a stored field at position i |
| `Req_TypeAlias(B,K)` | B is a transparent type alias, not a stored field |
| `Req_FunctionType(K,A,B)` | K is the type from A to B |
| `Req_DependentFunctionType(K,x,A,B)` | K is a type with binder x:A and codomain B |
| `Req_Parameter(C,x,i,T)` | x is an input of context C at position i, with type T |
| `Req_Constructor(f,C)` | f is a constructor/function context owned by C |

Consequently, no extra IsTypeAlias, IsField, IsType, IsContext, or parameter
HasType assertion is emitted where a stronger relation already states it.
Exact duplicate facts are emitted once. Public visibility, constness, field
membership and field typing remain separate because none implies the others.
`Req_SchemaParameter` distinguishes Nod's constructor-field inference from
ordinary explicit parameter types; it does not pretend a field name is a type.
Named contract implementations reference their whole alias and bind its
declared inputs without repeating a second signature.

Original expression occurrences stay fresh. Only references to the same named
declaration (including builtins) share symbol nodes. `Req_Apply` and
`Req_Operation` preserve ordered arguments and repeated uses such as x+x.
Bodies contain explicit statement positions, so assignments and output are
described rather than performed.

### What is checked?

By default, the original source goes through Nod's actual parser and
specification checker with execution disabled. The adapter then lowers its
source descriptions into a separate Node graph. Supported grammar surfaces
include packages/imports, classes, aliases, fields, abstract method
requirements, schema-directed constructors, ordinary/named-contract functions,
typed bindings, applications/views, and control-flow/body statements.
Unsupported categories fail explicitly; there is no generic text-dump fallback.

With semantic checking disabled, the page labels its output as descriptions
only. This can display a proposal containing type errors, but cannot make
those requirements true. External imported references are explicit `Req_ExternalReference` records.
The adapter accepts additional filename-keyed source texts and expands
allowlisted standard sources into the description. Name resolution remains
an explicit Req obligation. This page uses an additional-source JSON editor,
not the Nod playground's virtual file explorer.

[`relations.py`](./relations.py) defines the flat vocabulary and its parser:

```python
from bridges.nod_adapter import translate
from bridges.relations import parse_relations

result = translate(source, check=True)
round_trip = parse_relations(result["text"])
assert round_trip["text"] == result["text"]
```

This parser validates declaration order, referenced symbols, relation names,
arity, and scalar argument shapes. It is **not another implementation of
Nod's semantic checker**, and it does not discharge type/logic requirements.
It is a structural description schema, not a trusted proof certificate.
Neither it nor the HTML server executes the input program.

Each relation is an actual Node with physical dependency slots. Source
provenance retains the original parsed Nod node ID, category, line/column and
character range. Those source IDs and the new relation graph IDs are separate
namespaces. A final description node reaches the whole generated graph.
No dangling placeholders or same-target duplicate outputs are introduced.

The independent API is:

```text
POST /api/translate
{"source": "...Nod source...", "check": true}
```

Success returns `text`, `rows`, `schemas`, `graph`, and an explicit checking
status. Errors return no partial translation. The server serves only its
allowlisted assets and reuses the existing read-only graph renderer; it does
not add routes or files to the Nod playground. Translation never executes
input programs; execution and comparison are separate actions.

```sh
.venv/bin/python -m unittest bridges.test_translation bridges.test_language
```

## Try the prototype

Run from the repository root with Python 3.10 or later:

```sh
python3 -m bridges bridges/example.bridge --bind x=7
python3 -m bridges bridges/example.bridge --bind x=3
python3 -m bridges bridges/example.bridge
python3 -m bridges bridges/example.bridge --context gg --bind x=7 --bind gg.y=8
python3 -m bridges bridges/example.bridge --bind x=7 --graph
python3 -m unittest bridges.test_language
```

The [complete example](./example.bridge) contains:

```text
node x;
Req_Nat(x);
Req_BiggerThan(x, 5);

z = x + x;
Req_Equal(z, 14);

ctx gg {
    node y;
    Req_Nat(y);
    Req_IsParam(y, gg);
    Req_BiggerThan(y, x);

    total = z + y;
}
```

The root evaluation selects only root requirements and bindings. Selecting
`gg` includes its ancestors' requirements and its own; sibling contexts do
not become active.

| Evaluation | Observable result |
|---|---|
| Root, x = 7 | Satisfied; x = 7 and z = 14 |
| Root, x = 3 | Violated; z = 6, x > 5 and z = 14 both fail |
| Root, no x binding | Unresolved; neither x nor z gets an invented value |
| gg, x = 7 and gg.y = 8 | Satisfied; gg.total = 22 |
| gg, x = 7 and no y binding | Unresolved; gg.y and gg.total remain symbolic |

A failed requirement does not prevent reporting diagnostic computations.
For example, z = 6 can be shown when x = 3, but the realization is still
marked Violated, not accepted as satisfying the context.

### Implemented syntax and semantics

- `node x;` introduces a symbolic input, not a mutable storage cell. It has
  no concrete value until an evaluation supplies a binding.
- `z = x + x;` introduces a new computed binding. This is a definition, not
  assignment to an existing symbol. Rebinding an existing name is rejected.
- Arithmetic supports integer literals, earlier element references,
  parentheses, unary `+`/`-`, and binary `+`, `-`, `*`, `/`. Division
  truncates toward zero; division by zero is InvalidInput, not false.
- `ctx gg { ... }` introduces a lexical context. Nested contexts inherit
  earlier outer bindings. Local names are qualified as `gg.y` in input/output
  reports, but inner names cannot be used from sibling or outer scopes.
  Declaration order is explicit; forward references and cycles are rejected.
- Requirements inside a context belong to that context. `Req_IsParam(y,gg)`
  records y as a fixed input parameter of the current context. It requires a
  visible declared input node, not an arbitrary computed expression.
- Every evaluation uses a copied binding environment. Another evaluation can
  supply different values without changing the graph or previous reports.
  There is no assignment operation or setter for a parameter.

The requirement vocabulary is deliberately small:

| Requirement | Input contract and condition |
|---|---|
| `Req_Int(x)` | x is an integer |
| `Req_Nat(x)` | Integer x is nonnegative |
| `Req_Equal(x,y)` | Two integers are equal |
| `Req_BiggerThan(x,y)` | First integer is strictly greater than the second |
| `Req_LessThan(x,y)` | First integer is strictly less than the second |
| `Req_IsParam(x,C)` | x is an input used as a parameter in current context C |

Use the spelling `Req_BiggerThan`. Unknown requirement names and incorrect
argument counts are rejected, not ignored.

The current evaluator is an integer subsystem: Bool, Float, strings, and null
are not integer bindings. Python API bindings of those kinds produce
InvalidInput reports. Negative integers are valid inputs but violate Req_Nat.
Requirements over unbound operands are Unresolved; they are not assumed true
and are not automatically solved. Even `Req_Equal(x,3)` does not assign x.
Conflicting requirements are not automatically diagnosed without bindings.

Req_IsParam is structural: its declaration can be checked even while its
numeric input remains unresolved. It establishes a role, not that any numeric
requirements hold or that a realization exists.

### Python interface and retained information

```python
from bridges import evaluate, parse

program = parse("node x; Req_Nat(x); Req_BiggerThan(x,5); z=x+x;")
first = evaluate(program, {"x": 7})
second = evaluate(program, {"x": 8})

assert first.values["z"] == 14
assert second.values["z"] == 16
assert program.expression("z") == "(x + x)"

graph = program.export_graph()
report = first.as_dict()
```

The source [parser](./language.py) constructs actual Node descriptions.
The independent [integer subsystem](./integers.py) has no dependency on the
parser, graphs, or contexts. The [evaluator](./runtime.py) connects graph
expressions and requirements to those integer operations.

`program.graph` is an immutable `node.GraphSnapshot`. `argumentSlots` preserves
logical argument order: both arguments of Add(x,x) refer to the same x
dependency while physical output targets remain distinct. Context headers
precede their contents; later context-body nodes collect those contents without
creating cycles. Unknown numeric values do not require empty output slots.

Descriptions and evaluation reports are immutable. Result values are not
written into Node.value or substituted for the original operation nodes.
The graph export includes contexts, named symbols, expression arguments,
slot mappings, source locations, immutable byte payloads, and real outputs.
Each requirement report identifies the requirement node, its context,
arguments, missing inputs, and any input/evaluation error.

### Outcomes and deliberate limits

Reports distinguish Satisfied, Violated, Unresolved, and InvalidInput.
The overall report prioritizes InvalidInput, then Violated, then Unresolved;
individual requirement results remain available. No requirement report is
itself a mathematical proof object.

CLI exit codes are 0 for Satisfied, 1 for other reported outcomes, and 2 for
source/input errors or resource exhaustion. Unknown binding names, bindings
for computed nodes, out-of-context bindings, bad source, and unknown schemas
are explicit errors. A missing input is not an error and does not become zero.

Budgets: 32000 source characters, 5000 tokens, 10000 nodes, 64 levels of
expression/context nesting, 1024 digits per literal, and 4096 bits per integer
input or computed result. Budget exhaustion raises an explicit limit error,
never a false requirement. Graph evaluation is a finite topological pass;
no user loops, callbacks, host-source evaluation, or filesystem imports exist.
The CLI reads only the source file explicitly requested by the caller.

## 1. Goal

Make focused systems independently useful, rather than requiring every task
to be expressed inside one enormous domain model.

```text
Small system:
    clear input vocabulary
    useful operations
    explicit assumptions and constraints
    clear limits of applicability

Intelligence:
    chooses a suitable system
    interprets the input
    tries constructions and operations
    interprets the result
```

Intelligence can propose a useful interpretation without first proving a
complete equivalence between the original situation and the receiving system.
For example, image recognition can turn pixels into text that another system
can process. Correct processing of the text does not establish that the
recognition was faithful to the image.

Internal correctness and interpretation reliability are separate guarantees.

## 2. What is a small system?

A system declares:

- Its elements, descriptions, and input kinds.
- Its permitted construction and computation rules.
- Its constraints and validation procedures.
- Its assumptions, if any.
- Its public input/output interface.
- Its error behavior and limits.

"Closed" means self-contained relative to this explicit boundary: operations
must not depend on undeclared information or secretly assume new facts.
It does not mean logically complete, able to decide every proposition, or
isolated from all implementations and dependencies.

Different systems may use different vocabularies, representations, and
assumptions. Each remains useful within its scope. Connecting systems must not
silently merge all their assumptions into a universally valid theory.

The initial candidates are:

1. An integer computation system.
2. A proposition-description system.
3. A narrow arithmetic-proposition bridge.

## 3. Construction, validation, and execution

The shared perspective is:

```text
Rules constrain permitted descriptions.
Descriptions specify further constructions and requirements.
Validation checks the supplied information.
Execution produces values or state transitions.
```

A constraint is a requirement, not necessarily a value-producing operation.
An operation can construct information that must satisfy constraints.
Running a program is therefore not merely evaluating a collection of
true/false results.

System-specific rules remain outside the Node foundation. Committing a
structurally valid graph does not establish arithmetic correctness, typing,
or the truth of a proposition described by its nodes.

## 4. Elements, bindings, and contexts

Distinguish an element from the storage or symbol used to refer to it.

| Concept | Meaning |
|---|---|
| Element/value | Something that inhabits a system's domain |
| Mutable variable | Storage whose current binding can change |
| Const binding | A supplied or defined binding that cannot be reassigned |
| Given parameter | An arbitrary symbolic element available in a context |
| Context | Available bindings, definitions, hypotheses, and requirements |

These are design roles, not claims that mathematical texts use the same
terminology. In mathematics, "variable" often means a symbolic parameter,
not mutable storage.

A given parameter is fixed during one argument, but can have different
interpretations in different realizations of the context:

```text
Context C:
    given x : Integer
    ConstraintGreater(x, 0)
```

This does not choose a particular positive integer. A valid realization
supplies a binding and establishes the required condition.

A context can grow by introducing parameters, defining expressions from
existing bindings, and adding hypotheses or derived evidence:

```text
given x : Integer
let y = x + 1
```

y is determined by x; it is not a new independent parameter.

Fixing an object reference does not freeze mutable fields. Reasoning about
such fields needs stable data, an explicit snapshot, or a state version.

## 5. Constraints and propositions

For logical constraints, separate:

```text
Greater(x, 0)                  a proposition description
Constraint(C, Greater(x, 0))  a requirement of context C
h : Greater(x, 0)             evidence or a local hypothesis
```

Describing a proposition does not establish it. Registering a constraint
creates an obligation, or an explicitly recorded local hypothesis; it must
not silently manufacture proof evidence.

```text
x := 3                  changes a mutable binding
ConstraintEqual(x, 3)   restricts admissible context bindings
```

Adding the equality condition narrows the context. A result established
under it cannot be exported as a result for every unrestricted x.

Constraints can relate several parameters. They must be satisfied together
when a context is realized. Not finding a contradiction is not proof that
all requirements are compatible or that a satisfying element exists.
Contradictory hypotheses may be used in conditional reasoning about an
impossible context, but they do not provide a realizable set of inputs.

### Executable constraint results

For a terminating validation procedure, distinguish:

```text
Satisfied
Violated
InvalidInput
```

The boundary between invalid input and a violated requirement belongs to
the procedure's documented input contract.

This result format does not guarantee termination. General computations
can be partial. Work-budget failures are execution errors or unresolved
checks, not "false" and not necessarily invalid input.

Likewise, rejection of a supplied proof means that justification failed;
it does not by itself refute the proposition.

## 6. Context dependencies must survive

An existing proof must not acquire a different meaning after mutation:

```text
Context C0:
    n0 = 7
    evidence of Equal(n0 * n0, 49)

Later program state:
    storage n now contains 8
```

The evidence still concerns n0, not the new contents of n.
Expressions and evidence must retain their relevant context dependencies.
Reusing them requires compatible bindings and assumptions.

Local hypotheses remain premises or inputs of exported results. A global
trusted assumption is a different kind of declaration and must be recorded
explicitly. A bridge must not hide either kind of dependency.

## 7. Bridges belong outside the connected systems

```text
Integer system       Proposition system
      ^                    ^
      +-- Arithmetic bridge --+
```

The integer system need not implement every logical feature.
The proposition system need not understand the internal representation of
integers, functions, images, or other domains.

The bridge depends on selected interfaces of both systems and introduces
only the connection needed for a task. It is itself a small specification,
not a free disappearance of dependencies.

Avoid both extremes:

- Merging all internals into one tightly coupled combined system.
- Pretending a conversion function automatically preserves all meaning.

A bridge contract states what it maps, which relationships it preserves,
under which assumptions it works, and what information it loses.
It need not be invertible or preserve every source-system feature.

| Connection | Appropriate use |
|---|---|
| Heuristic interpretation or analogy | Suggest inputs, constructions, or conjectures |
| Checked partial bridge | Transfer specified relationships under stated conditions |
| Exact formal interpretation | Transfer the judgments justified by its preservation contract |

An approximate bridge may establish error bounds rather than exact equality.
Exploration can use incomplete mappings; accepted conclusions must not exceed
the guarantees actually established.

## 8. First concrete bridge: arithmetic claims

Start with finite, supplied information rather than universal theorem search.

### Integer computation

The integer system provides values, bindings, and arithmetic expressions.
Its division rule must be explicit; for the initial experiment, use integer
division truncating toward zero, with division by zero an error.

```text
Fixed binding: n0 = 7
Evaluate: n0 * n0
Result: 49
```

### Proposition description

The external bridge defines:

```text
ArithmeticEqual(leftExpression, rightExpression)
```

For example:

```text
P = ArithmeticEqual(n0 * n0, 49)
```

The proposition system can then compose P with other claims using its own
logical operations.

### Computation-based verification

Under the captured bindings:

1. Validate that both expressions belong to the integer subsystem.
2. Evaluate each expression using that subsystem.
3. Compare the resulting exact integers.
4. Report satisfied, violated, or an explicit evaluation/input error.

If the proposition system accepts evidence from this procedure, that
introduction rule and its trust boundary must be declared. An unrestricted
"create proof" constructor is not a substitute for verification.

Checking the case n0 = 7 does not prove the claim for all integers.
General quantified claims require symbolic laws, another justified proof
procedure, or explicitly recorded assumptions.

## 9. Using the existing Node layer

We use its actual rules:

- Nodes have permanent identities and optional immutable byte values.
- Output-slot counts are fixed at creation.
- Nonempty targets must precede their source in node order.
- Every output slot is bound before commit.
- Empty slots are allowed only while drafting.
- Nonempty physical targets of one node are distinct.
- Root is first, has no output slots, and cannot be deleted.
- Graph snapshots are immutable; runtime storage is separate.

An arrow still means "based on this information." It is not automatically
a function, theorem, causal relationship, or categorical morphism.

Subsystem schemas define what node payloads and numbered slots mean.
The Node layer supplies no built-in kind tags, labeled-edge semantics,
integer arithmetic, type theory, or proposition rules.

For an arithmetic claim, create dependencies first:

```text
integer values / fixed bindings
    -> arithmetic expression
    -> proposition description
    -> validation result with its context dependencies
```

That diagram describes construction order; actual output arrows point from
later descriptions to their earlier dependencies.

Repeated logical uses of one dependency can be described by schema metadata
mapping argument positions to physical slots. Do not violate the foundation's
distinct-target rule or require equal expressions to share Node identities.

Mutable variable storage must not be implemented by changing a published
Node.value. A new fixed binding or state description requires new information.

If separate graphs are used, their numeric node IDs are graph-local.
Cross-system references must identify the system/graph as well as the node.
An output link cannot directly target a node from another graph; use explicit
bridge descriptions or a deliberately shared graph, with checked provenance.
The graph-organization choice remains to be implemented.

## 10. Acceptance criteria for the first implementation

- Subsystems work without importing one another's internals.
- The bridge exposes a small documented contract.
- Correct arithmetic claims are accepted and incorrect ones are rejected.
- Missing bindings, malformed expressions, and division by zero are explicit
  failures, not successful defaults.
- Changing runtime storage cannot reinterpret an old fixed claim.
- Assumptions and interpretation guarantees remain visible.
- Structural graph validation and subsystem validation are separate checks.
- No host-source evaluation or arbitrary filesystem imports are introduced.
- No general proof search, real-number theory, or universal soundness result
  is claimed from a finite arithmetic demonstration.

## Related approaches

- [IMPS little theories](https://imps.mcmaster.ca/manual/node10.html):
  focused theories linked through formal interpretations.
- [MMT](https://kwarc.info/systems/mmt/):
  modular representation of declarative languages and foundations.
- [Hets](http://www.hets.eu/):
  heterogeneous specifications and logic translations.

These are precedents, not dependencies of this experiment. Our emphasis is
focused executable systems plus task-appropriate interpretations, with a
clear distinction between useful mappings and formally justified transfer.
