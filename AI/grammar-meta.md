# Graph meta-grammar: shared entities and named relationship views

This guide explains [grammar-meta.txt](./grammar-meta.txt). The model separates:

1. **Entity identity:** the person, object, event or content being described.
2. **Containment:** where an entity is declared.
3. **Relationship arguments:** existing entities selected for named roles.
4. **Source grouping:** the context and named view containing an application.

> **Specification status:** these documents define the named-view model.
> Existing parsers, runtimes, examples and diagrams require separate migration.
> Declaration-plus-view shorthand expands to ordinary named views; bare context
> `@` headers and the former descendant-witness model are not compatibility
> syntax. `<name @Relations>` is the only u+ group-header spelling, in both
> standalone and node/context-attached positions. This documentation update does
> not edit registered `.rel` definitions.

## 1. Entities and views are different things

| Construct | Addressable entity? | Physical allocation |
|---|---|---|
| `node x;` | Yes | One ordinary entity. |
| `node x <v @World_Unary>;` | `x`: yes; `v`: no | Exactly the node declaration plus its sibling unary group. |
| `c { ... }` | Yes | One unordered context and its declared contents. |
| `s [ ... ]` | Yes | One ordered context and its declared contents. |
| `c <v @World_R> { ... }` | `c`: yes; `v`: no | Exactly the context declaration plus its sibling named view. |
| `<v @World_R> { ... }` | **No** | Finalized applications only; no view node. |

**Every relation uses a named view, regardless of arity.** Unary
classifications and multi-argument relationships are not separate expression
systems. Declarations create identities; views express relationships.
The same `<name @Relations>` header has two placements:

- **Ordinary named view:** explicitly select every supplied argument.
- **Declaration-plus-view:** declare a node/context and expand to a sibling
  named group. A node binds unary headers' sole roles; a context binds each
  header's first or sole role.

There is no `view` keyword in u+. Arity changes the number of available role
names, not the expression form, ownership rule, application identity or
physical node kind.

`global` is the unique ownerless outer context. Every other entity has one
owner context. An application's physical node is anonymous and cannot be
used as an argument. Neither a view nor its name is a node that can be targeted.

There are no reference-node declarations, participant copies, hidden anchors
or proxy allocations.

### Context structure and explicitly named views

**Bare application annotations on context declarations are forbidden**,
including unary classifiers and payload-bearing annotations. To combine
declaration and description, place the group name and relation headers
inside `<...>`:
`content <classification @merge_IsProposition> {}`. This expands into
bare structure followed by an ordinary named view; it is not an unnamed
context annotation. The outer `global` block has no shorthand header.

These are invalid:

```text
content @merge_IsProposition { ... }
sequence @merge_IsGroup [ ... ]
```

Declare the context without annotations and describe it using a named view:

```uplus
import merge;

global {
    content {}

    <contentClassification @merge_IsProposition @merge_Quoted> {
        global.content @merge_IsProposition.entity @merge_Quoted.content;
    }
}
```

