# Semantic types, layout views, and dependent contracts

Nod separates a value's **semantic type** from its optional known construction
class. These are static judgments, not physical Node identities. Syntax nodes
remain fresh occurrences; the Node foundation is unchanged.

## Views and construction rules

```text
package numbers {
    public Define Nat:Type;
    public class NatZero {}
    public constructor func NatZero() NatZero@Nat {}
    public const NatZero@Nat Zero=NatZero();
    public class NatSuccessor { public const @@Nat currentNat; }
    public constructor func NatSuccessor(@@Nat n) NatSuccessor@Nat {
        this.currentNat=n;
    }
    public const NatSuccessor@Nat One=NatSuccessor(Zero);
}
```

`NatZero@Nat` and `NatSuccessor@Nat` have the **same** semantic type but different
layouts and payload fields. There is no invented common record layout.
`X@Y value` requires semantic type Y and class X; `@@Y value` requires only Y.
An incomplete `X@ value` is rejected. Every view retains a valid semantic type.
Erasure from `X@Y` to `@@Y` is allowed; narrowing back is not automatic.
An annotation such as `(value:@@Y)` also erases access to layout fields.
The checker uses the binding's declared view, never its actual runtime payload,
to authorize a field projection. Type-only views cannot project fields or aliases.

`Define T:Type;`, `Define P:Prop;`, and `Define T:Sort(n);` introduce fresh
nominal semantic types with **no initial construction rules**. They do not
alias another type or assume a proof/value. `Define x:Nat;` and declarations in
an ordinary data type are unsupported and rejected. Defaults, nil, literals,
and implicit copies cannot create inhabitants of a declared semantic type.
A Define is not itself a construction class.

