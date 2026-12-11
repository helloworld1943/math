"""Canonical angle-group u+ reader shared by graph conversion and Nod."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from functools import lru_cache

from lark import Lark, Tree, UnexpectedInput

from AI.worlds import DEFAULT_REGISTRY, Signature, WorldRegistry

RESERVED = frozenset({"global", "node", "view", "import", "Relation", "ref"})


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


GRAMMAR = r"""
start: import_stmt* "global" unordered
import_stmt: "import" NAME ";"
?entry: node_decl | context_decl | group
node_decl: "node" NAME annotation* group_header? ";"
context_decl: NAME annotation* group_header? body
group_header: "<" NAME annotation+ ">"
?body: unordered | ordered
unordered: "{" entry* "}"
ordered: "[" entry* "]"
group: group_header selector_body
selector_body: "{" selector* "}" | "[" selector* "]"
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


@lru_cache(maxsize=1)
def parser() -> Lark:
    return Lark(GRAMMAR, parser="lalr")


class AngleViewGraph(NamedViewGraph):
    def open_group(self, header: Tree, owner: str) -> dict[str, Application]:
        name = str(header.children[0])
        path = self.reserve(owner, name, "view")
        applications: dict[str, Application] = {}
        for annotation in self.annotations(list(header.children[1:])):
            if annotation.role is not None:
                raise ValueError("Group headers select relations, not participant roles")
            key = owner, name, annotation.relation
            application = self.applications.setdefault(
                key, Application(owner, name, annotation.relation, annotation.payload),
            )
            if annotation.payload is not None:
                if application.payload is not None and application.payload != annotation.payload:
                    raise ValueError(f"Conflicting payloads on {annotation.relation}")
                application.payload = annotation.payload
            applications[annotation.relation] = application
        self.views[path] = tuple(applications)
        return applications

    def bind_roles(self, target: str, annotations: list[Annotation],
                   headers: dict[str, Application], *, attached_child: bool = False) -> None:
        for annotation in annotations:
            if annotation.role is None:
                raise ValueError("Declarations and selectors accept role bindings only; use a named group")
            if annotation.relation not in headers:
                raise ValueError(f"No immediately owning group header for {annotation.relation}.{annotation.role}")
            signature = self.schema[annotation.relation]
            allowed = signature.roles[1:] if attached_child else signature.roles
            if annotation.role not in allowed:
                raise ValueError(f"Unknown or shorthand first-role binding {annotation.relation}.{annotation.role}")
            application = headers[annotation.relation]
            previous = application.bindings.get(annotation.role)
            if previous is not None and previous != target:
                raise ValueError(f"Conflicting role {annotation.relation}.{annotation.role}")
            application.bindings[annotation.role] = target
            self.check_targets(application)

    def standalone(self, entry: Tree, owner: str) -> None:
        header, body = entry.children
        applications = self.open_group(header, owner)
        for selector in body.children:
            target = self.resolve(selector.children[0])
            self.bind_roles(target, self.annotations(list(selector.children[1:])), applications)
        if any(not application.bindings for application in applications.values()):
            raise ValueError("Every standalone group relation must have a nonempty role map")

    def body(self, tree: Tree, owner: str, depth: int = 0,
             outer: dict[str, Application] | None = None) -> None:
        if depth > 80:
            raise ValueError("Context nesting exceeds 80 levels")
        for entry in tree.children:
            if entry.data == "group":
                self.standalone(entry, owner)
                continue
            name = str(entry.children[0])
            context = entry.data == "context_decl"
            body = entry.children[-1] if context else None
            kind = ("sequence" if body.data == "ordered" else "context") if context else "node"
            path = self.reserve(owner, name, kind)
            index = len(self.members[owner]) if self.entities[owner].kind == "sequence" else None
            self.entities[path] = Entity(owner, kind, index)
            self.members[owner].append(path)
            annotations = self.annotations([
                part for part in entry.children[1:]
                if isinstance(part, Tree) and part.data == "annotation"
            ])
            self.bind_roles(path, annotations, outer or {}, attached_child=True)
            group_headers = [part for part in entry.children if isinstance(part, Tree)
                             and part.data == "group_header"]
            headers = self.open_group(group_headers[0], owner) if group_headers else {}
            for application in headers.values():
                signature = self.schema[application.relation]
                if not context and len(signature.roles) != 1:
                    raise ValueError("Ordinary-node attachments accept unary headers only")
                application.bindings[signature.roles[0]] = path
                self.check_targets(application)
            if context:
                self.members[path] = []
                # Only this directly owning attached group is visible to child
                # declaration suffixes; no outer-header capture through nesting.
                self.body(body, path, depth + 1, headers)

    def diagram(self) -> dict:
        result = super().diagram()
        result["grammarModel"] = "angle-relationship-groups"
        return result


def parse_angle_view_graph(source: str, registry: WorldRegistry = DEFAULT_REGISTRY) -> AngleViewGraph:
    if len(source) > 12_000_000:
        raise ValueError("Source exceeds 12 million characters")
    try:
        tree = parser().parse(source)
    except UnexpectedInput as error:
        raise ValueError(f"Invalid angle-group u+ at line {error.line}, column {error.column}") from error
    imports = tuple(dict.fromkeys(str(part.children[0]) for part in tree.children
                                 if part.data == "import_stmt"))
    bundle = registry.bundle(imports)
    graph = AngleViewGraph({name: signature for name, signature in bundle.signatures.items()
                            if name in bundle.public}, imports)
    graph.body(tree.children[-1], "global")
    return graph