Both applications are owned by `global`, where the view is written.
Annotations on an invalid context header are not silently relocated.
Standalone node annotations are also forbidden: `node x @merge_IsPerson;`
is not a spelling in this model. Declare the node and classify it in a view.
The compact equivalent `node x <description @merge_IsPerson>;` is allowed:
the application still belongs to the explicit named group, not to the
declaration itself.
The [combined shorthand](#6a-node-or-context-declaration-plus-view-shorthand) also
permits direct-child role bindings during that explicit expansion.

## 2. Worlds, imports and relation definitions

Every direct child directory of [Rel/](./Rel/) defines one vocabulary world.
All `.rel` files recursively inside it form one definition unit. Filenames
and internal directories do not define additional namespaces.

World names begin with an ASCII letter and contain only letters/digits,
without underscores. Local relation names and roles use ASCII identifiers.
Case-only world collisions, reserved names, duplicate relation declarations,
unknown imports, dependency cycles and filesystem escapes fail explicitly.

World files contain declarations, imports and domain rules, not executable
import-time code. Loaders collect declarations before resolving rules.

Programs explicitly import the vocabularies they use:

```text
import merge;
```

Qualified names use `World_LocalName`; the first underscore separates the
world from its local relation. Imports are idempotent, not graph nodes or
member positions. There are no implicit imports, wildcard/path imports,
aliases or transitive source-level re-exports.

For example, these are existing vocabulary declarations:

```text
Relation IsPerson(entity);
Relation PersonName(val|person);
Relation Says(event,speaker,listener,content);
Relation Offers(event,offerer,recipient,theme);
```

A signature has a fixed positive set of distinct named roles. There is no
grammar-wide maximum arity. `val` is reserved for optional payload syntax.

## 3. All arguments are explicit

For:

```text
Relation Says(event,speaker,listener,content);
```

**`event` is an ordinary role, not a universal context anchor.**
Like the other roles, it points to an already existing ordinary node or
context when supplied.

- In an ordinary view, every supplied role is explicitly bound by a selector.
- No argument is ever bound to the nonaddressable view itself.
- The first role does not require a context merely because it appears first.
- Domain validators may impose explicit role-specific kind contracts.

The explicit `context <name @Relations>` shorthand supplies its newly declared
context as each header's first role (or sole unary role). An attached
`node x <name @UnaryRelations>;` supplies x as each unary header's sole role.
Node attachments permit unary relations only. Their canonical
expansion spells out that role normally. This does not constrain ordinary
views or give the first role a context requirement in general.

Partial descriptions are permitted. In an ordinary view, any role, including
the first, can be omitted. Each relation listed in a view must have at least one role bound.
A unary relation therefore needs its sole role bound.

An omitted role is **unspecified**: not false, nonexistent, null, a wildcard
or an instruction to allocate an anonymous participant.

## 4. Shared entities, declared once

This complete example uses one Aoguang in two different relationship groups:

```uplus
import merge;

global {
    node aoguang;
    node wukong;
    node weapon;

    <aoguangDescription @merge_IsPerson @merge_IsDragon @merge_IsKing @merge_PersonName("Aoguang")> {
        global.aoguang @merge_IsPerson.entity @merge_IsDragon.entity @merge_IsKing.entity @merge_PersonName.person;
    }
    <wukongDescription @merge_IsMonkey @merge_PersonName("Sun Wukong")> {
        global.wukong @merge_IsMonkey.entity @merge_PersonName.person;
    }
    <weaponDescription @merge_IsWeapon> {
        global.weapon @merge_IsWeapon.entity;
    }

    episode {
        node offerEvent;
        node speechEvent;
        speechContent {}

        <contentClassification @merge_IsProposition> {
            global.episode.speechContent @merge_IsProposition.entity;
        }

        <offering @merge_Offers> {
            global.episode.offerEvent @merge_Offers.event;
            global.aoguang @merge_Offers.offerer;
            global.wukong @merge_Offers.recipient;
            global.weapon @merge_Offers.theme;
        }

        <reply @merge_Says> {
            global.episode.speechEvent @merge_Says.event;
            global.wukong @merge_Says.speaker;
            global.aoguang @merge_Says.listener;
            global.episode.speechContent @merge_Says.content;
        }
    }
}
```

Both applications are owned by `global.episode`. Both select the same
`global.aoguang`. Neither creates another Aoguang or a reference entity.
The explicit event nodes are distinct from the view names.

Do not automatically merge people merely because their names match.
Identity is a semantic decision, not a name-string deduplication rule.

## 5. View names and the shared local namespace

A view has a local source name and belongs to its enclosing context:

```text
<reply @merge_Says> { ... }
```

`reply` is not an absolute path selecting an existing context. It is a new,
nonaddressable group name reserved in the owner's namespace.

Within one owner, names must be unique across:

- ordinary nodes;
- unordered and ordered child contexts;
- views.

After `node reply;`, declaring `<reply @Relation> { ... }` in that same owner
is invalid.
Declaring two views named `reply` in one owner is also invalid. Different
owners can reuse local names.

Although `reply` reserves a name, `global.episode.reply` is **not an entity
path**. It cannot be selected, passed as an argument or traversed to reach
anything inside the view.

A view is declared once. It is not reopened by declaring its name again.
Compatible rows and repeated headers inside its one declaration merge into
its canonical maps.

## 6. View syntax and absolute selectors

The only u+ group header is `<localName @Relations>`. It contains exactly
one local group name, followed by at least one qualified relation header.
Each relation header can carry its own permitted payload. Whitespace inside
the angles has no semantic effect.

```text
group-header = "<" local-name relation-header+ ">"
standalone   = group-header selector-body
attached     = context-name outer-role-bindings* group-header context-body
             | "node" node-name outer-role-bindings* group-header ";"
```

`relation-header` is `@World_Relation` with an optional permitted payload.
There is no participant path inside the angle header. The prefix before
`<...>` determines whether a following block is a context body or a
selector body; an ordinary-node attachment has no block and ends with `;`.
Unary versus multi-role arity does not determine the block kind.

```text
<localName @World_Relation @World_OtherRelation> {
    global.absolute.entity @World_Relation.role @World_OtherRelation.role;
}
```

Every selector:

- begins with `global`;
- resolves to an already declared node or context;
- uses contexts for intermediate path components;
- has at least one role annotation from the current view's headers.

All annotations on a selector row precede **one final semicolon**.
There are no bare/leading-dot relative selectors.

No declarations, nested views, free applications or bare unary annotations
are allowed inside the body. Header annotations identify relationships;
selector annotations bind their declared roles.
This is the body of a **standalone** header. If a context declaration precedes
the same header, its body instead declares that context's contents, as below.
If `node` precedes it, there is no body: only unary headers are accepted and
the declaration ends with a semicolon.

Both braces and brackets can delimit view rows. They have identical
semantics there; brackets do not make a view into an ordered context.

### Ordinary views have no descendant or direct-child restriction

Participants can be anywhere already declared in the graph: an ancestor's
child, a sibling branch, a direct child or a deeper descendant.

There is no direct-child witness, context-anchor or lowest-common-ancestor
requirement. A selector changes neither containment nor identity.
This applies to ordinary absolute-path views; the combined declaration
shorthand below has its own direct-child binding syntax.

### No forward selectors

A context exists from its opening declaration. Every selected target must
exist when its row is processed. Selecting a not-yet-declared child fails.
An absolute path does not turn a view/application into an addressable entity.

## 6A. Node or context declaration plus view shorthand

Attach the same group header to either declaration kind:

```text
node nodeName <viewName @World_UnaryRelation ...>;
contextName <viewName @World_Relation ...> { declarations ... }
contextName <viewName @World_Relation ...> [ declarations ... ]
```

They expand into **an entity declaration followed by a sibling named
group**. Both the declared name and the group name belong to the entity's
parent. They must be distinct from each other and every existing local
node/context/view name. The view itself remains nonaddressable and allocates
no grouping node.

### Ordinary-node attachment

Every attached header must be **unary** and binds its sole role to the node.
The node remains an ordinary entity: it has no child body and does not become
an empty context. A multi-role attached header on an ordinary node is invalid;
use a standalone group for such a relationship.

```uplus
import merge;

global {
    node x8 <x4992 @merge_IsDuration @merge_Time("P129600Y")>;
}
```

Exact expansion:

```uplus
import merge;

global {
    node x8;
    <x4992 @merge_IsDuration @merge_Time("P129600Y")> {
        global.x8 @merge_IsDuration.entity @merge_Time.time;
    }
}
```

Both forms create one ordinary node and two parent-owned applications.
The duration/value has no special placement rule requiring a later group.

A direct child can bind an outer shorthand role and have its own unary group:

```uplus
import merge;

global {
    interval <duration @merge_HasDuration> {
        node x8 @merge_HasDuration.duration
            <x4992 @merge_IsDuration @merge_Time("P129600Y")>;
    }
}
```

`duration` belongs to `global`, while `x4992` belongs to `global.interval`.
The outer role suffix is not a standalone application annotation; it binds
that same x8 to the enclosing group's duration role. No identity is copied.

### Context attachment

For each header attached to a context:

1. A unary relation binds its sole role to the new context.
2. A multi-role relation binds its first declared role to that context.
3. Remaining roles can bind only **direct child declarations** in this body.
4. Missing later roles remain unspecified. The supplied first role alone
   makes the partial map nonempty.

### Unary example

```uplus
import merge;

global {
    content <classification @merge_IsProposition> {}
}
```

Exact expansion:

```uplus
import merge;

global {
    content {}
    <classification @merge_IsProposition> {
        global.content @merge_IsProposition.entity;
    }
}
```

### Shared participants and several headers

```uplus
import merge;

global {
    event <exchange @merge_IsEvent @merge_Says @merge_Offers> {
        node speaker @merge_Says.speaker @merge_Offers.offerer;
        node listener @merge_Says.listener @merge_Offers.recipient;
    }
}
```

Exact expansion:

```uplus
import merge;

global {
    event {
        node speaker;
        node listener;
    }
    <exchange @merge_IsEvent @merge_Says @merge_Offers> {
        global.event @merge_IsEvent.entity @merge_Says.event @merge_Offers.event;
        global.event.speaker @merge_Says.speaker @merge_Offers.offerer;
        global.event.listener @merge_Says.listener @merge_Offers.recipient;
    }
}
```

Each header uses its own first role from its signature. Row/annotation order
does not determine role meaning. A child can fill roles in different
relations, but not different positions of the same application.

The generated applications belong to `global`, **not** to `event`.
Child declarations carry role bindings only, not standalone unary
applications. Classify `speaker` through another named view with an explicit
selector; that view's placement determines assertion ownership.

### Child contexts and nested shorthand

A direct child can itself be a context:

```uplus
import merge;

global {
    event <speech @merge_Says> {
        content @merge_Says.content <meaning @merge_IsProposition> {}
    }
}
```

`content` binds the outer speech's `content` role. Its own `meaning` view
classifies it in the parent `event`. The outer `speech` view belongs to
`global`. Both generated views are emitted after their corresponding
context bodies, so their selected declarations already exist.

Without its own view, the direct-child binding can simply be:

```text
content @merge_Says.content {}
```

This is a **role suffix for the immediately owning shorthand**, not a
relation-application header on `content`. It is invalid outside that binding
position. `content @merge_IsProposition {}` is still forbidden.

Grandchildren never capture an outer shorthand role. Nested shorthands have
independent maps; a role suffix on the nested context declaration itself
can bind that direct child to the outer shorthand, but its descendants
cannot. Child annotations naming absent headers, the first role, or unknown
roles fail. Child role suffixes cannot carry payloads.

### Preserve ordinary views for shared identities

| Form | Participant selection |
|---|---|
| `node entity <name @Unary>;` | New ordinary node supplies each header's sole role; no body. |
| `context <name @R> { ... }` | New context supplies first role; later shorthand roles bind direct children. |
| `<name @R> { global.path @R.role; }` | All supplied roles explicit; any existing entities may participate. |

Use the ordinary form for deeper or external participants. Do not copy
Aoguang or another shared identity into a shorthand body to satisfy its
direct-child rule. A separate ordinary view can select the context explicitly
when needed, using a distinct view name; it does not reopen the generated view.

Brackets on the combined declaration create an ordered context. Only its
actual child declarations occupy its member positions. An attached ordinary
node occupies one member position just like a bare node. Its sibling group adds
no ordered position in the parent. View row order is not member order.

Header payloads, repeated compatible bindings, conflicts, distinctness and
domain contracts behave exactly as in the canonical expansion. There is no
additional physical anchor or view node. `ctx @R { ... }` without the explicit
angle-bracket group header remains invalid. Earlier keyword-based and
name-outside-angle group spellings are not retained for compatibility.

## 7. Grouping is an authoring responsibility

The programmer chooses which relationships belong together: a conversation,
sentence, episode, nearby times, nearby places or another meaningful grouping.

The grammar does not impose a semantic-distance threshold. However, do not
group everything at the broadest level merely because paths are absolute.

**Shared ownership alone does not assert shared time, space or truth.**
Use explicit temporal/spatial relations when those meanings are intended.

A view name does not replace an event entity. If a conversation needs to be
mentioned by another relation, declare an actual event node/context and
explicitly bind it to `Says.event`. If the event is unknown, leave it unbound:

```uplus
import merge;

global {
    node person;
    <partialSpeech @merge_Says> {
        global.person @merge_Says.speaker;
    }
}
```

This is valid but does not establish a complete conversation.

## 8. Canonical maps and conflicts

Each view has one application map per qualified relation:

```text
(owning context identity, local view name, qualified relation identity)
```

| Existing role | New row | Result |
|---|---|---|
| Unspecified | `speaker=A` | Bind `speaker=A`. |
| `speaker=A` | `speaker=A` | Idempotent; one binding. |
| `speaker=A` | `speaker=B` | Error if A and B are different nodes. |
| `speaker=A` | `listener=B` | Compatible if target-distinctness holds. |

Different relations in the same view have independent maps and can share
participants. Different views can use the same relation with different
participants, even within one owner.

Repeated equal maps in different named views are not automatically merged:
the source groups are distinct. Conversely, different view names alone do
not prove that their explicitly selected event nodes represent different events.

The same physical node cannot fill two different roles of one application.
There is no proxy workaround for reflexive relationships under this retained
distinctness policy. Sharing one node across separate applications is valid.

Do not choose the larger map, overwrite earlier bindings or silently discard
conflicts. Normalize compatible contributions, then emit one final
application per group/relation. Conflicts reject the source.

## 9. One expression model for every arity

Unary classifications use the same named views as multi-role relationships:

```uplus
import merge;

global {
    node person;
    <personDescription @merge_IsPerson @merge_PersonName("Alice")> {
        global.person @merge_IsPerson.entity @merge_PersonName.person;
    }
}
```

The view's enclosing context owns both applications. Ownership does not
default to the selected target's parent.

**Bare context application headers are forbidden.** Classify a context
through an ordinary named view or its declaration-plus-view shorthand.
Both have explicit expansion-defined ownership. This also applies to content
modes such as `Quoted` and `Negated`.

Ordinary node declarations have no application annotations. Role suffixes
are allowed only on direct child declarations inside an immediately owning
combined shorthand, contributing bindings to its named view. They are not
standalone applications. Every relationship and classification belongs to a
named view, written directly or generated by the explicit shorthand.

Views can also contain unary relation maps, with the role explicitly bound.
This is how a shared character can have a temporary scoped property without
being duplicated:

```uplus
import merge;

global {
    node aoguang;
    <identity @merge_IsPerson @merge_PersonName("Aoguang")> {
        global.aoguang @merge_IsPerson.entity @merge_PersonName.person;
    }

    episode {
        <fear @merge_IsAfraid> {
            global.aoguang @merge_IsAfraid.entity;
        }
    }
}
```

The fear application belongs to `episode`; Aoguang still belongs to `global`.
It does not become an unqualified permanent property on the person.
Quoted, believed, negated or hypothetical content must retain appropriate
explicit context structure and domain annotations. Selecting a shared
identity does not promote a scoped claim to global truth.

There is no standalone-unary application identity or special deduplication
rule. Every application's identity is `(owner, view name, qualified relation)`.
Compatible rows merge within that map; different named views remain distinct.

## 10. Payloads

`val|` permits one optional JSON-escaped literal on an application, not an
extra role, node value or output slot. Valid Unicode scalar values are
required. Without `val|`, payloads are forbidden. Domain contracts govern
formats, accepted meanings and whether a value is mandatory.

A permitted payload appears on the view header, not a selector role:

```uplus
import merge;

global {
    node person;
    <naming @merge_PersonName("Alice")> {
        global.person @merge_PersonName.person;
    }
}
```

Within one group/relation:

- An omitted payload contributes no value information.
- Equal supplied values merge.
- Different supplied values conflict.
- An omission cannot erase a supplied value.
- An explicit empty string is supplied data, not an omission.

A named view has one map/payload per relation, regardless of arity. Distinct
permitted values require distinct views; a domain may still reject them as
contradictory.

## 11. Equivalent u+ and explicit u

### u+

```uplus
import merge;

global {
    node alice;
    <aliceDescription @merge_IsPerson> {
        global.alice @merge_IsPerson.entity;
    }
    episode {
        node event;
        <speech @merge_Says> {
            global.episode.event @merge_Says.event;
            global.alice @merge_Says.speaker;
        }
    }
}
```

### Explicit u

```u
import merge;

node(global,alice);
view(global,aliceDescription);
merge_IsPerson(global,aliceDescription|entity=global.alice);
ctx(global,episode);
node(global.episode,event);
view(global.episode,speech);
merge_Says(global.episode,speech|
           event=global.episode.event,
           speaker=global.alice);
```

In **explicit u only**, `view(owner,name);` reserves a group name, not a graph
node. Explicit applications contribute named roles to that declared group:

```text
World_R(owner,viewName|role=global.target,...);
World_R(owner,viewName,"payload"|role=global.target,...);
```

All roles, including the first, are named. Owner and view name are not
semantic arguments. Partial contributions merge within that declared group.
There are no ungrouped calls of any arity.
The combined node/context-and-group form is u+ shorthand only. Its explicit-u
spelling declares the entity (and any context children), then declares the
sibling group and writes the same named bindings, including the supplied
first or sole role.
The explicit-owner `view(owner,name);` record is not an alternative u+ header;
both standalone and attached angle headers lower to it.

Unary relations use exactly the same group spelling:

```text
view(global,personDescription);
merge_IsPerson(global,personDescription|entity=global.alice);
merge_PersonName(global,personDescription,"Alice"|person=global.alice);
```

Statements and selector rows end with semicolons; blocks need no trailing
semicolon. Both notations accept line comments and non-nested block comments.

## 12. Physical graph and exact diagrams

After resolving identities and merging compatible role maps, emit the
finalized applications. Views and intermediate partial maps allocate no
physical nodes.

| Physical source | Slot 0 | Remaining outputs |
|---|---|---|
| Ordinary entity | Owner | None |
| Child context | Owner | None |
| Named-view application | Enclosing context | Bound roles in signature order |

There is no extra view, hidden anchor, event, reference or placeholder slot.
An event role appears only if explicitly bound in the canonical form,
including a first-role binding supplied by declaration-plus-view expansion.

For `Says(event,speaker,listener,content)` with only `listener` supplied:

```text
slot 0 -> enclosing context   output role: owner
slot 1 -> selected person     output role: listener
```

Slot 1 is not renamed `event`. Storage, serializers and diagrams must retain
the declared role name on every argument slot, not infer roles from compacted
positions.

The owning context, local view name and relation identity remain source/
application metadata. A view name is not an addressable physical target.
Serializing the graph preserves group identity, including distinct equal maps
in different named views.

Allocate declared entities/contexts before finalized applications in valid
dependency order. Every physical output points backward to an existing
physical node; the root has no outputs.

The retained physical distinctness rule requires an application's owner and
all bound role targets to be pairwise distinct. Thus an application cannot
target its own owner or use one entity in two roles. Cross-context selectors
remove locality restrictions, not this separate constraint.

## 13. Ordering, validation and implementation boundary

Only direct entity/context declarations occupy ordered member positions.
A nested context occupies one position; its descendants do not flatten.
Views, annotations and application nodes do not occupy member positions.
Selector row order does not imply time, rank or argument order.

Validation must:

1. Load registered signatures and explicit imports.
2. Enforce the shared node/context/view namespace. For combined shorthand,
   reserve the node/context and sibling group names in the parent. Reject standalone
   node/context application annotations and role suffixes outside shorthand bindings.
   Require exactly one local group name and at least one relation header inside
   `<...>`; earlier u+ header spellings are invalid.
   Permit only unary headers on ordinary-node attachments; preserve the
   ordinary node kind and do not allocate child contexts or missing arguments.
3. Expand combined declarations using direct-child-only role maps, then
   resolve existing absolute entity selectors in the expansion's source order.
4. Check each role against a relation listed in the current view header.
5. Merge compatible maps; reject role/payload conflicts and duplicate targets.
6. Require each final view/header map to bind at least one role.
7. Check owner/argument physical distinctness.
8. Apply explicit domain kind, value and completeness contracts.
9. Lower applications with role and source-group metadata intact.

An incomplete map cannot satisfy a query/rule requiring an absent role.
Missing information is not negative evidence, a wildcard or an existential
witness. Execution/proof domains may require completeness explicitly.

[grammar-computation.txt](./grammar-computation.txt) is the separate
computation specification. Its consumers must be migrated before applying
the new grouping/role-map rules. This document does not claim that existing
code already implements them.

## 14. Authoring checklist

- Declare each actual person, object and place once where appropriate.
- Use absolute view selectors to reuse that identity across events/chapters.
- Distinguish same-name entities rather than merging them by text alone.
- Give each view a unique local name, distinct from node/context names.
- Put every u+ group name and its relation headers inside `<...>`; bare `@` headers fail.
- Express every relation through a named view, including unary classifications.
- In shorthand, bind later roles only on direct children; do not capture descendants.
- Attach unary groups directly to ordinary nodes when that expresses the
  same parent-owned classification more clearly.
- In ordinary views, explicitly bind every supplied role, including the first.
- Declare a real event entity if other relationships need to discuss it.
- Put related assertions in meaningful groups; do not infer time/space from grouping.
- Keep temporary states and quoted beliefs in their intended assertion owners.
- Leave unknown roles absent; never invent participants to fill a tuple.
- Keep views nonaddressable and do not allocate reference/proxy nodes.
- Preserve compatible map union, role labels and view-group identity.
