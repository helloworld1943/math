# Missile-story partial-role experiment

[australia_china_missile_test.u+](./australia_china_missile_test.u+) is now a
best-effort regeneration using the current [merge declarations](../Rel/merge/)
and [new meta-grammar](../grammar-meta.txt).
It has meaningful identifiers, no comments, no reference declarations,
partial named-role bindings and six noncreating views.

**No `.rel` definition was added, removed or edited during regeneration.**
Hashes of all 32 definition files were compared before and after the task.

## Size comparison

| Measure | Previous program | Regenerated program |
|---|---:|---:|
| Lines | 396 | 157 |
| UTF-8 bytes | 24,890 | 9,715 |
| Entities/contexts including root | 288 | 79 |
| Explicit reference nodes | 143 | 0 |
| Relation applications | 227 | 176 |
| Physical nodes | 515 | 255 |
| Physical output-slot edges | 1,056 | 514 |

The new program has 123 unary applications and 53 canonical multi-role maps.
The physical counts are verified by the annotated/view diagram reader,
**not the shared execution runtime**. Views add no physical nodes.

**This is not a lossless compression.** Some savings come from removing
reference/wrapper structure; others come from leaving known roles unbound
because the new locality rules cannot express their links.

## What remains represented

- AFP reports article content.
- A Chinese-government test and submarine firing share the original missile
  inside a single launch context.
- The launch is in July of the unspecified reference year and is preceded
  by a treaty signing.
- The historical test collection has count two; its interval duration is
  greater than forty years.
- A dummy model is part of the actual missile, selected without a proxy.
- The missile's designed payload-flight content remains hypothetical.
- Document-reported Australian belief remains uncertain; no missing tester
  is invented to complete the suspected test.
- Routine training is a quoted classification, not a global launch property.
- Internal characterization, officials' writing and the two ministers'
  statements have separate content scopes.
- Richard Marles and Penny Wong are bound directly as speakers of their
  respective statements.

## Information not preserved as explicit links

Removing references while retaining strict descendant-only role targets
prevents shared participants from appearing in independent event and
quotation contexts. In particular:

1. Australia is identified in the assessment, but cannot also be bound to the
   separate treaty-signatory group. The signing's full participant membership
   is therefore incomplete.
2. The launch's Chinese government and missile cannot fill roles in the
   independent suspicion and quoted test descriptions. Those roles remain
   unspecified; there are no duplicate country/government proxies.
3. China's quoted routine-training statement cannot bind its speaker to the
   Chinese-government node in the launch scope.
4. Internal and public descriptions are not coreference-linked to the
   original launch/missile. Category and hypothetical-content nodes do not
   assert that they are the same actual entities.
5. AFP's possession of the documents, publication/provenance connections,
   disclosure-law connection to the particular release, and department/
   officials membership links are incomplete or absent.
6. The approximately 90-minute duration remains, but cannot be attached to
   the particular signing/launch endpoints. The limited warning is about the
   launch, but its before-launch ordering is not retained.
7. The suspected test is not linked temporally to the actual launch. The
   prior test's membership in the historical collection is retained, but
   its temporal placement inside that collection's interval is not explicit.
8. The officials' statement retains a hypothetical action opposing peace.
   The parallel stability condition remains present but is not bound to a
   second `Prevents` tuple on the same anchor, which the grammar forbids.
   The repeated communication cannot bind the same officials or China from
   their separate contexts.
9. The one-million-meter threshold and its numerical comparison, present in
   the previous program, are omitted. The hypothetical flight retains a
   structurally expressed long distance instead.

The unchanged vocabulary still cannot precisely encode unarmed ICBMs,
nuclear-capable missiles, nuclear warheads, WMD classification, or freedom
of information as a specific legal category. The new program does not put
those concepts into name strings or manufacture new relations.

## Validation boundary

The [diagram reader](./view_graph.py) validates annotated declarations and
view selector rows against the registered signatures. It checks existing
paths, context-only anchors, view parent placement, descendant selection,
each view's direct-child witness, nonempty final maps, distinct participants,
payload permissions and compatible role/payload merging.

It normalizes compatible contributions before generating application nodes.
The graph has no proxy/reference nodes, no view nodes and no placeholders.
Every numbered output slot retains its role name; omitted roles are metadata
on the relation application and have no edges.

This is a diagram-focused reader for the annotated/view subset used here.
It explicitly rejects unsupported explicit application notation. It does
not implement domain execution, inference, or the complete new grammar's
u/expanded-u+ notation. The shared execution parser remains unchanged.

## Current HTML and rebuild

The [HTML page](./australia_china_missile_test.html) now contains **only the
current program and its normalized graph**. The historical embedded source,
graph, reference-node rendering and snapshot banner have been removed.

It displays all 255 nodes and 514 edges by default, with search, zoom,
keyboard selection, an exact neighborhood subset, output-slot inspection
and source download. The inspector lists unbound roles without inventing
participants. Six views merge existing maps and allocate zero nodes.

Rebuild and validate from the repository root:

```sh
.venv/bin/python -m AI.Rel_test.build_missile_diagram
.venv/bin/python -m unittest AI.Rel_test.test_missile_diagram
```

The HTML is self-contained and offline. Its embedded source hash identifies
the current u+ program, and the graph fingerprint identifies the normalized
nodes and ordered output slots.

## Latest named views and shared chapter identities

The [combined Chapters 1–10 program](../../2west/chapters_01_10.u+) uses the
unified angle-header model: standalone `<name @Relations>` groups with
absolute selectors, plus context-attached headers that expand to the same
named groups. All relations, including unary ones, belong to a group.
Its shared characters, places and audited unique artifacts are declared once
and selected from separate event/content owners. Temporary properties remain
in those owners.

[angle_view_graph.py](./angle_view_graph.py) validates both current group
forms and exposes normalized role maps and physical graph data. It rejects
old keyword headers and standalone node annotations, checks direct-child-only
shorthand bindings, and preserves unrestricted absolute selectors for
standalone groups. It is a conversion/inspection helper, not a migration of
the shared execution runtime or the older missile diagram reader.
[named_view_graph.py](./named_view_graph.py) remains the reader for the
preceding spelling and is not the validator for the current chapter source.

The chapter rewrite preserves the ten ordered chapter contexts and separate
event occurrences. Aoguang, Sun Wukong, Subodhi, the Jade Emperor and other
identified recurring entities share their canonical nodes. Shared surnames
such as Li, Liu and Zhang are not sufficient to merge different people.
Name designations remain word nodes rather than duplicate people. The
staff's needle form and the Hong River king's fish/dragon forms use scoped
state descriptions of the same identity, not newly allocated copies.

The result has 4,548 entities/contexts including the root and 9,780 relation
applications. The angle-header rewrite retains those counts and the same
14,328 physical nodes and 27,464 edges while reducing source size to 546,518
bytes. See the [compaction notes](../../2west/README.md). Ambiguous identities
and distinct unnamed groups/objects are not automatically merged by type;
the existing limitations of the chapter translation remain.

```sh
.venv/bin/python -m unittest AI.Rel_test.test_angle_view_graph AI.Rel_test.test_west_named_views
```
