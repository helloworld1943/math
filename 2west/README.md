# Chapters 1–10: compact relation program

## Exact interactive HTML diagram

Open [chapters_01_10.html](./chapters_01_10.html) directly in a browser. It is
self-contained and embeds the current source, every physical node and every
role-labeled output-slot link. Chapter scopes, direct-context navigation,
neighborhoods, global search, pan and zoom make the full graph inspectable.
The relation inspector includes the vocabulary definition, exact role targets,
unspecified roles, payload, named group and assertion owner. Named groups do
not become diagram nodes; scoped properties are not asserted globally.

Regenerate after source or vocabulary changes, from the repository root:

```sh
.venv/bin/python -m 2west.build_diagram
.venv/bin/python -m unittest AI.Rel_test.test_west_diagram
```

The generator reuses the current angle-header parser and reads explanations
from the `merge` relation declarations. It adds no external story information.
Its page layout is maintained in [diagram.template.html](./diagram.template.html).

[chapters_01_10.u+](./chapters_01_10.u+) uses the unified angle-header model in
[grammar-meta.txt](../AI/grammar-meta.txt) and
[grammar-meta.md](../AI/grammar-meta.md).

The program contains only numbered identifiers, existing `merge` relations,
permitted typed values, node/context declarations, and angle-header groups. It
has no comments, reference nodes, keyword-style view blocks or standalone
node application annotations. No `.rel` definition was changed.

## Lossless syntax compaction

| Measure | Previous angle headers | Current node attachments |
|---|---:|---:|
| Lines | 11,194 | 9,010 |
| UTF-8 bytes | 762,043 | 546,518 |
| Entities/contexts including root | 4,548 | 4,548 |
| Relation applications | 9,780 | 9,780 |
| Physical nodes | 14,328 | 14,328 |
| Physical output-slot edges | 27,464 | 27,464 |

This rewrite preserves every entity path, owner, context kind, ordered
member position, application owner, bound role and payload. Existing named
application groups also retain their names and membership. The previous
standalone unary applications now belong to explicit named groups, as the
latest grammar requires.

There are **2,051 context-attached groups**, **2,162 ordinary-node-attached
groups** and **979 standalone groups**. A node-attached group contains unary
relations only, selecting that ordinary node without turning it into a
context. Context-attached groups supply the context as each relation's first
role and bind remaining roles only to its direct children. Standalone groups retain
absolute paths and can reuse shared characters/places from other contexts.
No group form allocates a grouping node.

For example, the cycle duration is now expressed at its declaration:

```uplus
node x8 @merge_HasDuration.duration
    <x4992 @merge_IsDuration @merge_Time("P129600Y")>;
```

The outer duration binding and the node's own unary applications retain
their separate original group owners. Only parent-owned unary groups on the
same node were moved; quoted or event-scoped properties in other owners stay
in those owners.

Shared identities remain intact: Aoguang and Sun Wukong each have one actual
character node, not an event-local copy. Temporary fear, body/form changes,
and quoted content keep their scoped relationship owners. Unrelated people
with the same surname remain distinct.

## Validation and limits

[angle_view_graph.py](../AI/Rel_test/angle_view_graph.py) validates this u+
subset, normalizes attached groups and exports role-labeled physical graphs.
It is a conversion/inspection helper, not the shared execution runtime or an
implementation of explicit-u notation.

```sh
.venv/bin/python -m unittest AI.Rel_test.test_angle_view_graph AI.Rel_test.test_west_named_views
```

The syntax rewrite is lossless relative to the preceding program, **not**
a claim that the original chapter conversion represented every detail of the
PDF. Earlier omissions of verse, doctrine, magical mechanisms and unresolved
identities are not silently filled in by changing syntax.

The earlier standalone [Chapter 1 program](./chapter_01.u+) is retained
unchanged as a separate older deliverable; this current-grammar conversion
applies to the combined Chapters 1–10 file.
