# Graph meta-grammar: contexts, partial relationships and views

This is the guide to [grammar-meta.txt](./grammar-meta.txt).
The language separates **creating graph structure** from **describing existing
structure**.

> **Specification status:** this document defines the new model. Updating
> these documents does not implement it in existing parsers, runtime tools,
> relation validators or diagrams. Conflicting older behavior is replaced,
> not retained as a compatibility mode.

## 1. The model

| Construct | Creates an addressable entity? | Purpose |
|---|---|---|
| `node name;` | Yes | Declare an ordinary entity. |
| `name { ... }` | Yes | Declare an unordered context. |
| `name [ ... ]` | Yes | Declare an ordered context. |
| Relation application | **No addressable entity** | Record a relationship or classification. |
| `view path @Relation { ... }` | **No** | Bind existing descendants to roles on an existing context. |

An application is a physical graph node, but it has no source-level identity:
no relation argument can target an application.

A view creates **no physical node at all**. Its selectors bind directly to
existing nodes. There is no reference-node declaration or alias-node kind.

The root `global` is an unordered context without an owner. Every declared
entity has one owner context. A context's immediate members are its direct
children; its grandchildren and deeper descendants are not direct members.

## 2. Worlds and declarations

Each direct child directory of [Rel/](./Rel/) defines one vocabulary world.
All `.rel` files recursively in that world form one definition unit.
Filenames and subdirectories do not create namespaces.

World names start with an ASCII letter, contain only letters/digits, and
cannot contain underscores or be reserved language words. Case-only
collisions are rejected. Local relation names and roles use ASCII identifiers.
Each relation name is unique throughout its world.

The following illustrative declarations belong to a hypothetical `Demo`
world. They explain the grammar; they do not add a registered world or change
the project's existing vocabularies.

```text
Relation IsPerson(entity);
Relation PersonName(val|person);
Relation XYZ(context,X,Y,Z);
Relation FMCouple(context,FeMale,Male);
Relation Family3(context,mother,father,child);
Relation WifeAndHusband(context,wife,husband);
Relation AgeOrderList(context,older,younger);
```

Programs explicitly import worlds before the graph:

```text
import Demo;
```

Uses are qualified, such as `Demo_Family3`. The first underscore separates
the world from the local name. Imports create no nodes or member positions.
Repeated imports are idempotent; there are no path imports, aliases,
wildcards, implicit imports or transitive source-level re-exports.

World files contain declarations, imports and domain rules, not executable
import-time code. Loaders collect all declarations before resolving rules.
Unknown worlds, duplicate definitions, cycles and filesystem escapes fail.

## 3. Fixed signatures, partial descriptions

A relation declares a fixed, positive set of named node roles. Names are
nonempty and distinct; `val` is reserved for the payload marker. There is no
grammar-wide maximum arity.

### Unary relations

The only role is a required target:

```uplus
import Demo;

global {
    node person @Demo_IsPerson @Demo_PersonName("Alice");
}
```

Unary classifiers can describe an ordinary entity or context.
A domain can impose additional restrictions.

### Multi-argument relations

The first role is the required **anchor context**. Later roles are a partial
map from declared role names to existing participants.

```uplus
import Demo;

global {
    family @Demo_Family3 {
        node mother @Demo_Family3.mother;
        node father @Demo_Family3.father;
    }
}
```

This records:

```text
anchor = global.family
mother = global.family.mother
father = global.family.father
child  = unspecified
```

This is valid. **Unspecified does not mean nonexistent, false, null or an
anonymous entity.** It does not allocate a child or complete the family.

For each final multi-argument map:

1. The anchor must be a non-root context.
2. At least one later role must be bound.
3. Every bound participant must be a proper descendant of the anchor.
4. At least one bound participant must be its direct child.
5. Different bound roles must target distinct physical entities.

Ordinary nodes cannot carry multi-argument headers. For example,
`node child @Demo_Family3;` is invalid, not a partial family.

## 4. A view only describes existing structure

Here is the proposed family example with explicit, valid role bindings:

