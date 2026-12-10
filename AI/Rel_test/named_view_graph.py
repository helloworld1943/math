"""Read the named-view u+ subset for conversion checks and graph inspection.

This module implements annotated ordinary nodes, bare contexts and named
views. Explicit-u notation and domain execution are outside its scope.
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
context_decl: NAME body
?body: unordered | ordered
unordered: "{" entry* "}"
ordered: "[" entry* "]"
view: "view" NAME annotation+ view_body
view_body: "{" selector* "}" | "[" selector* "]"
selector: absolute_path annotation+ ";"
annotation: "@" NAME role? payload?
role: "." NAME
payload: "(" STRING ")"
absolute_path: "global" ("." NAME)*
NAME: /[A-Za-z_][A-Za-z0-9_]*/
STRING: /"(?:[^"\\\x00-\x1f]|\\.)*"/
%import common.WS
%ignore WS
%ignore /\/\/[^\n]*/
%ignore /(?s:\/\*.*?\*\/)/
"""
RESERVED = frozenset({"global", "node", "view", "import", "Relation", "ref"})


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
    relation: str
    role: str | None = None
    payload: str | None = None


@dataclass
class Application:
    owner: str
    view: str | None
    relation: str
    payload: str | None
    bindings: dict[str, str] = field(default_factory=dict)


