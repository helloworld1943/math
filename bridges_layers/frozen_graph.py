"""The immutable product of grammar/build; evaluation state never lives here."""

from dataclasses import dataclass
import hashlib
import json
from types import MappingProxyType
from collections.abc import Mapping

from node import Context, Entity, GraphSnapshot, Node
from .x_syntax import Record


@dataclass(frozen=True)
class FrozenGraph:
    records: tuple[Record, ...]
    definitions: Mapping[str, Record]
    properties: Mapping[tuple[str, str], tuple[Record, ...]]
    owners: Mapping[str, str]
    by_subject: Mapping[str, tuple[Record, ...]]
    ordered_records: Mapping[tuple[str, str], tuple[Record, ...]]
    nodes: Mapping[str, Entity]
    fact_nodes: Mapping[int, Node]
    roles: Mapping[str, str]
    snapshot: GraphSnapshot
    goal: str
    structure_report: Mapping[str, int]
    fingerprint: str
    containers: Mapping[str, str | None]
    contexts: frozenset[str]
    structure_validated: bool = True

    def role(self, symbol: str) -> str:
        return self.roles[symbol]

    def describe(self) -> dict[str, object]:
        return {
            "frozen": True, "fingerprint": self.fingerprint,
            "entityNodes": len(self.nodes), "reqNodes": len(self.fact_nodes),
            "infrastructureNodes": 1, "graphNodes": len(self.snapshot.node_order),
            "boundary": "Only declared entities and Req facts plus the foundation root. "
                        "Evaluator calls, computed types, values, frames and traces are external state.",
        }

    def export(self) -> dict[str, object]:
        """Return a detached view of the actual frozen nodes and physical slots."""
        entities = {node: symbol for symbol, node in self.nodes.items()}
        facts = {node: self.records[index] for index, node in self.fact_nodes.items()}
        nodes = []
        for node in self.snapshot.node_order:
            outputs = [self.snapshot.get_output(node, slot).number
                       for slot in range(self.snapshot.get_output_count(node))]
            item = {"id": node.number, "outputs": outputs, "layer0Kind": node.kind}
            if node is self.snapshot.root:
                item.update(kind="root", label="Foundation root")
            elif node in entities:
                symbol = entities[node]
                item.update(kind="entity", label=symbol, symbol=symbol, role=self.roles[symbol],
                            line=min(row.line for row in self.by_subject[symbol]) if symbol in self.contexts
                                 else self.definitions[symbol].line,
                            isContext=isinstance(node, Context),
                            context=self.nodes[self.containers[symbol]].number if self.containers[symbol] else None)
            else:
                row = facts[node]
                item.update(
                    kind="requirement", label=row.name, predicate=row.name, line=row.line, record=row.id,
                    subject=row.arguments[0].name,
                    arguments=[{"node": self.nodes[arg.name].number, "symbol": arg.name}
                               if hasattr(arg, "name") else {"value": arg} for arg in row.arguments],
                    argumentSlots=[outputs.index(self.nodes[arg.name].number)
                                   if hasattr(arg, "name") else None for arg in row.arguments],
                    context=self.nodes[row.context].number if row.context else None,
                )
            nodes.append(item)
        return {"fingerprint": self.fingerprint, "root": self.snapshot.root.number,
                "nodes": nodes, "edges": sum(len(node["outputs"]) for node in nodes)}


def freeze(model) -> FrozenGraph:
    if not model.structure_validated:
        raise ValueError("Cannot freeze before successful grammar validation")
    # Copy every mutable index, including its values, so the builder cannot mutate
    # the evaluator's view through a retained list or dictionary.
    proxy = lambda values: MappingProxyType(dict(values))
    records = tuple(model.records)
    graph_data = [
        (node.number, node.kind, node.value.hex() if node.value is not None else None,
         [model.snapshot.get_output(node, slot).number
          for slot in range(model.snapshot.get_output_count(node))])
        for node in model.snapshot.node_order
    ]
    fingerprint = hashlib.sha256(json.dumps(graph_data, separators=(",", ":")).encode()).hexdigest()
    return FrozenGraph(
        records, proxy(model.definitions),
        proxy({key: tuple(value) for key, value in model.properties.items()}),
        proxy(model.owners), proxy({key: tuple(value) for key, value in model.by_subject.items()}),
        proxy({key: tuple(value) for key, value in model.ordered_records.items()}),
        proxy(model.nodes), proxy(model.fact_nodes),
        proxy({symbol: model.role(symbol) for symbol in model.definitions}),
        model.snapshot, model.goal, proxy(model.structure_report), fingerprint,
        proxy(model.containers),
        frozenset(symbol for symbol, node in model.nodes.items() if isinstance(node, Context)),
    )


def build_graph(text: str, *, schema=None) -> FrozenGraph:
    """Run the general grammar/build stage without importing any semantic/RT rules."""
    from .composition import COMPOSITION
    from .semantic_model import Model
    model = Model(text, schema=COMPOSITION if schema is None else schema)
    return freeze(model)