```uplus
import Demo;

global {
    ctxexample @Demo_XYZ @Demo_FMCouple @Demo_Family3 {
        node mother @Demo_XYZ.X @Demo_FMCouple.FeMale @Demo_Family3.mother;
        node father @Demo_XYZ.Y @Demo_FMCouple.Male @Demo_Family3.father;

        ctxsubexample @Demo_Family3 @Demo_AgeOrderList [
            node child @Demo_Family3.mother @Demo_AgeOrderList.older;
            node child_child_1 @Demo_Family3.child @Demo_AgeOrderList.younger;
            node child_child_2;
        ]
    }

    view global.ctxexample @Demo_WifeAndHusband @Demo_Family3 {
        .mother @Demo_WifeAndHusband.wife @Demo_Family3.mother;
        .father @Demo_WifeAndHusband.husband @Demo_Family3.father;
        .ctxsubexample.child @Demo_Family3.child;
    }
}
```

What happens:

- The declaration creates the two contexts and their members.
- `XYZ` has `X` and `Y`; `Z` remains unspecified.
- The nested `Family3` has `mother` and `child`; `father` remains unspecified.
- The view creates no nodes, contexts or sequence entries.
- `WifeAndHusband` selects two existing direct children.
- The outer `Family3` is extended with the existing grandchild.
- There is still only one outer `Family3` application, not an old partial
  copy alongside a new complete copy.

The actual child context is referenceable. The `Family3` and
`WifeAndHusband` relationship nodes are not.

### Permitted view contents

A view consists only of selector rows:

```text
selector @World_Relation.role ... ;
```

Each row selects an existing proper descendant and binds one or more roles
from this view's headers. A row must have a role annotation.

There are no declarations, nested views, free
applications or unary classifications inside a view body. A unary header may
classify the selected context, but has no selector roles.

Both `{ ... }` and `[ ... ]` may delimit a view. For views these are equivalent:
neither introduces sequence positions or changes the selected context's kind.
Only brackets on a context **declaration** establish ordered membership.

## 5. Locality: descendants plus a direct-child witness

Inside a view, a leading dot is optional:

```text
.mother                   -> selectedContext.mother
mother                    -> selectedContext.mother
.ctxsubexample.child      -> selectedContext.ctxsubexample.child
ctxsubexample.child       -> selectedContext.ctxsubexample.child
```

Absolute `global...` paths are also accepted, but their targets must still
be proper descendants of the selected context. Path traversal never
creates a proxy or changes the selected node's identity.

**Each multi-argument header in each view must contribute at least one
direct-child binding.** The following view is invalid:

```uplus
view global.ctxexample @Demo_Family3 {
    .ctxsubexample.child @Demo_Family3.mother;
    .ctxsubexample.child_child_1 @Demo_Family3.child;
}
```

Both selected participants are grandchildren of `ctxexample`. Existing
direct-child bindings from an earlier declaration do not make this fragment
valid. Instead, select the appropriate context explicitly:

```uplus
view global.ctxexample.ctxsubexample @Demo_Family3 {
    .child @Demo_Family3.mother;
    .child_child_1 @Demo_Family3.child;
}
```

That corrected view must occur in the selected context's **parent**,
`ctxexample`, rather than in `global`.

The rule is deliberately stricter than lowest common ancestor: participants
in separate nested subcontexts are insufficient if neither is an immediate
child of the proposed anchor.

### Declaration-body annotations remain local

An annotation on a declared direct member binds a header of its immediate
owning context only. A nested header has its own independent role map.
No ancestor search lets an inner `@Demo_Family3.child` silently fill the
outer family. Selecting a deeper participant for the outer family requires
an explicit view.

### No forward references

A context exists from its opening declaration. Every selected target
must already exist at its source use. A view after a context declaration can
select descendants created in that declaration.

Header validation is finalized after contributions have been collected: a
header with no initial role bindings may be completed by a later view, but
a final empty multi-argument map is invalid.

## 6. Canonical merging, not replacement