class NamedViewGraph:
    def __init__(self, schema: dict[str, Signature], imports: tuple[str, ...]) -> None:
        self.schema = schema
        self.imports = imports
        self.entities = {"global": Entity("", "context")}
        self.members: dict[str, list[str]] = {"global": []}
        self.views: dict[str, tuple[str, ...]] = {}
        self.applications: dict[tuple, Application] = {}
        self.names: dict[str, str] = {"global": "context"}

    def reserve(self, owner: str, name: str, kind: str) -> str:
        if name in RESERVED:
            raise ValueError(f"Reserved declaration name {name}")
        path = owner + "." + name
        if path in self.names:
            raise ValueError(f"Duplicate node/context/view name {path}")
        self.names[path] = kind
        return path

    def annotations(self, trees: list[Tree]) -> list[Annotation]:
        result = []
        for tree in trees:
            relation = str(tree.children[0])
            if relation not in self.schema:
                raise ValueError(f"Unregistered or unimported relation {relation}")
            role = payload = None
            for part in tree.children[1:]:
                if part.data == "role":
                    role = str(part.children[0])
                else:
                    payload = json.loads(str(part.children[0]))
                    payload.encode("utf-8")
            if payload is not None and (role is not None or not self.schema[relation].payload):
                raise ValueError(f"Invalid payload on {relation}" + (f".{role}" if role else ""))
            result.append(Annotation(relation, role, payload))
        return result

    def resolve(self, tree: Tree) -> str:
        path = ".".join(("global", *map(str, tree.children)))
        if path not in self.entities:
            raise ValueError(f"Unknown, forward or non-entity selector {path}")
        return path

    def check_targets(self, application: Application) -> None:
        targets = list(application.bindings.values())
        if application.owner in targets:
            raise ValueError(f"Application cannot target its owner: {application.relation}")
        if len(targets) != len(set(targets)):
            raise ValueError(f"Different roles target the same node: {application.relation}")

    def view(self, tree: Tree, owner: str) -> None:
        name = str(tree.children[0])
        path = self.reserve(owner, name, "view")
        annotations = self.annotations(list(tree.children[1:-1]))
        headers: dict[str, Application] = {}
        for annotation in annotations:
            if annotation.role is not None:
                raise ValueError("View headers cannot bind a role")
            key = owner, name, annotation.relation
            application = self.applications.setdefault(
                key, Application(owner, name, annotation.relation, annotation.payload),
            )
            if annotation.payload is not None:
                if application.payload is not None and application.payload != annotation.payload:
                    raise ValueError(f"Conflicting payloads on {annotation.relation}")
                application.payload = annotation.payload
            headers[annotation.relation] = application
        self.views[path] = tuple(headers)
        body = tree.children[-1]
        for selector in body.children:
            target = self.resolve(selector.children[0])
            rows = self.annotations(list(selector.children[1:]))
            for annotation in rows:
                if annotation.role is None:
                    raise ValueError("Selector annotations must explicitly bind a declared role")
                if annotation.relation not in headers:
                    raise ValueError(f"Role has no header in this view: {annotation.relation}")
                if annotation.role not in self.schema[annotation.relation].roles:
                    raise ValueError(f"Unknown role {annotation.relation}.{annotation.role}")
                application = headers[annotation.relation]
                previous = application.bindings.get(annotation.role)
                if previous is not None and previous != target:
                    raise ValueError(f"Conflicting role {annotation.relation}.{annotation.role}")
                application.bindings[annotation.role] = target
                self.check_targets(application)
        for application in headers.values():
            if not application.bindings:
                raise ValueError(f"Empty final role map {application.relation} in {path}")

    def body(self, tree: Tree, owner: str, depth: int = 0) -> None:
        if depth > 80:
            raise ValueError("Context nesting exceeds 80 levels")
        for entry in tree.children:
            if entry.data == "view":
                self.view(entry, owner)
                continue
            name = str(entry.children[0])
            context = entry.data == "context_decl"
            body = entry.children[-1] if context else None
            kind = ("sequence" if body.data == "ordered" else "context") if context else "node"
            path = self.reserve(owner, name, kind)
            index = len(self.members[owner]) if self.entities[owner].kind == "sequence" else None
            self.entities[path] = Entity(owner, kind, index)
            self.members[owner].append(path)
            if context:
                self.members[path] = []
                self.body(body, path, depth + 1)
            else:
                for annotation in self.annotations(list(entry.children[1:])):
                    signature = self.schema[annotation.relation]
                    if annotation.role is not None or len(signature.roles) != 1:
                        raise ValueError("Ordinary node declarations accept only unary application annotations")
                    key = owner, None, annotation.relation, path, annotation.payload
                    self.applications.setdefault(key, Application(
                        owner, None, annotation.relation, annotation.payload,
                        {signature.roles[0]: path},
                    ))

    def diagram(self) -> dict:
        ids = {path: index for index, path in enumerate(self.entities)}
        nodes = []
        for path, entity in self.entities.items():
            parent = ids[entity.parent] if entity.parent else None
            nodes.append({
                "id": ids[path], "position": ids[path],
                "kind": "root" if path == "global" else "entity",
                "entityKind": entity.kind, "isContext": entity.context,
                "symbol": path, "label": path.split(".")[-1], "context": parent,
                "memberIndex": entity.member_index,
                "outputs": [parent] if parent is not None else [],
                "outputRoles": ["owner"] if parent is not None else [],
            })
        for application in self.applications.values():
            signature = self.schema[application.relation]
            args = [
                {"role": role, "path": application.bindings[role],
                 "target": ids[application.bindings[role]]}
                for role in signature.roles if role in application.bindings
            ]
            identity = len(nodes)
            nodes.append({
                "id": identity, "position": identity, "kind": "relation",
                "label": application.relation, "owner": application.owner,
                "view": application.view, "payload": application.payload,
                "context": ids[application.owner], "arguments": args,
                "signatureRoles": list(signature.roles),
                "unboundRoles": [role for role in signature.roles if role not in application.bindings],
                "outputs": [ids[application.owner], *(arg["target"] for arg in args)],
                "outputRoles": ["owner", *(arg["role"] for arg in args)],
            })
        fingerprint = hashlib.sha256(json.dumps(nodes, sort_keys=True).encode()).hexdigest()
        return {
            "root": ids["global"], "nodes": nodes,
            "edges": sum(len(node["outputs"]) for node in nodes),
            "views": len(self.views), "grammarModel": "named-relationship-views",
            "fingerprint": fingerprint,
        }


def parse_named_view_graph(source: str, registry: WorldRegistry = DEFAULT_REGISTRY) -> NamedViewGraph:
    if len(source) > 12_000_000:
        raise ValueError("Source exceeds 12 million characters")
    try:
        tree = parser().parse(source)
    except UnexpectedInput as error:
        raise ValueError(f"Invalid named-view u+ at line {error.line}, column {error.column}") from error
    imports = tuple(dict.fromkeys(str(part.children[0]) for part in tree.children
                                 if part.data == "import_stmt"))
    bundle = registry.bundle(imports)
    graph = NamedViewGraph({name: signature for name, signature in bundle.signatures.items()
                            if name in bundle.public}, imports)
    graph.body(tree.children[-1], "global")
    return graph
