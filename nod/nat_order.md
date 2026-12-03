# A checked proof of `Nat 7 > Nat 5`

Load **7 > 5 / checked proof** in the playground. This replaces a project only
after the existing unsaved-edit confirmation. The complete executable source is
[`nat_order_example.nod`](nat_order_example.nod); the independent, compiled Lean
comparison is [`nat_order_reference.lean`](nat_order_reference.lean).

## Universal example: every Nat n satisfies n + 2 >= 1

Load **Every Nat: n + 2 >= 1** in the Nod playground.
The [complete example](nat_bound_example.nod) checks a function with a bound,
symbolic natural-number input, not a finite collection of Boolean comparisons:

```nod
class Bounds {
    TypeAlias AllNat=((n:sys.numbers.Nat) ->
        sys.numbers.order.Le(one,sys.numbers.NatSuccessor(sys.numbers.NatSuccessor(n))));
}
static func AllNat Bounds.prove {
    return sys.numbers.order.Lift(
        zero,
        sys.numbers.NatSuccessor(n),
        sys.numbers.order.ZeroLe(sys.numbers.NatSuccessor(n)));
}
```

`succ(succ(n))` is the canonical Peano expression for `n+2`.
`Le(one, succ(succ(n)))` states `1 <= n+2`, equivalently `n+2 >= 1`.
The proof uses the reusable library introductions:

```text
ZeroLe(k)       : Le(0, k)
Lift(a, b, h)   : Le(succ(a), succ(b)), provided h : Le(a,b)
```

Choose `k=succ(n)` and lift once. No choice or case split on `n` is required.
`Bounds.prove` is checked for its symbolic input before the example applies
it to zero and one for the runtime proof viewer. Those two applications are
demonstrations, not the justification of universality.

The existing `Numbers.add` is an effectful loop and is not a static type-index
normalizer. This example deliberately uses the constructor expression; it
does not claim that Nod has proved an equality theorem about that particular
library implementation of addition.

**Trust boundary:** ZeroLe and Lift are two new general, source-declared order
introduction rules in the protected order package. Nod checks their interfaces
and uses but does not derive their arithmetic validity from Refl/Step or a
general induction principle. They are not a theorem-specific introduction
for this bound. The [independent Lean reference](nat_bound_reference.lean)
proves both general rules and the universal theorem using Lean's Nat order;
its printed axiom dependencies are empty. This does not turn Nod's arbitrary
introduction mechanism into Lean's inductive kernel.

Dependent-arrow binders are stable symbolic parameters, just like named
contract inputs. They may index immutable proposition descriptions but cannot
be reassigned or used to treat arbitrary mutable records as static values.

## What Lean means

Lean's natural numbers have constructors `Nat.zero` and `Nat.succ`.
Its order has these introduction rules:

```lean
Nat.le.refl : n ≤ n
Nat.le.step : n ≤ m → n ≤ Nat.succ m
```

Strict order is a definition, not an extra proof constructor:

```text
7 > 5  =  5 < 7  =  Nat.succ 5 ≤ 7  =  6 ≤ 7
```

Consequently the complete proof is reflexivity at six, followed by one step:

```lean
theorem seven_gt_five : (7 : Nat) > 5 :=
  @Nat.le.step 6 6 (@Nat.le.refl 6)
```

The reference file includes explicit recursive numerals, definitional-equality
checks, and `#print axioms`. Lean reports no axioms for this theorem.

## The actual Nod rules

`sys.numbers` already defines `Nat:Type` and the immutable construction layouts
`NatZero@Nat` and `NatSuccessor@Nat`. `Nat` is still source-level library code;
the checker does not turn its values into Python integers to compare them.

The protected source package `sys.numbers.order` now defines:

```nod
public class Le {
    public const @@sys.numbers.Nat n;
    public const @@sys.numbers.Nat m;
}
public constructor func Le(n,m) Le@Prop { this.n=n; this.m=m; }

public class Refl { public const @@sys.numbers.Nat n; }
public constructor func Refl(n) Refl@Le(n,n) { this.n=n; }

public class Step {
    public const @@sys.numbers.Nat n;
    public const @@sys.numbers.Nat m;
    public TypeAlias H=Le(n,m);
    const H h;
}
public constructor func Step(n,m,H h) Step@Le(n,sys.numbers.NatSuccessor(m)) {
    this.n=n; this.m=m; this.h=h;
}
```

`Le` constructs a **proposition description**, not its evidence. `Refl` and
`Step` are source-declared introduction rules, authorized only in that
proposition schema's own package. Each constructor is checked against its
schema-dependent result. In particular, `Step` checks the same left index and
the exact previous right index in its premise.