There is one multi-argument record for:

```text
(anchor context identity, qualified relation identity)
```

Declarations, views and explicit applications all contribute to that record.
The application's owner is always the anchor's parent.

| Existing role | New contribution | Result |
|---|---|---|
| Unspecified | `mother=A` | Bind `mother=A`. |
| `mother=A` | `mother=A` | Idempotent; keep one binding. |
| `mother=A` | `mother=B` | Error if A and B are different physical nodes. |
| `mother=A` | `father=B` | Merge if all distinctness/locality rules hold. |

Do not “keep the larger tuple,” overwrite the old application or let the last
view win. Use compatible union, then emit **one final application**.

Two different roles cannot bind the same physical entity, even using
different path spellings. Under this distinctness rule, a self-relationship
requiring one identity in different roles is not expressible. There is no
proxy/reference-node workaround; supporting it requires an explicit change
to the role-distinctness policy.

Different relations on one context have independent maps and can share
participants. There is no implication from a `mother` role to a `wife` role
unless a domain rule explicitly defines it.

There is no escape hatch for multiple conflicting tuples of the same
relation on the same context. Distinct occurrences or perspectives need
meaningful distinct occurrence/content contexts.

## 7. Ownership and assertion scope

A context-anchored application is owned by the anchor's parent, not by the
anchor itself. Views must occur in that parent.

```text
global
  family                       addressable context
    mother                     addressable entity
    children                   addressable context
      child                    addressable entity
  Family3 application          anonymous; owner is global
```

The view is not another entry in this graph.

This placement prevents a view inside a quotation from modifying an outer
application merely by selecting an absolute path. To express a quoted claim,
create/select appropriate structure within the quotation's content scope.
Absolute paths do not let participants escape the anchor's descendant rules.

The graph grammar does not itself establish that quoted claims are true,
that a person has a role permanently, or that a missing role does not exist.
These remain domain semantics.

## 8. Direct selection, not reference nodes

```uplus
import Demo;

global {
    household {
        node alice @Demo_IsPerson;
        members {
            node bob @Demo_IsPerson;
        }
    }

    view global.household @Demo_WifeAndHusband {
        .alice @Demo_WifeAndHusband.wife;
        .members.bob @Demo_WifeAndHusband.husband;
    }
}
```

The relationship arguments target `alice` and `bob` themselves. There are no
intermediate wife/husband participant nodes or reference-target edges.
Selecting either node again selects that same physical identity.

This view is valid because `alice` is a direct child of `household` and `bob`
is a proper descendant. Selection does not change either node's owner.

**Boundary:** nodes outside the selected context's descendants cannot be
participants under this locality policy. An absolute path cannot bypass it.
Use meaningful containment that satisfies the anchor rules. If no such anchor
exists, the relationship is not expressible under the current policy.
Do not duplicate entities or introduce proxy nodes to work around it.
General cross-context participation is a separate design decision.

## 9. Payloads

`val|` permits one optional quoted literal on an application. It is not a
node role, participant, physical output or stored value on an ordinary entity.
Strings use JSON escapes and valid Unicode scalar values. Domain contracts
decide which formats are meaningful and whether a payload is required.

For a multi-argument canonical record:

- An omitted payload contributes no value information.
- Equal supplied values merge.
- Different supplied values conflict.
- An omission cannot erase a supplied value.
- An explicitly empty string is a supplied value, not an omission.

For unary applications, identity includes owner, relation, target and payload
presence/value. Identical applications deduplicate; permitted different
values remain distinct unless a domain contract rejects them.

Role annotations cannot have payloads:
`@Demo_Family3.mother("Alice")` is invalid.

## 10. Explicit u and u+

The same graph has two notations; select one for the entire input.

### Annotated u+

```uplus
import Demo;

global {
    family @Demo_Family3 {
        node mother @Demo_Family3.mother;
        children {
            node child;
        }
    }

    view global.family @Demo_Family3 {
        .mother @Demo_Family3.mother;
        .children.child @Demo_Family3.child;
    }
}
```

