# Missile story: readable program and node diagram

- [Named u+ program](./australia_china_missile_test.u+): meaningful identifiers,
  no comments, and the same 227 relation facts as the earlier numbered version.
  The renaming was checked for exact graph equivalence, including ownership,
  reference targets and member order.
- [Offline HTML diagram](./australia_china_missile_test.html): open directly in
  a browser. Shows the exact physical graph, with search, zoom,
  keyboard-selectable nodes, a slot inspector and the downloadable u+ source.

The HTML embeds the parsed graph and source; no server or external libraries
are required. The whole graph is shown by default: **515 physical nodes and
1,056 output-slot edges**, exported directly from `RelGraph.diagram()`.
This includes the global root, all entity/context nodes, all local reference
nodes, and all 227 relation-application nodes.

Every output slot is an individual arrow, labeled with its slot number and
role when selected (or when all labels are enabled). Ownership is explicitly
drawn. A relation argument targeting a local `ref` points to that reference,
not directly to its referent. The reference has a separate arrow to its
target. Distinct local references to the same entity remain separate nodes
with their own output-slot edges.

There are no curated overview nodes, inferred summary links, shortened
relation names or collapsed references. Colors indicate structural node
kinds only. Layout columns follow topological ranks of the actual output
graph; placement adds no graph relationships.

Because the graph is large, use search and **Next match** (or Enter) to jump
to a node at readable zoom. Selecting a node highlights its exact incoming
and outgoing edges. **Exact neighborhood** shows an explicitly labeled
subset of physical nodes and original links, never a collapsed projection.
**Whole graph** restores every node and edge. Search highlights matches
without filtering out nodes. The inspector exposes every numbered output
slot, reference target, owner and incoming link.

Names are reading aids, not additional assertions.
The diagram does not repair the fixed vocabulary's inability to
express ICBM, unarmed, nuclear-warhead or WMD distinctions precisely.
Neither the u+ program nor any relation definitions were changed when
replacing the simplified visualization with this exact physical graph.

After editing the program, refresh the embedded HTML data from the repository
root:

```sh
.venv/bin/python -m AI.Rel_test.build_missile_diagram
.venv/bin/python -m unittest AI.Rel_test.test_missile_diagram
```

The page's source SHA-256 identifies the exact program used to generate it.