`Order.lt(n,m)` is the pure type definition `Le(NatSuccessor(n),m)`;
`Order.gt(n,m)` is `Order.lt(m,n)`. There is no independent `Gt` assertion
or empty proof constructor for an arbitrary supplied proposition.

After constructing `zero` through `seven` with explicit const Peano values:

```nod
TypeAlias SevenGreaterFive=sys.numbers.order.Order.gt(seven,five);
TypeAlias FiveLessSeven=sys.numbers.order.Order.lt(five,seven);
TypeAlias SixLeSeven=sys.numbers.order.Le(six,seven);
TypeAlias SixLeSix=sys.numbers.order.Le(six,six);
const SixLeSix reflexivity=sys.numbers.order.Refl(six);
const SevenGreaterFive seven_gt_five=
    sys.numbers.order.Step(six,six,reflexivity);
const FiveLessSeven sameProof=seven_gt_five;
const SixLeSeven reducedProof=seven_gt_five;
```

The inline proof term is:

```nod
sys.numbers.order.Step(six,six,sys.numbers.order.Refl(six))
```

The assignments to all three goal aliases are checked, not just displayed.
`5 > 7` and `7 > 7` are perfectly formable propositions, but the above proof
does not type-check for them. A Boolean, an unrelated proof, or a reflexivity
proof at five cannot fill `Step(six,six,...)`. Default/nil/literal/Copy
construction and client-package introduction rules do not bypass the rules.

## Checked constructor terms and staging

Result annotations permit an applied semantic type expression after `@`,
for example `Refl@Le(n,n)`. The parser produces ordinary call nodes and uses
the same call checker as expressions. Formal parameter types remain simple
types or checked `TypeAlias` names.

Proposition descriptions can now mention bound const values of an immutable
algebraic semantic type, including class schema fields. Substituting actual
arguments normalizes the proposition's complete index trees. Symbolic scalar,
mutable, arbitrary runtime callback, and unbound runtime captures remain
unsupported. A parameter used as a type dependency cannot subsequently be
assigned.

Closed immutable algebraic construction terms compare structurally: two
independently constructed `NatSuccessor(NatZero())` values denote the same
index. Their layouts must have only const fields, recursively immutable
semantic field types, and explicit stable constructor field values.
Ordinary class records retain their existing identity/alias semantics; this
is not a global structural-equality change. Runtime object equality is also
unchanged. `Numbers.fromInt` is an effectful loop, not a static numeral
elaborator: use explicit immutable constructor terms for closed proof indices.

## API and proof graph

`POST /api/run` takes the existing `{source, sources}` request, unchanged.
Successful results additionally include:

* `proofReports`: one entry per distinct completed proof object, with its
  top-level `names`, `proposition`, introduction `rule`, `proofTerm`,
  `expandedProofTerm`, normalized `fields`, `premises`, and `typeAliases`.
  `definitionallyEqual` records each checked alias's actual source expression.
* `proofGraph`: a Node-backed dependency graph with `final` and `nodes`.
  Nodes have `id`, `position`, `kind`, `label`, `outputs`, `children`, and
  `childSlots`. Introduction and evidence nodes carry `source`/`ruleSource`
  references (`node`, `file`, `line`, `column`, `package`) into the checked
  source graphs. Premise IDs refer to earlier evidence nodes.

For `seven_gt_five`, the rule is `sys.numbers.order.Step`, its sole premise
is a `sys.numbers.order.Refl` evidence node, and the normalized endpoints
contain six and seven successor constructors respectively. The full trees
are present; `numeral:6` and `numeral:7` are **presentation-only counts**.
No arithmetic comparison or certificate validity decision uses these counts.

The playground's `#proof-reports`, `#proof-details`, and `#proof-graph` display
these returned objects. Click a report or graph node for its details. They are
derived from completed checked calls, not a handwritten parallel proof
catalog. Nod code still cannot inspect proof fields or match on proofs:
this is read-only derivation-description introspection, not an eliminator.
An error returns no partial proof graph; the UI retains and labels the
previous accepted project result, as before.

## Trust and limits

This is constructive checking of explicit closed Peano proofs, not a general
real-number theorem prover, automatic tactic engine, or Lean replacement.
There is no global axiom assumption in the example and no `require(Bool)`
proof bridge. Nod trusts its checker, structural normalization, and the
reviewed standard-source introduction declarations. Those declarations
play the role of the natural-order inductive rules; this document does not
claim a mechanized metatheorem about the entire Nod language.
