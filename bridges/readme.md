# Bridges: three separate semantic systems

This is a new, intentionally small experiment, not the earlier Nod translator.
The earlier implementation is preserved in `../bridges_somestrangetry/`.
No code here imports it or Nod. The only reused language foundation is
[Node](../node/layer0.py).

## Run

From the repository root, using the existing Python environment:

```sh
.venv/bin/python -m bridges bridges/example.bridge --trace
.venv/bin/python -m unittest bridges.test_systems
```

The [example](./example.bridge) produces `26`, `20`, and `-3`.
No third-party dependencies are needed for this experiment.

## Interactive HTML demonstration

```sh
.venv/bin/python -m bridges.server --port 8771
```

Open <http://127.0.0.1:8771/>. This is the new separate-systems page, not the
earlier Req translator on port 8770.

- Run each subsystem alone: arithmetic, an opaque nominal typing fact, or
  identity applied to a string. These actions bypass the composition Bridge.
- Edit and execute a composed program; examples include a deliberate type
  mismatch and nominal identity without constructing a value.
- Inspect the actual bridge trace split by connection.
- Browse graph descriptions grouped by owning subsystem; select a node to
  see its direct dependency diagram, repeated logical arguments, physical
  links, and incoming uses.
- Read the actual Python source of every subsystem, bridge, graph storage,
  and language parser.

Edits mark existing results stale. Failed programs keep earlier results
explicitly labelled as previous, never as successful current execution.
All programs run through the same language implementation as the CLI.
No browser-supplied Python is executed.

The loopback-only server exposes:

```text
GET  /api/components    allowlisted implementation source and initial example
POST /api/run           {"source":"print 2+3"}
POST /api/demo          {"system":"number"}  # or "type", "function"
```

The page has no external assets, analytics, or package dependencies.
Source stays in the page and the local Python process; there is no project
upload or host-file import feature.

```sh
.venv/bin/python -m unittest bridges.test_systems bridges.test_server
```

```text
let offset = 10
fn addOffset(x:Int) -> Int = x + offset
fn twice(x:Int) -> Int = x + x
let result = twice(addOffset(3))
print result
```

This is line-oriented syntax. An optional trailing semicolon and `#` comments
are accepted. Expressions support integers, names, `+`, `-`, unary minus,
`*`, `//`, parentheses, and positional calls to earlier named functions.
`//` is floor division, including for negative numbers.
Expressions are parsed with Python's AST parser, but never passed to `eval`
or `exec`; only the explicitly listed syntax is lowered.

## Where does each meaning live?

| Component | Owns | Does not know |
|---|---|---|
| [Number system](./number_system/__init__.py) | Integer bounds, literal/operation descriptions, arithmetic results | Types, function contracts, call frames |
| [Type system](./type_system/__init__.py) | Nominal type formation, explicit typing facts, exact type agreement | Integer arithmetic, function execution, arrows |
| [Function system](./function_system/__init__.py) | Parameters, definitions, applications, binding opaque argument values | Integers, arithmetic operators, typing |
| [Bridges](./bridge.py) | The chosen typing and evaluation connections | No claim to universal composition |
| [Graph storage](./graph.py) | Immutable description payloads, earlier-node links, logical argument slots | All language-specific validity rules |
| [Surface language](./language.py) | Names, declaration order, expression syntax, lowering | No hidden alternative evaluator |

The three subsystem folders import the shared description storage and Node,
not each other. Tests launch each subsystem with imports of its peers blocked.

### Connection 1: numbers and types

The number system does **not** declare `Int` or classify its nodes.
The bridge chooses to register nominal `Int`, classify integer literals as
`Int`, and require `Int` operands for integer operations.

Using `Numbers.literal(3)` directly creates an untyped arithmetic node.
Using `Bridge.literal(3)` additionally records an explicit typing fact.
Tests distinguish these paths: bridge arithmetic rejects an unclassified node.

### Connection 2: functions and types

The function system can bind and return opaque Python values, including strings,
without importing numbers or types. A callback interprets the opaque body term.

The bridge adds a separate contract mapping: parameter types and a result type.
It checks the body against the result at definition time and argument types at
application construction time. These contracts are also graph facts.
**There is no function-type constructor in the basic type system.**

```text
type Token
fn identity(x:Token) -> Token = x
```

This forms a type and checks an identity body without arithmetic and without
turning `Token` into a function. It does not construct an inhabitant of `Token`.
Calling `identity(3)` rejects: `Int` is not `Token`.

The type system stores assertions; it does not independently prove their
justification. The bridge is trusted to introduce appropriate facts for the
language. Direct Python callers can assert a type, just as they can directly
construct a function. This is an explicit trust boundary, not a proof kernel.

### Connection 3: functions and computation

The bridge evaluates argument expressions, asks the function system to bind
their opaque values to parameter nodes, and supplies its body evaluator as a
callback. Arithmetic inside the body is dispatched to the number system.
Function binding itself does not inspect the values or recognize `+`.

The trace identifies these three connections. The bridge is substantive
semantics, not merely wiring: it selects call-by-value evaluation and the
particular combinations allowed. This code is the cost of composition and is
deliberately visible.

## What remains deliberately separate or unsupported?

- Types are nominal atoms only: no subtyping, aliases, universes, dependent
  types, or type-level computation.
- Functions are named, fixed-arity, first-order, single-expression definitions.
  No recursion, forward references, partial application, or function values.
- Bindings are immutable and may refer only to earlier declarations.
  Parameters may shadow globals and have fresh Node identities.
- The runtime bridge currently transports integer values. It cannot evaluate
  arbitrary externally asserted nominal types; another runtime adapter would
  be needed. The standalone function system itself is generic.
- Pure expressions may be recomputed when their graph is revisited; there is
  no mutation, memoization, or observable function-side effect.
- All source is lowered and checked before any evaluation. Integer division by
  zero and resource exhaustion are explicit runtime errors.
- Source: 32000 characters; expression: 300 syntax nodes; description graph:
  10000 nodes; integers: 4096 bits; evaluation: 20000 visits / depth 64.

The physical graph is the existing immutable Node DAG. Description payloads
retain subsystem ownership, operation kind, and logical argument slots.
`x + x` therefore has two logical operands but one shared physical target.
Types, contracts, function definitions and expression graphs remain in the
committed snapshot; runtime frames are separate.

This experiment does not claim that splitting modules eliminates semantic
interaction. It demonstrates a narrower claim: the arithmetic, nominal typing,
and binding mechanisms can each be used alone, while their selected
interactions are concentrated in a small, explicit bridge.
