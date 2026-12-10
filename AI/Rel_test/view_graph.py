"""Read annotated/view u+ for diagram generation, without executing domain rules.

Explicit application notation is intentionally outside this diagram reader's
supported subset. The shared language runtime is not changed by this module.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from functools import lru_cache

from lark import Lark, Tree, UnexpectedInput

from AI.worlds import DEFAULT_REGISTRY, Signature, WorldRegistry


GRAMMAR = r"""
start: import_stmt* "global" unordered
import_stmt: "import" NAME ";"
?entry: node_decl | context_decl | view
node_decl: "node" NAME annotation* ";"
context_decl: NAME annotation* body
?body: unordered | ordered
unordered: "{" entry* "}"
ordered: "[" entry* "]"
view: "view" path annotation+ view_body
view_body: "{" selector* "}" | "[" selector* "]"
selector: path annotation+ ";"
annotation: "@" NAME role? payload?
role: "." NAME
payload: "(" STRING ")"
path: "."? NAME ("." NAME)*
NAME: /[A-Za-z_][A-Za-z0-9_]*/
STRING: /"(?:[^"\\\x00-\x1f]|\\.)*"/
%import common.WS
%ignore WS
%ignore /\/\/[^\n]*/
%ignore /(?s:\/\*.*?\*\/)/
"""


@lru_cache(maxsize=1)
def parser() -> Lark:
    return Lark(GRAMMAR, parser="lalr")


@dataclass(frozen=True)
class Entity:
    parent: str
    kind: str
    member_index: int | None = None

    @property
    def context(self) -> bool:
        return self.kind in {"context", "sequence"}


@dataclass(frozen=True)
class Annotation:
    name: str
    role: str | None = None
    payload: str | None = None


@dataclass
class Application:
    owner: str
    name: str
    anchor: str
    payload: str | None
    bindings: dict[str, str] = field(default_factory=dict)


class ViewGraph:
    def __init__(self, schema: dict[str, Signature], imports: tuple[str, ...]) -> None:
        self.schema = schema
        self.imports = imports
        self.entities = {"global": Entity("", "context")}
        self.members: dict[str, list[str]] = {"global": []}
        self.applications: dict[tuple, Application] = {}
        self.views = 0

    def annotations(self, trees: list[Tree]) -> list[Annotation]:
        annotations = []
        for tree in trees:
            name = str(tree.children[0])
            if name not in self.schema:
                raise ValueError(f"Unregistered or unimported relation {name}")
            role = payload = None
            for part in tree.children[1:]:
                if not isinstance(part, Tree):
                    raise ValueError("Invalid annotation")
                if part.data == "role":
                    role = str(part.children[0])
                else:
                    payload = json.loads(str(part.children[0]))
                    payload.encode("utf-8")
            if payload is not None and (role is not None or not self.schema[name].payload):
                raise ValueError(f"Payload not allowed on {name}" + (f".{role}" if role else ""))
            annotations.append(Annotation(name, role, payload))
        return annotations

    def headers(self, target: str, annotations: list[Annotation]) -> dict[str, Application]:
        headers = {}
        owner = self.entities[target].parent
        for annotation in annotations:
            if annotation.role is not None:
                continue
            signature = self.schema[annotation.name]
            if len(signature.roles) == 1:
                key = owner, annotation.name, target, annotation.payload
                self.applications.setdefault(
                    key, Application(owner, annotation.name, target, annotation.payload),
                )
                continue
            if target == "global" or not self.entities[target].context:
                raise ValueError(f"{annotation.name} needs a non-root context anchor")
            key = target, annotation.name
            application = self.applications.setdefault(
                key, Application(owner, annotation.name, target, annotation.payload),
            )
            if annotation.payload is not None:
                if application.payload is not None and application.payload != annotation.payload:
                    raise ValueError(f"Conflicting payloads on {annotation.name} at {target}")
                application.payload = annotation.payload
            headers[annotation.name] = application
        return headers

    def bind(self, anchor: str, headers: dict[str, Application],
             target: str, annotations: list[Annotation]) -> None:
        for annotation in annotations:
            if annotation.role is None:
                continue
            if annotation.name not in headers:
                raise ValueError(f"{annotation.name}.{annotation.role} has no immediately owning header")
            signature = self.schema[annotation.name]
            if annotation.role not in signature.roles[1:]:
                raise ValueError(f"Unknown or first-role binding {annotation.name}.{annotation.role}")
            if not target.startswith(anchor + "."):
                raise ValueError(f"{target} must be a proper descendant of {anchor}")
            application = headers[annotation.name]
            previous = application.bindings.get(annotation.role)
            if previous is not None and previous != target:
                raise ValueError(f"Conflicting role {annotation.name}.{annotation.role}")
            if any(role != annotation.role and existing == target
                   for role, existing in application.bindings.items()):
                raise ValueError(f"Different roles of {annotation.name} target the same node")
            application.bindings[annotation.role] = target

    def resolve(self, tree: Tree, base: str) -> str:
        path = ".".join(map(str, tree.children))
        target = path if path == "global" or path.startswith("global.") else base + "." + path
        if target not in self.entities:
            raise ValueError(f"Unknown or forward target {target}")
        return target

    def view(self, tree: Tree, owner: str) -> None:
        path, *remaining = tree.children
        if not isinstance(path, Tree) or not isinstance(remaining[-1], Tree):
            raise ValueError("Invalid view")
        target = self.resolve(path, owner)
        if not self.entities[target].context or self.entities[target].parent != owner:
            raise ValueError(f"View must occur in the selected non-root context's parent: {target}")
        header_trees = [part for part in remaining[:-1] if isinstance(part, Tree)]
        annotations = self.annotations(header_trees)
        if any(annotation.role is not None for annotation in annotations):
            raise ValueError("View headers cannot bind participant roles")
        headers = self.headers(target, annotations)
        witnesses = {name: False for name in headers}
        body = remaining[-1]
        for selector in body.children:
            if not isinstance(selector, Tree) or not isinstance(selector.children[0], Tree):
                raise ValueError("Invalid selector")
            selected = self.resolve(selector.children[0], target)
            if not selected.startswith(target + "."):
                raise ValueError("View selectors must select proper descendants")
            rows = self.annotations([part for part in selector.children[1:] if isinstance(part, Tree)])
            if any(annotation.role is None for annotation in rows):
                raise ValueError("View rows bind roles only; no unary applications")
            self.bind(target, headers, selected, rows)
            for annotation in rows:
                if self.entities[selected].parent == target:
                    witnesses[annotation.name] = True
        for name, witnessed in witnesses.items():
            if not witnessed:
                raise ValueError(f"View lacks its own direct-child witness for {name} at {target}")
        self.views += 1

    def body(self, tree: Tree, owner: str, headers: dict[str, Application], depth: int = 0) -> None:
        if depth > 80:
            raise ValueError("Context nesting exceeds 80 levels")
        for entry in tree.children:
            if not isinstance(entry, Tree):
                raise ValueError("Invalid declaration")
            if entry.data == "view":
                self.view(entry, owner)
                continue
            name = str(entry.children[0])
            if name in {"global", "node", "view", "ref", "import", "Relation"}:
                raise ValueError(f"Reserved declaration name {name}")
            target = owner + "." + name
            if target in self.entities:
                raise ValueError(f"Duplicate declaration {target}")
            context = entry.data == "context_decl"
            body = entry.children[-1] if context else None
            kind = ("sequence" if isinstance(body, Tree) and body.data == "ordered"
                    else "context") if context else "node"
            member_index = len(self.members[owner]) if self.entities[owner].kind == "sequence" else None
            self.entities[target] = Entity(owner, kind, member_index)
            self.members[owner].append(target)
            if context:
                self.members[target] = []
            annotation_trees = [part for part in entry.children[1:]
                                if isinstance(part, Tree) and part.data == "annotation"]
            annotations = self.annotations(annotation_trees)
            self.bind(owner, headers, target, annotations)
            own = self.headers(target, annotations)
            if isinstance(body, Tree):
                self.body(body, target, own, depth + 1)

    def validate(self) -> None:
        for application in self.applications.values():
            if len(self.schema[application.name].roles) == 1:
                continue
            if not application.bindings:
                raise ValueError(f"Empty final multi-role map {application.name} at {application.anchor}")
            if not any(self.entities[target].parent == application.anchor
                       for target in application.bindings.values()):
                raise ValueError(f"No direct-child witness for {application.name}")

    def diagram(self) -> dict:
        nodes = []
        ids = {path: index for index, path in enumerate(self.entities)}
        for path, entity in self.entities.items():
            owner = ids[entity.parent] if entity.parent else None
            nodes.append({
                "id": ids[path], "position": ids[path], "kind": "root" if path == "global" else "entity",
                "entityKind": entity.kind, "isContext": entity.context,
                "label": path.split(".")[-1], "symbol": path,
                "context": owner, "memberIndex": entity.member_index,
                "outputs": [] if owner is None else [owner],
                "outputRoles": [] if owner is None else ["owner"],
            })
        for application in self.applications.values():
            signature = self.schema[application.name]
            arguments = [
                {"role": signature.roles[0], "target": ids[application.anchor], "path": application.anchor},
                *({"role": role, "target": ids[application.bindings[role]], "path": application.bindings[role]}
                  for role in signature.roles[1:] if role in application.bindings),
            ]
            identity = len(nodes)
            outputs = [ids[application.owner], *(argument["target"] for argument in arguments)]
            if len(outputs) != len(set(outputs)):
                raise ValueError(f"Physical targets must be distinct for {application.name}")
            nodes.append({
                "id": identity, "position": identity, "kind": "relation",
                "label": application.name, "isContext": False,
                "context": ids[application.owner], "owner": application.owner,
                "anchor": application.anchor, "payload": application.payload,
                "arguments": arguments,
                "signatureRoles": list(signature.roles),
                "unboundRoles": [role for role in signature.roles[1:] if role not in application.bindings],
                "subject": ", ".join(f"{argument['role']}={argument['path'].split('.')[-1]}" for argument in arguments),
                "outputs": outputs, "outputRoles": ["owner", *(argument["role"] for argument in arguments)],
            })
        fingerprint = hashlib.sha256(json.dumps(nodes, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
        return {
            "root": ids["global"], "nodes": nodes,
            "edges": sum(len(node["outputs"]) for node in nodes),
            "fingerprint": fingerprint, "views": self.views,
            "grammarModel": "partial-role-views",
            "description": "Normalized annotated/view u+ graph; views allocate no nodes; unspecified roles allocate no slots.",
        }


def parse_view_graph(source: str, registry: WorldRegistry = DEFAULT_REGISTRY) -> ViewGraph:
    if len(source) > 12_000_000:
        raise ValueError("Diagram source exceeds 12 million characters")
    try:
        tree = parser().parse(source)
    except UnexpectedInput as error:
        raise ValueError(f"Unsupported or invalid annotated/view u+ at line {error.line}, column {error.column}") from error
    imports = tuple(dict.fromkeys(str(part.children[0]) for part in tree.children
                                 if isinstance(part, Tree) and part.data == "import_stmt"))
    bundle = registry.bundle(imports)
    graph = ViewGraph({name: signature for name, signature in bundle.signatures.items()
                       if name in bundle.public}, imports)
    body = tree.children[-1]
    if not isinstance(body, Tree):
        raise ValueError("Missing global body")
    graph.body(body, "global", {})
    graph.validate()
    return graph