### Expanded u+

```uplus
import Demo;

global {
    family {
        node mother;
        children {
            node child;
        }
    }
    Demo_Family3(family,
                 mother=global.family.mother,
                 child=global.family.children.child);
}
```

### Explicit u

```u
import Demo;

ctx(global,family);
node(global.family,mother);
ctx(global.family,children);
node(global.family.children,child);
Demo_Family3(global|global.family,
             mother=global.family.mother,
             child=global.family.children.child);
```

The anchor is positional; all later role bindings are **named**. Missing
roles are omitted, not filled with null or anonymous arguments. Complete
applications also use named later roles; positional participant tuples are
not another syntax.

Unary calls retain their single-target spelling:

```text
u:   Demo_PersonName(global,"Alice"|global.person);
u+:  Demo_PersonName("Alice"|person);
```

Owner and payload are not node roles. A multi-argument owner must equal the
anchor's parent. Explicit applications obey the same locality, direct-child
witness, distinctness and merging rules as annotations/views.

Statements and selector rows end in semicolons. Blocks need no trailing
semicolon. `//` and non-nested `/* ... */` comments are supported.

## 11. Exact physical graph

Normalize source contributions before emitting application nodes. A view
allocates nothing, and intermediate versions of partial maps are not retained.

| Physical source | Slot 0 | Remaining outputs |
|---|---|---|
| Ordinary entity | Owner | None |
| Child context | Owner | None |
| Unary application | Owner | Slot 1: target |
| Multi-argument application | Anchor's parent | Anchor, then bound roles in signature order |

Every emitted participant slot retains its declared **role name**. Because
roles may be absent, output position alone cannot identify its declared role.

For example, `Family3(context,mother,father,child)` with only `father` bound
has:

```text
slot 0 -> parent of family
slot 1 -> family          role: context
slot 2 -> family.father   role: father
```

Slot 2 does not become `mother`. There are no physical placeholders for
`mother` or `child`.

The root has no outputs. Other nodes point to already allocated physical
targets, and all output targets from a single source are distinct.
The anchor, its parent and its selected proper descendants are distinct.
There is no reference-target output slot or reference-node allocation.

Context declarations establish containment and ordered member positions.
Views cannot move members or change order. Application records and selector
rows occupy no member positions. Named roles, not view-row order, determine
participant meaning; an ordering-specific domain may separately interpret
the anchor's declared member order.

## 12. Validation and computation

Validation collects and checks:

1. Registered definitions and explicit imports.
2. Existing declarations, paths and ownership.
3. Header, view and explicit named-role contributions.
4. Each view/explicit contribution's descendant and direct-child witness rules.
5. Canonical role/payload unions and conflicts.
6. At least one bound participant in each final multi-argument map.
7. Domain-specific completeness and value contracts.
8. Physical lowering with exact role metadata.

Any conflict is an error, not a reason to discard a smaller map or publish a
partial result.

An incomplete record cannot satisfy a query/rule requiring an absent role.
Rules needing a complete tuple must check all roles. Unspecified roles are
not wildcard matches, negative facts or existential witnesses.

[grammar-computation.txt](./grammar-computation.txt) is the separate
computation specification. Its consumers must be adapted to this partial-map
model before using it. Neither a view nor an annotation executes a program,
proves a theorem, establishes quotation truth or performs arithmetic.

## 13. Authoring checklist

- Create meaningful entities and contexts, not wrappers solely for relationships.
- Use a context header for direct-member role annotations.
- Use views to bind existing descendants directly, without allocating nodes.
- Give each multi-argument view header its own direct-child witness.
- Put each view in the selected context's parent.
- Select the right anchor explicitly; do not expect automatic relocation.
- Keep different meanings and assertion scopes structurally distinct.
- Merge compatible roles; reject conflicting roles or payloads.
- Keep unspecified participants absent.
- Do not use partial bindings as evidence of complete facts.
- Reference actual entities/contexts, never anonymous relation applications.
- Preserve role names in serialization and exact graph diagrams.
