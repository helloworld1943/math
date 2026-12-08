# Nod: descriptions, static checking, and managed execution

Nod uses the [Node foundation](../node/readme.md). Every token occurrence and
grammar reduction constructs a fresh description node. **There are no
tokenizer/composer reuse modes or mandatory same-type node identities.**
Type equality is a semantic judgment, not a comparison of allocated IDs.

The [dependent-class extension](./dependent_classes.md) adds ordered colon
fields and parameters, arrow types, const, sort annotations, and explicitly
checked constructors. [dependent_example.nod](./dependent_example.nod) is a
complete example. There is no native Pi keyword; dependent field contracts
use `(x:A) -> B(x)`.
The same guide covers explicit `AnyBuilder@Prop` generators and evidence specifications
targeting their results. [proposition_example.nod](./proposition_example.nod)
shows named `cls` formation and `evidence` cases for All/Exists propositions,
including a witness whose evidence depends on its own proposition.
The [layout example](./layout_example.nod) distinguishes fresh semantic types
from per-constructor payloads using `X@Y`, type-only `@@Y`, and `Define`.
The [legacy owned family example](./family_example.nod) groups family metadata and
instance payloads into two `[...]` sections inside one class. It supports
explicit named `P.Evidance(h)` and inline `AnyBuilder(A,B).Evidance(h)`
receivers; it does not infer a missing family object. See
[owned family contexts](./dependent_classes.md#owned-family-class-and-instance-contexts)
for formation, ownership, universe and proof-safety rules.
The [named-case example](./named_family_example.nod) adds `class F@Type`
or `class F@Prop` with an optional `cls: {...}` context and separate
`caseName: {...}` payloads. Parameterless families need no formation object:
`Nat.zero()` and `Nat.succ(n)` construct their different cases. See
[named family layouts](./dependent_classes.md#named-families-with-separate-case-layouts).

## Run

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r nod/requirements.txt
.venv/bin/python -m nod.server --port 8769
```

Open `http://127.0.0.1:8769/`. The [playground](./playground.html) automatically
checks and executes edits. Its virtual project explorer displays files and
collapsible folders beside the selected-file editor. Add, rename, move, and
delete files or folders using the explorer controls. `main.nod` is the fixed
entry file; Build & run submits every source file, not just the selected one.
Folder paths such as `lib/helpers.nod` are virtual names and do not determine
package membership or grant filesystem access. Package names still come from
the source declarations. Invalid paths and file/folder collisions are rejected.

Projects are saved in this browser's local storage. Storage failures are
displayed explicitly; export a project JSON to keep a portable copy.
Import project restores that format, and replacing edited files requires
confirmation. Loading a package example creates a multi-file project directly,
without a JSON source editor. Package and file selectors inspect merged and
original accepted source graphs. Editing any file invalidates the complete
project result; a rejected build retains the previous accepted graph/output.
The toolbar separates **Current examples**, **Installed library examples**,
and a collapsed **Legacy syntax / comparison examples** section. Active
family/construction samples use named cases and explicit `cls` receivers.
Ordinary record/interface samples and the installed Nat/order library keep
their supported APIs; no inheritance is required. The two-bracket family and
separate AnyEvidence layout are preserved only as legacy comparison examples.
Opening the HTML directly with `file://` does not run the Python backend.
The **Dependent family values** button loads a complete family/const
example. Class specifications and graph-node annotations show sorts,
const fields, and constructors.
The **All / Exists evidence** button shows the generator's Prop result,
immutable proposition metadata, and the evidence specification's target
separately from opaque runtime proof objects.
The **Family layouts / views** button loads the numbers/Choice example.
The inspector and object table display semantic types and layouts separately;
`variableViews` records static knowledge rather than inferring it from runtime objects.
Runtime functions now require explicit class ownership; static helpers use
`static func Owner.name(...) ReturnType`. The dependent example constructs an
Identity class with a typed apply field and a named complete-contract implementation.

The [tokenizer](./tokenizer.html), [grammar explorer](./grammar.html), and
[type-theory explorer](./theory.html) remain separate stage views.

## Basic types and literals

```text
package main {
Int offset = -5;
Bool ready = true;
Float ratio = 1.5;
String message = "Hello, Nod!";
}
```

These standard runtime types are available without importing a package.
Their names are ordinary type-name descriptions, not unrelated syntax
productions. Lowercase scalar aliases are not accepted.

- Int is an arbitrary-precision signed integer.
- Bool is `true` or `false`, never implicitly interchangeable with numbers.
- Float is finite IEEE 754 binary64-style arithmetic via the Python runtime.
  Nonfinite literals/results and division by zero are explicit errors.
- String is immutable Unicode text, with empty-string defaults and value
  equality. Double-quoted literals support JSON escapes: `\"`, `\\`, `\/`,
  `\n`, `\r`, `\t`, `\b`, `\f`, and `\uXXXX`. Invalid escapes, raw control
  characters, and unpaired Unicode surrogates are explicit tokenizer errors.

Plain native scalar annotations are equivalent to type-only annotations:
`Int x` and `@@Int x` impose the same requirement. The same applies to Bool,
Float, and String, including parameter types, results, and aliases. Their
canonical display uses the simple name; exported views have `typeOnly:true`
and `layout:null`. This does not introduce native layout classes such as
`Int@Int`. Ordinary class names still carry their declared layout;
`@@ClassName` explicitly erases that knowledge.

```text
package main {
String text = "hello";
@@String alias = text;
print(text + " world");
print(alias == text);
}
```

Strings support `+` concatenation and `==`/`!=` equality, but not numeric
arithmetic, ordering, implicit numeric/text conversion, or Boolean truthiness.
They can be stored in fields, passed to named functions, and used as const
metadata. Copies retain immutable string values; replacing a copied field
does not change the original. Print outputs decoded text; exported token bytes
retain the original literal spelling, and the object table preserves strings
as JSON strings. See [the String example](./string_example.nod) or select
**Native String** in the playground.

An integer literal is interpreted at the expected numeric type. Unconstrained
integer expressions default to Int. Decimal/exponent literals have Float type.
Conversion of already typed values is explicit: `Int(f)`, `Float(i)`.
Int conversion from Float truncates toward zero. Float conversion can lose
precision. No implicit mixed Int/Float arithmetic. Numeric division on integers truncates toward zero;
remainder satisfies `a = (a / b) * b + a % b`.

The mathematical types have no fixed bit width. The playground still imposes
resource budgets; exhaustion is an error, never wraparound. A budget is not a
new type. Float is approximate arithmetic, not a mathematical real-number type.

## Library natural numbers and checked cases

`Nat` is **not** a native scalar or a magic global name. Deliberately importing
`sys.numbers` loads [ordinary checked Nod source](./lib/sys/numbers.nod) from
the repository's allowlisted standard provider. It defines public `Nat:Type`,
`NatZero@Nat`, and `NatSuccessor@Nat` with a public const `@@Nat previous`
payload. Zero and successor objects are the entire representation: no hidden
Int wrapper, Python Nat arithmetic, literal coercion, or operator dispatch.
Int, Bool, Float, and String remain primitive.

```text
package main {
import sys.numbers;
const NatZero@Nat zero=NatZero();
const @@Nat three=Numbers.fromInt(3);
print(Numbers.toInt(Numbers.add(three,NatSuccessor(zero)))); // 4
match three {
    case NatZero z { print(0); }
    case NatSuccessor s { print(Numbers.toInt(s.previous)); } // 2
}
require(Numbers.ge(three,zero));
}
```

All helpers are public static functions on `sys.numbers.Numbers`:
`zero()`, `successor(n)`, `fromInt(Int)`, `toInt(n)`, `isZero(n)`,
`add(a,b)`, saturating `sub(a,b)`, `mul(a,b)`, `div(a,b)`, `mod(a,b)`,
`compare(a,b)` (Int -1/0/1), `equal(a,b)`, `lt`, `le`, `gt`, `ge` (Bool).
Natural-valued arithmetic/conversion returns `@@Nat`; zero/successor preserve
their specific layout. These algorithms traverse predecessor objects in Nod.
`fromInt` rejects negatives; div/mod reject a zero divisor. All use the general
`require(Bool);` statement, which evaluates once and raises runtime
`Requirement failed` on false. It is forbidden in proof-producing code and
never executed in formal checking. It is not an axiom or a proof constructor.
No Float-to-Nat conversion is supplied. Native `0` is Int, `Nat(3)` is not a
conversion, and `+`, `-`, `*`, `/`, `%`, comparisons are not Nat operators.
Ordinary `==` still compares object identity; use `Numbers.equal` numerically.

`match subject { case Layout binding { ... } ... }` is a **general data**
operation, also applicable to custom semantic/layout types. Subjects are paths,
calls, members, or parenthesized arbitrary expressions and evaluate exactly
once. Each case gives its own const local binding the view `Layout@Semantic`.
It does not narrow the original binding or expose fields beyond existing
visibility/const rules. Cases must name visible registered construction layouts,
without duplicates, and exhaust the final checked world's entire builder set,
even when the subject initially has a known layout. No default branch hides
unknown layouts. All branches must return to establish guaranteed function
return coverage. Adding another local builder makes old matches nonexhaustive.
Proof values cannot be matched, and Prop payloads remain opaque: this is not
induction, a proof recursor, or a totality/soundness claim.

Exact imports and package visibility apply, including qualified
`sys.numbers.Numbers.add`. Imports are not transitive. User source cannot own or
override `sys.numbers` or its descendants; no arbitrary filesystem path is
loaded and each standard file must declare its exact allowlisted module.
Each request constructs a fresh checked world. Standard source graphs appear in
`packageGraphs["sys.numbers"]`; `semanticTypes` lists the ordinary Nat builders.
The [Nat / cases example](./nat_example.nod) prints
`5, 0, 6, 1, 1, true, true, 2`. Existing runtime budgets are unchanged:
Peano storage/traversal costs real objects and steps; large conversions fail
explicitly rather than being optimized to native integers.

## Classes, aliases, and fields

```text
package main {
class Point {
    Int x;
    Int y;
}

Point p = Point{x:1, y:2};
Point q = p;
q.x = 9; // p.x is now 9
q = Point{x:3, y:4}; // rebinds q, not p
}
```

A class declaration introduces a nominal type. Two separately named classes
remain distinct even with identical fields. Supplied class fields must be
unique and type-compatible; omitted fields receive their type's default value.
Runtime instances have object
identity, independent of immutable syntax nodes.

### Default initialization and nil

```text
package main {
Bool flag;    // false
Int offset;   // 0
Float ratio;  // 0.0
Point fresh;  // allocates a new Point with scalar defaults
Point a = nil; // the shared Point(nil) object
Point b = Point(nil); // explicitly names the same typed object
print(a == b); // true
print(fresh == nil); // false

Point p = Point{x:5}; // y defaults to 0
Point empty = Point{}; // a real object, with both fields zero
a.x = 7;
print(b.x); // 7: typed nil is shared and mutable
}
```

Uninitialized local/global class declarations allocate fresh usable objects.
Scalar fields use zero/false defaults. Each omitted class-valued field
references its own type's shared mutable nil object, rather than recursively
allocating a new object. Self/mutually recursive types therefore produce finite
object graphs with shared references or cycles.

For each nominal class type X there is one **X(nil) object per execution**.
It starts with scalar defaults and references the appropriate typed nil objects
for nested class fields. `X x=nil;` means `X x=X(nil);`. Nil is not a separate
untyped value, null pointer, or vacant Node byte payload.

Bare `nil` requires an expected class type from a declaration, assignment,
argument, return, field initializer, or comparison with a typed class.
`X(nil)` explicitly supplies that type. `print(nil)`, `nil==nil`, scalar nil
assignments, and nil conditions are rejected. `print(X(nil))` prints `X(nil)`.
Different nominal types have different nil objects and do not become compatible.

Typed nil objects support ordinary field access, mutation, and method calls
(including default/custom Copy). Mutating X(nil) affects every alias to it,
including default nested X fields on other objects. A newly allocated outer
object still receives scalar defaults, not the nil object's mutated scalar
values. Default Copy makes a fresh non-nil outer object with copied fields;
nested references remain shared. A user override can instead return `this`.

The object table represents typed nil as an object reference with `"nil":true`,
not JSON null. Nil's identity remains stable after mutation. The singleton is
execution-local: separate server requests do not share mutable state. This is
a runtime object rule only, not a reintroduction of tokenizer/composer interning.

Partial initialization does not bypass visibility: explicitly supplied private
fields remain inaccessible outside their package/descendants. Omitted private
fields may receive defaults, but callers still cannot read or write them.

Basic values have value semantics; classes have managed alias semantics.
Nested class fields are references to other objects. No raw pointer type,
address arithmetic, or manual lifetime API is exposed.

### Implicit Copy method, with an optional override

Ordinary classes without constructors or a Prop annotation have an implicit
accessible `Copy()` instance method:

```text
package main {
Point c = p.Copy();
}
```

The default creates a **new outer object**, copying its fields. Scalar fields
are independent; nested class fields retain their aliases. It does not
recursively clone them. There is no builtin free function `Copy(p)`.

A method declared in the class's package can replace that default:

```text
package main {
class Inner { Int value; }
class Outer { Inner child; }

func Inner.Copy() Inner {
    return Inner{value:this.value};
}

func Outer.Copy() Outer {
    return Outer{child:this.child.Copy()};
}
}
```

This example deliberately copies the child too. An override may choose other
behavior, including returning `this`. It must have no explicit parameters
and return its receiver's type. Normal method visibility applies: a private
override cannot be invoked by unrelated packages. Overrides are unique per
receiver and must be defined in the class's declaring package. The default
Copy method is not a hidden language-level pointer or a type mutation.
Constructor-controlled and Prop classes require an explicit checked Copy
method; they do not inherit a default field-based creation bypass.

## Class-owned functions and external instance methods

```text
package main {
class Math {}
static func Math.add(Int a, Int b) Int { return a + b; }

func Point.sum() Int {
    return this.x + this.y;
}

func Point.move(Int dx, Int dy) Point {
    this.x = this.x + dx;
    this.y = this.y + dy;
    return this;
}

print(p.sum());
p.move(1, 2);
}
```

Class bodies contain ordered fields and checked `TypeAlias` aliases; function
implementations are declared outside their explicit class owner.
`this` is an implicit parameter of the receiver type. It cannot be rebound,
but its fields may be changed. Methods can only be declared in the package
that declares their receiver type. Static functions also require a declared
class owner in that package, but have no `this` and are called as
`Math.add(1,2)`. A static function can itself be passed as a function value.
Standalone func declarations are rejected; no implicit owner is invented.
Ordinary functions put the result type after their parameters:
`func Owner.name(parameters) ReturnType { ... }`. Result-first declarations
are not accepted as an alternate form.
Colon-style `x:Int` and unnamed `Int` parameters are also supported.
Ordinary functions may omit their result type to declare a procedure with
no useful return value: `static func Math.show(Int n){print(n);}`.
Value-producing functions explicitly declare their trailing result.
There is no source `Void` type; procedure exports carry `returns:null` and
`procedure:true`, and graph annotations display `no-result`.
Function values can be supplied to parameters or stored in fields, but only
named implementations are source syntax. `TypeAlias Unary=Int->Int;` supplies
a checked type name for an ordinary function parameter; inline complex
parameter annotations are rejected. A complete dependent contract such as
`TypeAlias H=((x:Packed)->x.p);` is implemented by
`static func H Owner.prove { return x.h; }`, without a parameter list.
Its named arrow binders declare parameters and specialize the result type.
H describes the complete function contract, not only its result; this
distinct contract implementation form does not repeat a parameter list.
There is no anonymous source implementation or native Pi keyword.
Ordinary function/method signatures cannot depend on other parameters or
on this's field values: accept and return a named class containing those
relationships. A fixed Type-returning function may still compute a type value
without having an argument-dependent result type. Constructor `A a` uses schema field A's declared type, not its unknown value.
`B b` uses a class TypeAlias specialized by earlier schema bindings, mapping
A to a. Aliases have no runtime/default/const storage and cannot be assigned
through `this`. This ordered schema exception does not apply to ordinary funcs.
See [ordered contracts](./dependent_classes.md) for complete examples.

Functions and methods are registered before checking bodies, allowing forward
calls and ordinary recursion. Runtime globals of their package/ancestors are
accessible under visibility rules. Package initializers include transitive
lexical reads through named function/method/constructor bodies and types;
true variable-initialization cycles are rejected before execution. Parameters
and locals have lexical scope; block locals may shadow outer
names. Every function must return a compatible value on every structurally
reachable path. Loops do not by themselves prove a guaranteed return.
Procedures and constructors can complete without an explicit return;
ordinary constructors return their fully initialized this instance.
`constructor func X(...) X` declares an unnamed constructor called as `X(...)`;
`constructor func X.name(...) X` declares a named constructor called as
`X.name(...)`. Constructor result types are mandatory: use `X@Y` for layout X
and semantic type Y, `X@Prop` for a proposition generator, or `X@P` for evidence.
All constructors of a class share one normalized semantic result contract.
`AnyEvidence@p` is permitted for a checked, immutable generator-schema parameter:
parameters bind before the result is elaborated, and each call substitutes its
actual proposition. Alpha-renamed schema binders describe the same contract;
different fixed semantic targets do not. `classes[].resultContract` exposes
the common semantic template, without comparing irrelevant constructor parameters.
An ordinary nominal record result `X` retains its own record shorthand. Body completion may still
implicitly return complete `this`; an implicit result **type** is never allowed.
It can coexist with named constructors, but only one unnamed constructor is
permitted. Its presence does not restore default/literal/nil creation or
implicit Copy for controlled classes.
An explicit Prop generator returns an immutable proposition description;
an evidence specification's constructor returns its named target proposition's
proof, not a separate nominal evidence-specification type.
Constructors cannot claim another class layout or erase their actual layout with
`@@Y`. Rules for a fresh `Define T:Type`, `Define P:Prop`, or `Define T:Sort(n)`
belong only to that semantic type's exact declaring package. Define introduces
neither a type alias nor an inhabitant. Native types cannot receive record-cast
builders. See [semantic views and rules](./dependent_classes.md).

## Structural abstract classes

```text
package main {
class abstract Display {func text() String;func set(Int value);}
class Box {Int value;}
func Box.text() String {return "box";}
func Box.set(Int differentlyNamed) {this.value=differentlyNamed;}
Box box=Box{value:1};
Display view=box;
view.set(9);
print(view.text());print(box.value);print(box==view);
}
```

An abstract body contains checked TypeAlias declarations and required instance
method signatures, optionally public. A missing result type means a procedure.
There is no inheritance or `implements` list: assignments, arguments, returns,
annotations, and stored fields use the same structural compatibility check.
Parameter names do not matter; actual parameter/result types use the existing
contravariant/covariant fits rules. Recursive method contracts are checked with
cycle-safe structural comparisons.

`Display` and `@@Display` expose only their required methods, never concrete
fields or unlisted methods. Runtime dispatch evaluates the receiver once, before
arguments, and invokes the concrete object's checked instance method. No wrapper
or copy is introduced; aliases, mutations, and identity equality survive views.
Public requirements need public implementations, even if the initial assignment
occurs within the implementation package. Private aliases cannot leak through
public signatures. Static functions and implicit Copy do not satisfy requirements.

Abstract classes cannot be constructed, defaulted, nil-initialized, or used in
`@` layout claims. Empty contracts accept ordinary objects, not native scalars,
propositions, or opaque proofs. Abstract dispatch is not a proof-establishment
shortcut. Initializer calls through an abstract view are conservatively rejected
when lexical dependencies cannot be established; use a sequential assignment.
Nonempty method views require the concrete class's own semantic type: a construction
layout `L@T` does not turn methods checked for nominal L into methods of T.
See [abstract_example.nod](./abstract_example.nod).

## Packages and visibility

```text
package geometry {
public class Point { Int x; Int y; }
public class Functions {}
static func Functions.helper() Int { return 42; } // private
public func Point.sum() Int { return this.x + this.y; }
}
```

```text
package geometry.tools {
public class Functions {}
public static func Functions.label() Int {
    return geometry.Functions.helper(); // parent-private access
}
}
```

```text
package app {
import geometry;
import geometry.tools;
}
```

**All code is inside package blocks.** Different packages may share one file;
repeated non-main blocks merge across files. Imports occur at the beginning
of each block. Blocks are flat namespaces, not lexically nested declarations:
use `package parent.child` for a child. Historical package headers and unwrapped
statements are rejected. Import semicolons are optional; ordinary declarations
and fields require them. Execution requires exactly one `package main` block,
in the entry source, never in an additional source file. Empty execution input
is an error; `package main {}` is a valid empty program. Library-only source
sets are accepted by parsing and formal/check-only checking.
Packages are exact dot-separated namespaces, not textual prefix matches.

- All declarations and fields are private by default.
- Private names/fields are visible in their package and descendant packages.
- Child packages automatically see ancestor declarations, including private ones.
- Parents and siblings have no automatic access to child/sibling declarations.
- An unrelated package must import the exact declaring package and can use
  only its public declarations.
- Importing `geometry` does not import `geometry.tools`, or vice versa.
- Imported names are not automatically re-exported. Qualified spelling does
  not bypass an import or privacy requirement.
- Conflicting unqualified imported names are an error; use their full names.
- Imported and ancestor packages initialize once before their importers.
  Missing imports, duplicate declarations in merged packages, package import
  cycles, and variable initialization cycles are errors.

A public class does **not** make its constructors, fields, or aliases public. A public method can use
its private fields internally. Every parameter, return, receiver, and static-owner type in
a public function signature must be public. Implementation-local helper types
can remain private. Function-type signatures recursively check domains and codomains. Retained
dependent signature paths cannot expose private fields or declarations.

### Supplying multiple source files

`run_source(entry, sources)` and `POST /api/run` accept:

```json
{
  "source": "package main { import math; print(math.answer); }",
  "sources": {
    "part1.nod": "package math { public Int answer=base+1; }",
    "part2.nod": "package math { Int base=41; }"
  }
}
```

Keys are relative virtual filenames such as `lib/part1.nod`, not package names
or host filesystem paths. Empty segments, `.`/`..`, absolute paths, backslashes,
colons, control characters, and names over 255 characters are rejected.
Reserved `main.nod` identifies the entry source. A file may contain several blocks.
Only explicitly supplied sources and the standard.source allowlist are loaded.
The old `packages` request key is rejected rather than translated.

Definitions are registered before checking references. All files type-check,
but runtime effects execute only in main's import/ancestor dependency closure;
unimported packages have no effects. Within a package, all variables initialize
before its ordinary statements. Choose the earliest declaration whose variable
dependencies are ready, including lexical references through named bodies and
types. Function recursion is not an initialization cycle. Source order is entry
`main.nod` first, then additional filenames lexically, then block/source position.
An uninitialized variable with no initializer has its normal default and can
be ready immediately. Unknown callback dependencies are explicit errors, not
an arbitrary execution order.

Print, assignment, require, match, if, and while remain sequential statements;
they are **not** topologically sorted. Use an explicit assignment when a value
must be obtained after a mutation, such as `Point copied; ... copied=p.Copy();`.
Imported packages finish both variable and sequential initialization before
their importer begins. [package_dependency_example.json](./package_dependency_example.json)
initializes `chain.b,c,q,g,z` across two files, then prints `merged`, `5`, and two
proofs of two selected AnyBuilder families. Its evidence source files separate
named family declarations from the proof-helper implementations while retaining
one merged package.

Results include `packageGraphs` (merged scopes), `fileGraphs` (original files),
and `sourceGraph` (the composite source set), with fresh collision-free node IDs,
bound backward-only slots, and `file`/`package` provenance. `initializationOrder`
lists checked variable plans; `executionOrder` lists actual initialized variables
and sequential statements in executed packages. Entries contain
`file`, `package`, `node`, `name`, `phase`, `line`, and `column`.
Cycle diagnostics show declarations and filenames; errors publish no partial
graph or output. Runtime variables and the object table retain their usual shape.
Aliased variables/fields refer to the same object-table ID.
Integers outside JavaScript's exact range are exported as decimal strings
so the browser does not round their values; very large ones use an explicit
bit-count display. Their language type remains Int.

## Description and checking stages

1. The tokenizer reads characters and stores raw UTF-8 bytes in token nodes.
2. Lark's LALR grammar actions construct category nodes directly.
3. Semantic checking resolves packages, types, fields, functions, and methods.
4. The runtime interprets checked descriptions with separate variable frames
   and class objects.

Grammar wrappers are explicit: no leading `?` inlining. The final Program
reaches both syntax and TokenSequence. All Node output slots are bound.
Logical children use real output slots; repeated targets, where needed, use
one physical link with an explicit logical-slot map. No interning chooses
whether two different occurrences must be the same node.

Bindings and inferred types are exported checker metadata, not extra
backward-only syntax edges. Cross-package bindings are resolved by semantic
declarations. Source units are recomposed into one fresh-ID graph before merging;
colliding file-local node identities are never spliced together.

The stage explorers show rules projected from actual Lark definitions.
Rule-definition category symbols can be shared as visualization metadata;
that is not a tokenizer/composer reuse mode or a type-identity restriction.
Tokenizer-only inspection does not require grammar validity; grammar-only
inspection does not run typing or runtime.

## Formal named specification checking

[theory.md](./theory.md) describes the formal view of the same runtime
specification checker. `run_source(source, check_only=True)` and `/api/theory`
check named classes, Define types, TypeAlias aliases, layout views, and their implementations without executing
source effects. A source `check` command also selects check-only behavior.
The theory page accepts the same optional filename-keyed sources. Main is not
required for check-only library files, and no runtime effects execute.

The source graph retains fresh occurrence descriptions. The formal graph encodes
verified named judgments and transparent alias definitions. Alpha-equivalent or
computed-equal types may have distinct IDs; semantic Pi/static-lambda
normalization supports named implementations and explicit partial captures.
There is no source `fun`, `axiom`, or `def` syntax, and no unknown-name assumption
fallback. Canonical scalar types remain the same primitive-backed runtime types.
Reusable dependent functions are typed class fields established by constructors.
Checking descriptions in Prop does not construct evidence or introduce eliminators.

## Errors, bounds, and tests

All packages are parsed and type-checked before any execution. Every request
is private; no graph or buffered output is returned unless it succeeds.
The editor preserves and explicitly labels the previous successful result
after a rejected edit.

Playground budgets: 32000 characters per source, 32 additional files,
128000 aggregate user-source characters, 5000 tokens per source, 80 source nesting
levels, 1024 characters per numeric literal, 20000 graph nodes per source,
20000 execution steps, 64 call frames, 2000 print lines, and 100000 bits per
integer result. Each String value is limited to 32000 Unicode characters,
including strings produced by runtime concatenation or static normalization.
Very large displayed integers may use a bit-count placeholder.
These are resource limits, not mathematical overflow rules. There is no host
I/O, runtime code evaluation, raw pointers, or arbitrary filesystem imports.

```sh
.venv/bin/python -m unittest discover
node --test nod/test_project.cjs
elan run leanprover/lean4:v4.35.0 lean nod/theory_reference.lean
```

Examples: [example.nod](./example.nod), [package_example.json](./package_example.json),
and [theory_example.nod](./theory_example.nod), plus [dependent_example.nod](./dependent_example.nod)
and [proposition_example.nod](./proposition_example.nod), plus
[string_example.nod](./string_example.nod), [any_evidence_example.nod](./any_evidence_example.nod),
[abstract_example.nod](./abstract_example.nod), and
[package_dependency_example.json](./package_dependency_example.json).
Not implemented: full Lean elimination/induction, symbolic universe levels,
symbolic generator fields with arbitrary unresolved runtime arguments (bound
immutable algebraic indices are supported),
arbitrary type-level effects, full dependent constructor flow inference,
collections, implicit conversions, `for`, package import aliases,
and native inductive/theorem declarations.

## Checked natural-number order

The **7 > 5 / checked proof** example constructs explicit Peano values and
checks `Step(six,six,Refl(six))` against the definitionally equal goals
`Order.gt(seven,five)`, `Order.lt(five,seven)`, and `Le(six,seven)`.
See [the full Nat-order guide](nat_order.md) for source rules, the complete
Lean comparison, immutable index staging, and API proof-description graphs.