Only the semantic type's **exact declaring package** may register a class
constructor as an introduction. Importing a public type, or being a descendant
package, does not grant rule-registration authority. Record constructors cannot
cast into native `Int`, `Bool`, `Float`, or `String`, or an unrelated nominal
class/proposition. `numbers.Nat` above represents user-defined numbers; it has
no native arithmetic operations and is distinct from the shipped `sys.numbers.Nat`.
In its declaring package an unqualified declared `Nat` denotes that declaration.
There is no native Nat namespace. For arithmetic import `sys.numbers` and use
its ordinary Nod `Numbers` helpers; see [library Nat and cases](./nod.md#library-natural-numbers-and-checked-cases).
General checked `match` temporarily refines a new case binding, not the original
type-only subject. It rejects proofs and is not an induction principle.

A constructor's result type is mandatory:
`constructor func X(...) X@Y { ... }`, or a named
`constructor func X.name(...) X@Y { ... }`. Its actual class must be X; `@@Y`
and a different claimed layout are rejected. An ordinary nominal record's
result `X` remains shorthand for its own record view. All constructors of one
class share **one result-type contract**. Fixed targets compare under semantic
normalization and transparent aliases; different arguments and implementations
are allowed, but different semantic targets require separate construction classes.
Schema-directed result binders compare through their checked field mappings,
not by zipping parameter lists or comparing source spelling.
There is at most one unnamed constructor, and it may coexist with named ones.

Every field must be initialized exactly as required, in declaration order,
before branching, whole-object escape, or `return this`. Body completion can
return a completed instance; it never supplies an omitted result type.
Constructor-controlled classes have no literal/default/nil/implicit-Copy bypass.
Uncontrolled ordinary records retain managed aliases, defaults, typed nil,
and shallow Copy. Const fields cannot be mutated through another alias.

## Transparent aliases and universes

```text
package main {
import sys.numbers;
class Box:Sort(2) {
    const @@Type a;
    TypeAlias Value=a;
    const @@Value value;
}
constructor func Box(@@Type a,@@Value value) Box@Box {
    this.a=a;
    this.value=value;
}
const Box@Box box=Box(Nat,Numbers.fromInt(3));
box.Value another=Numbers.fromInt(4);
}
```

`TypeAlias B = a -> Prop;` is the canonical spelling. The former `TypeDef`
source spelling is rejected, not translated. Aliases have no nominal identity
and **no storage**: no constructor assignment, record initializer, default,
const-field slot, or runtime member exists for an alias. `const TypeAlias` and
assignment-shaped alias definitions are rejected.

Class and local aliases depend only on earlier declarations. Package aliases
are also supported, with cycle checking. Private aliases remain private even
when their transparent bodies use public types. Public aliases, public fields,
and public signatures must not hide private type/alias/dependent-field sources
by normalization. A specialized instance alias requires a const owner and
stable const fields throughout its dependency path. A const binding fixes the
object reference, not unrelated mutable fields.

`Prop=Sort(0)`, `Type=Sort(1)`, and `Sort(n):Sort(n+1)`.
An unannotated record class lives in Type. Storing a type in Type therefore
requires a class in at least Sort(2). Data layouts cannot exceed the universe
of the semantic type they introduce. Impredicative arrows into Prop have
universe zero; other arrows use the maximum domain/codomain universe.
`SortU` remains a bounded-checking marker, not a first-class universe of all
universes. A Define cannot claim SortU.

Recursive data payloads such as `@@numbers.Nat previous` are supported with
explicit initialization, not implicit cycles or default inhabitants.
Recursive proof/evidence introduction payloads are conservatively rejected:
general positivity, induction, eliminators, and recursive proof totality
are not implemented.

## Generated statements and opaque evidence

```text
package logic {
    import sys.numbers;
    public Define Truth:Prop;
    public class TruthBuilder {}
    public constructor func TruthBuilder() TruthBuilder@Truth {}
    public class Functions {}
    public static func Functions.always(Nat n) Prop { return Truth; }
    public class AnyBuilder:Sort(2) {
        public const @@Type a;
        public TypeAlias B=a->Prop;
        public const @@B b;
    }
    public constructor func AnyBuilder(@@Type a,@@B b) AnyBuilder@Prop {
        this.a=a;
        this.b=b;
    }
    public const AnyBuilder@Prop P=AnyBuilder(Nat,Functions.always);
    public class Evidence {
        public TypeAlias H=((x:P.a)->P.b(x));
        const @@H h;
    }
    public constructor func Evidence(@@H h) Evidence@P { this.h=h; }
    public static func H Evidence.prove { return TruthBuilder(); }
    public const Evidence@P proof=Evidence(Evidence.prove);
}
```

`AnyBuilder@Prop` produces an immutable semantic proposition P, **not a proof
of P** and not an ordinary AnyBuilder record inhabitant. P itself has semantic
type Prop and known metadata layout AnyBuilder. Its const public metadata
supports `P.a`, `P.b(x)`, and the specialized **type alias** `P.B`. B is not a
stored/callable predicate; call b instead. Erasing P to `@@Prop` removes those
projection rights. Generated fields require statically established information;
unresolved runtime inputs and type-level effects are explicitly unsupported.
Equivalent named predicates may describe equal propositions without physical
Node reuse.

`Evidence@P` introduces an opaque proof of that particular proposition after
checking its fields against H. The rule must be in the generator's declaring
package. Proof payloads remain opaque even if fields or aliases are public;
neither a known proof layout nor type-only erasure permits unrestricted
proof-data extraction. A generated proposition with a false predicate can be
declared without evidence, but cannot gain evidence from nil, defaults,
wrong functions, or a proof for a different witness.

For genuinely dependent existential evidence, use a known-layout witness domain:

```text
package main {
class Packed { const @@Prop p; const @@p h; }
constructor func Packed(p,h) Packed@Packed { this.p=p;this.h=h; }
static func Functions.project(Packed@Packed x) Prop { return x.p; }
const ExistsBuilder@Prop Some=ExistsBuilder(Packed@Packed,Functions.project);
class SomeEvidence {
    const Some.a witness;
    TypeAlias H=Some.b(witness);
    const @@H h;
}
constructor func SomeEvidence(Some.a witness,@@H h) SomeEvidence@Some {
    this.witness=witness;
    this.h=h;
}
}
```

## Named families with separate case layouts

[named_family_example.nod](./named_family_example.nod) combines a Nat-like
data family with a parameterized universal proposition. This syntax gives
each construction case its own fields:

```text
public class Nat@Type {
    public zero: {},
    public succ: {
        public Nat previous;
        func succ(Nat current) {this.previous=current;}
    }
}
Nat n=Nat.zero();
Nat.succ@Nat one=Nat.succ(n);
```

`Nat` is the semantic type; `Nat.zero` and `Nat.succ` identify distinct
construction layouts. `Nat.zero()` and `Nat.succ(n)` construct values.
The zero case has no fields; only succ has `previous`. An ordinary `Nat`
view does not expose that field. Use the `Nat.succ@Nat` view or an exhaustive
data `match` to establish the case before projecting:

```text
match n {
    case Nat.zero z {print("zero");}
    case Nat.succ s {print(s.previous);}
}
```

The class header must specify `@Type` or `@Prop`. Case blocks are separated
by commas; a trailing comma is allowed. Each nonempty case needs exactly
one `func` with the case's name. Its result is inferred to be its own layout
at the selected semantic family. An explicit result, when written, must
preserve that family. An empty `{}` case supplies a nullary constructor;
this is not a default value for variables. `Nat n;` is rejected until
the language has an explicit, checked uninitialized-storage model. Use
`Nat n=Nat.zero();`. Direct record literals and nil do not bypass cases.

The optional reserved `cls` block declares immutable family parameters and
one formation function. With no `cls`, there is one parameterless semantic
family: no artificial `Nat.cls()` call or runtime family object is needed.
With `cls`, family selection remains explicit:

```text
class AnyBuilder@Prop {
    cls: {
        public const @@Type a;
        public TypeAlias B=a->Prop;
        public const B b;
        func cls(a,b) {class.a=a;class.b=b;}
    },
    evidence: {
        TypeAlias H=((x:class.a)->class.b(x));
        const @@H h;
        func evidence(@@H h) {this.h=h;}
    }
}
// A, B and h stand for separately checked definitions:
const AnyBuilder@Prop P=AnyBuilder.cls(A,B);
P proof=P.evidence(h);
print(AnyBuilder.cls(A,B).evidence(h));
```

`class` denotes the selected immutable family metadata; `this` denotes the
new case instance. Different cases need not share payload fields or aliases.
There is no shared `AnyBuilder@P` payload view in this named-case form.
Use semantic `P`, or `AnyBuilder.evidence@P` / `P.evidence@P` when a known
case is required. A view or match branch qualified by another selected
receiver cannot silently substitute different family parameters.
`AnyBuilder.evidence(h)` is rejected; it does not infer a missing `cls`
receiver. Metadata names cannot shadow case names or `cls`.

Cases and their constructors are package-visible by default, as in other
Nod declarations. Mark the case `public caseName: {...}` to export both its
nullary/explicit constructor, or mark its function public. The enclosing
family must also be public. Fields and aliases retain their own visibility;
public signatures cannot expose private signature dependencies. A public
family alone does not grant access to private construction rules.

All existing initialization order, authority, universe and proof checks
apply. Prop instances remain opaque and cannot be matched to extract data;
proof constructors cannot loop or perform runtime effects. This introduces
an inductive-like declaration organization, not Lean's induction kernel,
structural equality or a positivity/consistency theorem.

The parser normalizes each case to a distinct checked layout. Source case
blocks remain linked into the executed graph. Reports use readable names
such as `Nat.succ` and include a `families` array listing each case's payload
separately; compiler receiver metadata is not listed as a user payload field.
Independent Language X still explicitly rejects these unported family
forms without emitting partial X or invoking Nod as a fallback.

## Owned family class and instance contexts

The earlier two-bracket syntax below remains supported for a family whose
constructors all share one instance layout. Prefer named case blocks above
when constructors need different payloads.

[family_example.nod](./family_example.nod) is a complete executable example
of a family declaration that owns both formation and introduction:

```text
class AnyBuilder {
    [
        public const @@Type a;
        public TypeAlias B=a->Prop;
        public const B b;
        func AnyBuilder(a,b) AnyBuilder@Prop {
            class.a=a;
            class.b=b;
        }
    ][
        TypeAlias H=((x:class.a)->class.b(x));
        const @@H h;
        func constructor Evidance(@@H h) AnyBuilder@class {
            this.h=h;
        }
    ]
}
```

The first bracketed section contains immutable family metadata and exactly
one formation function, whose name must match the class and whose explicit
result must be `ClassName@Prop` or `ClassName@Type`. In its body, `class.a`
initializes metadata just as a checked schema constructor does. Formation
cannot print, loop, mutate external state, or bypass complete field
initialization. Metadata field dependencies retain their existing declaration
and initialization order. Its specification universe defaults to `Sort(2)`;
an explicit class sort can increase that bound when needed.

The second section contains instance payload fields, dependent aliases and
one or more named `func constructor` declarations. Here `class` means the
selected immutable family description, while `this` means the new instance.
An introduction must explicitly return `ClassName@class`: it cannot switch
to a different family or replace the selected parameters.

These are the two supported receiver forms:

```text
const AnyBuilder@Prop P=AnyBuilder(A,B);
AnyBuilder@P first=P.Evidance(h);
print(AnyBuilder(A,B).Evidance(h));
```

The second call forms the family inline rather than naming it. Both calls
check `h` against the contract specialized with that receiver's metadata.
`AnyBuilder.Evidance(h)` is rejected: no family receiver is inferred or
automatically constructed from the evidence argument. `A`, `B` and `h` in
this fragment stand for separately checked definitions; the complete example
provides them.

`@Type` also supports data families:

```text
class Cell {
    [public const @@Type a;
     func Cell(a) Cell@Type {class.a=a;}
    ][class.a value;
      func constructor make(value) Cell@class {this.value=value;}
    ]
}
const Cell@Type C=Cell(Int);
Cell@C cell=C.make(3);
cell.value=4;
```

As elsewhere, fields are package-visible by default; `public` fields and
constructors can be exported from a public family. Public signatures still
require public aliases and metadata dependencies. Prop instances remain
opaque, their constructors/payload callbacks must pass the existing totality
and effect audit, and their fields cannot be extracted as unrestricted data.
Type instances retain ordinary field mutability rules.

Implementation: parser normalization emits a checked schema layout plus
a compiler-private instance layout, with an immutable family receiver
parameter. The internal `__family` prefix is reserved and cannot be used as
a source handle. The receiver is family metadata, not an ordinary payload
field contributing an extra universe level to an instance. Both layouts and
their association are reported in the playground as `familyInstanceLayout`
and `familySchema`; source `ClassName@P` selects the instance layout, while
`ClassName@Prop` / `ClassName@Type` selects the metadata layout. This is not
Lean's kernel, nor a new guarantee of consistency for arbitrary introduction
rules.

Old class and external constructor syntax remains supported, including
the following proposition-parameterized introduction. Original Nod runs
owned families; independent Language X translation rejects them explicitly
until its family semantics are ported. It never silently invokes Nod.

## A proposition-parameterized introduction

```text
package logic {
class AnyEvidence {
    const AnyBuilder@Prop p;
    TypeAlias H=((x:p.a)->p.b(x));
    const @@H h;
}
constructor func AnyEvidence(AnyBuilder@Prop p,@@H h) AnyEvidence@p {
    this.p=p;
    this.h=h;
}
}
```

This fragment uses the AnyBuilder generator above. The complete executable
[any_evidence_example.nod](./any_evidence_example.nod) supplies its generator,
two distinct propositions, and named complete-contract proof implementations.
Its output is `<proof AnyBuilder(a=Int, b=truth)>` followed by
`<proof AnyBuilder(a=Bool, b=another)>`.

Constructor parameters are checked and bound **before** elaborating the result.
The `p` field mapping specializes H, including when p's parameter annotation is
an explicit layout pair. The required order is p before h, both in the signature
and field initialization. Calls substitute the actual proposition into the
signature and runtime object's semantic type while retaining AnyEvidence layout.
Only an established, immutable, known generator layout can supply this result
parameter. A broad Prop/Sort parameter, mutable metadata, an arbitrary record
cast, or an unstable runtime proposition cannot do so. Rule-registration
authority belongs to the **generator schema's package**, not the package of a
local alias for P. Proof opacity, constructor completeness, and total,
acyclic, effect-free proof checks continue to apply.

`AnyEvidence@p` and an alternative constructor returning `AnyEvidence@q`
share a contract when p/q map to the same checked schema field. Extra irrelevant
parameters do not change it. A class cannot mix fixed P1/P2 result contracts
when those propositions differ. `classes[].resultContract` reports the common
**semantic** result template; `functions[].returns` retains its actual layout.
This exception is constructor/schema-directed; ordinary function interfaces
remain non-dependent.

ExistsBuilder has the same a/B/b schema pattern as AnyBuilder.
`Some.a` above includes Packed's known layout. Replacing the domain with
`@@Packed` makes `x.p` inaccessible; runtime payloads never restore that knowledge.
The later H is specialized with the actual earlier witness. A constant Truth
proof is not a substitute for an arbitrary witness's proposition.
If exporting a named witness-dependent alias/constructor, declare its signature
dependencies public too; proof projections are still opaque.

These are **declared introduction/formation rules**, not proven mathematical
theorems or a claim of soundness for arbitrary Define rules. The independent
[Lean reference](./theory_reference.lean) models particular natural-number
layouts and Choice/Any/Exists introductions; Nod does not invoke Lean.

## Named functions, totality, and checks

Every function has a class owner. Ordinary `static func Owner.name(params) T`
and instance functions have non-dependent interfaces. Formal type annotations
are simple/qualified types, numeric Sorts, or explicit layout/type-only views;
use TypeAlias for complex arrow contracts. Ordinary functions may omit a
result for a procedure, but constructors may not. There is no source Void,
anonymous `fun`, `axiom`, `def`, native Pi syntax, or scalar-proof fallback.

`static func H Owner.prove { ... }` implements a class TypeAlias containing
the **complete** function contract, with distinct named binders on every arrow.
Those binders provide parameters; no parenthesized parameter list is repeated.
Named partial applications retain explicit captures and specialize dependent
codomains. Pure type-producing named functions require a single return.
Function views can safely forget result layouts and narrow a caller's allowed
input domain, but cannot promise to accept type-only inputs when the implementation
requires a specific layout. Ordinary methods remain nominal-record methods;
use class-owned static functions with explicit refined parameters for semantic
construction layouts whose semantic type differs from the class.

Proof-producing implementations and their scalar helpers are audited for
recursion, loops, printing, unstable state, mutation, partial arithmetic,
and callbacks. Unknown scalar callbacks cannot determine proofs. Initialization
of the current constructor's fields is the only permitted construction mutation.
Budget exhaustion is an error, never evidence.

`check T;`, `check value;`, and named alias checks use the same checker without
executing source effects. Source nodes retain `semanticType`, `layout`, and
`typeOnly` annotations. API `variableViews` describes declared static views;
object-table `semanticType`/`layout` describes actual runtime payloads, with
opaque proofs' fields omitted. `semanticTypes` lists owned registered builders.
Generated statements separately report their schema layout and evidence rules.

Complete examples: [layout_example.nod](./layout_example.nod),
[proposition_example.nod](./proposition_example.nod),
[dependent_example.nod](./dependent_example.nod), and
[theory_example.nod](./theory_example.nod).
