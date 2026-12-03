# Nod

Nod is a graph-backed language with explicit class specifications, checked
type aliases, independent semantic type/layout views, named function contracts,
and managed execution.

All source code lives inside `package name { ... }` blocks. Executable requests
have exactly one `package main` block in the entry source; filename-keyed
additional sources merge non-main packages. Package variables initialize by
dependencies before sequential statements. Abstract classes are structural
instance-method contracts, not inheritance.

The repository has two implementation components:

- [node/](./node/readme.md): immutable node values, ordered fixed-slot graphs,
  draft editing, and validated snapshots.
- [nod/](./nod/nod.md): tokenization, grammar composers, semantic checking,
  runtime values, and the local playground.

## Run the playground

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r nod/requirements.txt
.venv/bin/python -m nod.server --port 8769
```

Open `http://127.0.0.1:8769/`. The
[formal checker](./nod/theory.html) checks named semantic/class types and `TypeAlias`
aliases without executing program effects.

```text
package main {
class Counter { Int value; }
constructor func Counter(Int value) Counter { this.value=value; }
Counter counter=Counter(3);
print(counter.value);
}
```

Constructors always declare explicit result types. Ordinary functions may
omit the result for a procedure: `static func Functions.show(Int n){print(n);}`.
There is no source `Void` type. Named constructors use
`constructor func Counter.named(Int value) Counter { ... }` and are called
as `Counter.named(value)`. A complete named `TypeAlias` contract remains
`static func H Owner.prove { ... }`, with H supplying the entire function type.

See the [language guide](./nod/nod.md),
[dependent classes and contracts](./nod/dependent_classes.md),
[formal checking guide](./nod/theory.md), and complete examples:

- [Scalar values and methods](./nod/example.nod).
- [Native String and type-only scalar views](./nod/string_example.nod).
- [Library Nat and checked data cases](./nod/nat_example.nod):
  explicit `import sys.numbers;`, ordinary zero/successor objects, and Nod
  arithmetic via `Numbers.add/sub/mul/div/mod`, `fromInt`, and `toInt`.
  Int, Bool, Float, and String stay primitive; Nat has no native coercion/operators.
- [Checked `Nat 7 > Nat 5`](./nod/nat_order.md):
  source-level reflexivity/step rules, explicit Peano indices, full proof
  description graphs, and an independent Lean reference.
- [Every Nat `n`: `n + 2 >= 1`](./nod/nat_bound_example.nod):
  a symbolic function proof using general zero-bound/successor order rules,
  available in the Nod playground, with an
  [independent Lean theorem](./nod/nat_bound_reference.lean).
- [Dependent classes](./nod/dependent_example.nod).
- [Any and Exists evidence](./nod/proposition_example.nod).
- [Semantic types and distinct Nat/Choice layouts](./nod/layout_example.nod):
  `Define T:Type` introduces a fresh type with no initial builders;
  `X@T value` preserves layout X, while `@@T value` erases only layout knowledge.
  Construction rules belong to the semantic type's exact declaring package.
- [Named class checks](./nod/theory_example.nod).
- [Packages](./nod/package_example.json).
- [Merged package initialization](./nod/package_dependency_example.json):
  two files define `chain`; its variable order is `b,c,q,g,z`.
- [Structural abstract methods](./nod/abstract_example.nod):
  object aliases dispatch through checked `Display` and `@@Display` views.
- [Dependent AnyEvidence results](./nod/any_evidence_example.nod):
  one alpha-equivalent constructor contract specializes to distinct propositions.

## Run semantic Language X directly

The separate [Bridges Layers experiment](./bridges_layers/readme.md) runs
semantic `node` / `Req_xxx` graphs without using Nod as its checker or runtime:

```sh
.venv/bin/python -m bridges_layers bridges_layers/direct_example.x
# 15
.venv/bin/python -m bridges_layers.server --port 8772
```

Open <http://127.0.0.1:8772/?mode=x> to paste or open an X file and run it
directly. The Nod translator remains optional. See the
[supported forms and explicit gaps](./bridges_layers/readme.md).

## Validate

Run from the repository root:

```sh
.venv/bin/python -m unittest discover
node --test nod/test_project.cjs
.venv/bin/python -m node.layer0_demo
elan run leanprover/lean4:v4.35.0 lean nod/theory_reference.lean
```

The Lean file independently models selected type contracts, natural-number
layouts, and evidence introductions. It does not prove arbitrary Define rules
sound, and the playground does not invoke Lean.
