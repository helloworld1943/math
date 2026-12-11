"""Validate standalone and node/context-attached groups for graph inspection.

Implements the current u+ subset, not explicit-u notation or domain execution.
Both placements normalize to the same named application maps.
"""

from __future__ import annotations

from functools import lru_cache

from lark import Lark, Tree, UnexpectedInput

from AI.worlds import DEFAULT_REGISTRY, WorldRegistry

from .named_view_graph import Annotation, Application, Entity, NamedViewGraph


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
