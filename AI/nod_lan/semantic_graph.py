"""Rel graph core: named angle groups, partial roles and explicit ownership."""

from __future__ import annotations

import json
import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from typing import Mapping

from lark import Lark, Tree, UnexpectedInput

from node import Graph
from nod.language import LanguageError
from AI.worlds import DEFAULT_REGISTRY, Signature, WorldRegistry, split_name


MAX_TEXT = 12_000_000
MAX_ENTITIES = 150_000
MAX_RELATIONS = 1_000_000


def fail(message: str) -> LanguageError:
    return LanguageError("rel", message)


def signatures() -> dict[str, Signature]:
    return dict(DEFAULT_REGISTRY.bundle(("Core",)).signatures)


@dataclass(frozen=True)
class Entity:
    parent: str
    kind: str

    @property
    def context(self) -> bool:
        return self.kind in {"context", "sequence"}


@dataclass(frozen=True)
class Relation:
    owner: str
    name: str
    arguments: tuple[str, ...]
    payload: str | None = None
    roles: tuple[str, ...] = ()
    group: str = ""


class RelGraph:
    def __init__(self, schema: Mapping[str, Signature] | None = None, *,
                 imports: tuple[str, ...] | None = None, registry: WorldRegistry = DEFAULT_REGISTRY) -> None:
        self.registry = registry
        if schema is None:
            bundle = registry.bundle(("Core",) if imports is None else imports)
            self.schema = dict(bundle.signatures)
            self.imports, self.source_names, self.rule_texts = bundle.imports, bundle.public, bundle.rules
        else:
            self.schema = dict(schema)
            self.imports = tuple(dict.fromkeys(split_name(name)[0] for name in schema)) if imports is None else imports
            self.source_names = frozenset(name for name in schema if split_name(name)[0] in self.imports)
            self.rule_texts = ()
        self.entities = {"global": Entity("", "context")}
        self.members: dict[str, list[str]] = {"global": []}
        self.relations: dict[Relation, None] = {}
        self.derived: dict[Relation, str] = {}
        self._names: dict[tuple[str, str], int] = {}
        self.groups: dict[tuple[str, str], None] = {}

    def declare(self, parent: str, name: str, kind: str = "node", *, fresh: bool = False) -> str:
        if len(self.entities) >= MAX_ENTITIES:
            raise LanguageError("limit", "Too many Rel entities")
        if parent not in self.entities or not self.entities[parent].context:
            raise fail("Every entity needs an existing owner context")
        if kind not in {"node", "context", "sequence"}:
            raise fail(f"Unknown entity kind {kind}")
        if fresh:
            name = re.sub(r"[^A-Za-z0-9_]", "_", name) or "value"
            if name[0].isdigit() or name in {"global", "node", "ref", "view", "import", "Relation"}:
                name = "_" + name
            base = name
            while parent + "." + name in self.entities or (parent, name) in self.groups:
                key = parent, base
                self._names[key] = self._names.get(key, 1) + 1
                name = f"{base}_{self._names[key]}"
        elif not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) or name in {"global", "node", "view", "import", "Relation", "ref"}:
            raise fail(f"Invalid or reserved local name {name!r}")
        path = parent + "." + name
        if path in self.entities or (parent, name) in self.groups:
            raise fail(f"Duplicate local declaration {path}")
        self.entities[path] = Entity(parent, kind)
        self.members[parent].append(path)
        if kind in {"context", "sequence"}:
            self.members[path] = []
        return path

    def resolve(self, owner: str, path: str) -> str:
        identity = path if path == "global" or path.startswith("global.") else owner + "." + path
        if identity not in self.entities:
            raise fail(f"Unknown or forward target {path} in {owner}; nonlocal paths must start with global")
        return identity

    def add(self, owner: str, name: str, *arguments: str, payload: str | None = None,
            reason: str = "", roles: tuple[str, ...] | None = None, group: str = "") -> bool:
        signature = self.schema.get(name)
        if signature is None:
            raise fail(f"Unregistered relation {name}; legacy Req_ is not accepted")
        bound_roles = signature.roles if roles is None else roles
        if (not bound_roles or len(bound_roles) != len(arguments)
                or len(set(bound_roles)) != len(bound_roles)
                or any(role not in signature.roles for role in bound_roles)
                or payload is not None and not signature.payload):
            raise fail(f"{name} requires roles {signature.roles}" + (" and permits val|" if signature.payload else " without a payload"))
        if owner not in self.entities or not self.entities[owner].context:
            raise fail("A relation owner must be an existing context")
        if any(arg not in self.entities for arg in arguments):
            raise fail(f"{name} targets an undeclared entity")
        if len(set((owner, *arguments))) != len(arguments) + 1:
            raise fail(f"{name}: owner and argument targets must be pairwise distinct")
        if payload is not None:
            try:
                payload.encode("utf-8")
            except UnicodeEncodeError as error:
                raise fail("Relation payloads require valid Unicode scalar values") from error
        bindings = dict(zip(bound_roles, arguments))
        ordered_roles = tuple(role for role in signature.roles if role in bindings)
        ordered_args = tuple(bindings[role] for role in ordered_roles)
        if not group:
            existing = next((rel for rel in self.relations
                             if (rel.owner, rel.name, rel.arguments, rel.payload, rel.roles)
                             == (owner, name, ordered_args, payload, ordered_roles)), None)
            if existing is not None:
                return False
            base = ("d_" + hashlib.sha256(json.dumps(
                [owner, name, ordered_args, payload, ordered_roles], ensure_ascii=True,
            ).encode()).hexdigest()[:20]) if reason else "g_" + ordered_args[0].rsplit(".", 1)[-1]
            group = base
            suffix = 2
            while owner + "." + group in self.entities or (owner, group) in self.groups:
                group = f"{base}_{suffix}"
                suffix += 1
        if owner + "." + group in self.entities:
            raise fail(f"Group name collides with entity: {owner}.{group}")
        relation = Relation(owner, name, ordered_args, payload, ordered_roles, group)
        previous = next((rel for rel in self.relations
                         if (rel.owner, rel.group, rel.name) == (owner, group, name)), None)
        if previous is not None and previous != relation:
            raise fail(f"Conflicting normalized group {group} / {name}")
        if relation in self.relations:
            return False
        if len(self.relations) >= MAX_RELATIONS:
            raise LanguageError("limit", "Too many Rel applications")
        self.relations[relation] = None
        self.groups[owner, group] = None
        if reason:
            self.derived[relation] = reason
        return True

    def add_source(self, owner: str, name: str, *arguments: str, payload: str | None = None) -> None:
        split_name(name)
        if name not in self.source_names:
            raise fail(f"{name} is unavailable: import its exact world explicitly")
        self.add(owner, name, *arguments, payload=payload)

    def add_source_map(self, owner: str, name: str, group: str,
                       bindings: Mapping[str, str], payload: str | None = None) -> None:
        split_name(name)
        if name not in self.source_names:
            raise fail(f"{name} is unavailable: import its exact world explicitly")
        signature = self.schema[name]
        if any(role not in signature.roles for role in bindings):
            raise fail(f"Unknown role in {name}")
        roles = tuple(role for role in signature.roles if role in bindings)
        self.add(owner, name, *(bindings[role] for role in roles),
                 payload=payload, roles=roles, group=group)

    def local(self, relation: Relation) -> bool:
        return True

    def _physical(self):
        physical = Graph()
        handles = {"global": physical.root}
        applications = {}
        for path, entity in self.entities.items():
            if path == "global":
                continue
            targets = [handles[entity.parent]]
            create = physical.create_context if entity.context else physical.create_entity
            node = create(len(targets))
            for slot, target in enumerate(targets):
                physical.edit_link(node, slot, target)
            handles[path] = node
        for relation in sorted(self.relations, key=lambda rel: (
            rel.owner, rel.group, rel.name, rel.roles, rel.arguments,
            rel.payload is not None, rel.payload or "",
        )):
            targets = [handles[relation.owner], *(handles[arg] for arg in relation.arguments)]
            value = json.dumps([relation.name, relation.payload, relation.roles, relation.group], ensure_ascii=True).encode()
            node = physical.create_node(len(targets), value=value)
            for slot, target in enumerate(targets):
                physical.edit_link(node, slot, target)
            applications[relation] = node
        return physical.commit(), handles, applications

    def snapshot(self) -> dict[str, int]:
        result, _, _ = self._physical()
        return {"entities": len(self.entities) - 1, "relations": len(self.relations),
                "physicalNodes": len(result.node_order),
                "orderedContexts": sum(entity.kind == "sequence" for entity in self.entities.values())}

    def diagram(self) -> dict[str, object]:
        snapshot, handles, applications = self._physical()
        positions = {node: position for position, node in enumerate(snapshot.node_order)}
        sequence_indices = {
            member: index for owner, members in self.members.items()
            if self.entities[owner].kind == "sequence" for index, member in enumerate(members)
        }
        def outputs(node):
            return [snapshot.get_output(node, slot).number for slot in range(snapshot.get_output_count(node))]
        nodes = []
        for path, entity in self.entities.items():
            node = handles[path]
            nodes.append({
                "id": node.number, "position": positions[node],
                "kind": "root" if path == "global" else "entity",
                "entityKind": entity.kind, "isContext": entity.context,
                "label": path.rsplit(".", 1)[-1] + (" []" if entity.kind == "sequence" else ""),
                "symbol": path, "context": handles[entity.parent].number if entity.parent else None,
                "memberIndex": sequence_indices.get(path),
                "outputs": outputs(node), "outputRoles": [] if path == "global" else ["owner"],
                "layer0Kind": node.kind,
            })
        for relation, node in applications.items():
            roles = relation.roles
            nodes.append({
                "id": node.number, "position": positions[node], "kind": "relation",
                "label": relation.name, "isContext": False,
                "subject": ", ".join(f"{role}={target.rsplit('.', 1)[-1]}"
                                     for role, target in zip(roles, relation.arguments)),
                "context": handles[relation.owner].number, "owner": relation.owner,
                "payload": relation.payload,
                "view": relation.group,
                "group": relation.group,
                "boundRoles": list(roles),
                "signatureRoles": list(self.schema[relation.name].roles),
                "unboundRoles": [role for role in self.schema[relation.name].roles if role not in roles],
                "arguments": [{"role": role, "target": handles[target].number, "path": target}
                              for role, target in zip(roles, relation.arguments)],
                "outputs": outputs(node), "outputRoles": ["owner", *roles],
                "derived": relation in self.derived, "rule": self.derived.get(relation),
                "layer0Kind": node.kind,
            })
        fingerprint = hashlib.sha256(json.dumps(nodes, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
        return {"root": handles["global"].number, "nodes": nodes,
                "edges": sum(len(node["outputs"]) for node in nodes),
                "fingerprint": fingerprint,
                "description": "Expanded source graph: annotations are relation applications; no kernel or runtime nodes."}


    def render(self, *, annotated: bool = True, decorated: bool = False) -> str:
        selected = [rel for rel in self.relations if decorated or rel not in self.derived]
        groups = defaultdict(list)
        for relation in selected:
            groups[relation.owner, relation.group].append(relation)
        attached = {}
        if annotated:
            for key, relations in groups.items():
                targets = {rel.arguments[0] for rel in relations
                           if rel.roles and rel.roles[0] == self.schema[rel.name].roles[0]}
                if len(targets) != 1 or len(relations) != sum(
                    bool(rel.roles and rel.roles[0] == self.schema[rel.name].roles[0])
                    for rel in relations
                ):
                    continue
                target = next(iter(targets))
                entity = self.entities[target]
                if entity.parent != key[0] or target in attached:
                    continue
                if not entity.context and any(len(self.schema[rel.name].roles) != 1 for rel in relations):
                    continue
                if any(self.entities[arg].parent != target for rel in relations for arg in rel.arguments[1:]):
                    continue
                attached[target] = key
        attached_keys = set(attached.values())
        by_owner = defaultdict(list)
        for key in groups:
            if key not in attached_keys:
                by_owner[key[0]].append(key)

        def header(key):
            return "<" + key[1] + " " + " ".join(
                "@" + rel.name + ("" if rel.payload is None else "(" + json.dumps(rel.payload, ensure_ascii=True) + ")")
                for rel in groups[key]
            ) + ">"

        lines = [*("import " + name + ";" for name in self.imports), "", "global {"]
        declared = {"global"}
        emitted_groups = set()

        def emit_group(key, depth):
            pad = "  " * depth
            rows = defaultdict(list)
            for rel in groups[key]:
                for role, argument in zip(rel.roles, rel.arguments):
                    rows[argument].append("@" + rel.name + "." + role)
            body = [argument + " " + " ".join(annotations) + ";" for argument, annotations in rows.items()]
            single_line = pad + header(key) + " { " + " ".join(body) + " }"
            if annotated and len(single_line) <= 150:
                lines.append(single_line)
            else:
                lines.append(pad + header(key) + " {")
                lines.extend(pad + "  " + row for row in body)
                lines.append(pad + "}")
            emitted_groups.add(key)

        def ready_groups(owner, depth):
            for key in by_owner[owner]:
                if key not in emitted_groups and all(
                    argument in declared for rel in groups[key] for argument in rel.arguments
                ):
                    emit_group(key, depth)

        def walk(owner, depth, outer):
            pad = "  " * depth
            for identity in self.members[owner]:
                entity = self.entities[identity]
                declared.add(identity)
                name = identity.rsplit(".", 1)[-1]
                suffix = "".join(" @" + relation + "." + role for relation, role in outer.get(identity, []))
                key = attached.get(identity)
                roles = defaultdict(list)
                if key is not None:
                    suffix += " " + header(key)
                    for rel in groups[key]:
                        for role, argument in zip(rel.roles[1:], rel.arguments[1:]):
                            roles[argument].append((rel.name, role))
                if entity.context:
                    left, right = ("[", "]") if entity.kind == "sequence" else ("{", "}")
                    if not self.members[identity] and not by_owner[identity]:
                        lines.append(pad + name + suffix + " " + left + right)
                    else:
                        lines.append(pad + name + suffix + " " + left)
                        walk(identity, depth + 1, roles)
                        lines.append(pad + right)
                else:
                    lines.append(pad + "node " + name + suffix + ";")
                ready_groups(owner, depth)
            ready_groups(owner, depth)
        walk("global", 1, {})
        if emitted_groups != set(groups) - attached_keys:
            raise fail("Graph cannot be serialized without a forward selector in its owning context")
        lines.append("}")
        result = "\n".join(lines) + "\n"
        if len(result) > MAX_TEXT:
            raise LanguageError("limit", "Rel graph exceeds text limit")
        return result

    def explicit_u(self) -> str:
        lines = [*("import " + name + ";" for name in self.imports), ""]
        for path, entity in self.entities.items():
            if path == "global":
                continue
            declaration = {"node": "node", "context": "ctx", "sequence": "ctx_seq"}[entity.kind]
            lines.append(f"{declaration}({entity.parent},{path.rsplit('.', 1)[-1]});")
        emitted = set()
        for relation in self.relations:
            key = relation.owner, relation.group
            if key not in emitted:
                lines.append(f"view({relation.owner},{relation.group});")
                emitted.add(key)
            payload = "" if relation.payload is None else "," + json.dumps(relation.payload, ensure_ascii=True)
            bindings = ",".join(role + "=" + arg for role, arg in zip(relation.roles, relation.arguments))
            lines.append(f"{relation.name}({relation.owner},{relation.group}{payload}|{bindings});")
        return "\n".join(lines) + "\n"

    def decorate(self, rules=None) -> None:
        from .meta_rules import apply_rules, catalogue_rules
        apply_rules(self, catalogue_rules(self.rule_texts, tuple(self.schema.values())) if rules is None else rules)


U = r"""
start: entry*
?entry: "import" NAME ";" -> import_world
      | "node" "(" path "," NAME ")" ";" -> node
      | "ctx" "(" path "," NAME ")" ";" -> context
      | "ctx_seq" "(" path "," NAME ")" ";" -> sequence
      | "view" "(" path "," NAME ")" ";" -> group
      | NAME "(" path "," NAME ("," STRING)? "|" bindings ")" ";" -> application
bindings: binding ("," binding)*
binding: NAME "=" path
path: NAME ("." NAME)*
NAME: /[A-Za-z_][A-Za-z0-9_]*/
STRING: /"(?:[^"\\\x00-\x1f]|\\.)*"/
%import common.WS
%ignore WS
%ignore /\/\/[^\n]*/
%ignore /(?s:\/\*.*?\*\/)/
"""


@lru_cache(maxsize=1)
def u_parser() -> Lark:
    return Lark(U, parser="lalr")


def parse_rel(text: str, *, notation: str = "u+", schema: Mapping[str, Signature] | None = None,
              registry: WorldRegistry = DEFAULT_REGISTRY) -> RelGraph:
    from .group_syntax import AngleViewGraph, parser as group_parser
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        raise LanguageError("limit", "Rel source exceeds text limit")
    if notation not in {"u", "u+"}:
        raise fail("Choose u or u+ notation explicitly")
    try:
        tree = (u_parser() if notation == "u" else group_parser()).parse(text)
        import_kind = "import_world" if notation == "u" else "import_stmt"
        imports = tuple(dict.fromkeys(str(part.children[0]) for part in tree.children
                                     if isinstance(part, Tree) and part.data == import_kind))
        graph = RelGraph(schema, imports=imports, registry=registry)
        reader = AngleViewGraph({name: signature for name, signature in graph.schema.items()
                                 if name in graph.source_names}, imports)
        if notation == "u":
            return _parse_u_tree(tree, graph)
        reader.body(tree.children[-1], "global")
        graph.entities = {path: Entity(value.parent, value.kind) for path, value in reader.entities.items()}
        graph.members = reader.members
        if len(graph.entities) > MAX_ENTITIES:
            raise LanguageError("limit", "Too many Rel entities")
        for application in reader.applications.values():
            graph.add_source_map(application.owner, application.relation,
                                 application.view, application.bindings, application.payload)
        return graph
    except UnexpectedInput as error:
        raise fail(f"Invalid {notation} graph at line {error.line}, column {error.column}") from error
    except (ValueError, UnicodeEncodeError) as error:
        raise fail(str(error)) from error
    except RecursionError as error:
        raise LanguageError("limit", "Rel graph nesting is too deep") from error


def _parse_u_tree(tree: Tree, graph: RelGraph) -> RelGraph:
    contributions = {}
    def path(value):
        return ".".join(map(str, value.children))
    for entry in tree.children:
        if entry.data == "import_world":
            continue
        parts = list(entry.children)
        if entry.data in {"node", "context", "sequence"}:
            graph.declare(path(parts[0]), str(parts[1]), str(entry.data))
            continue
        if entry.data == "group":
            owner, name = path(parts[0]), str(parts[1])
            if owner not in graph.entities or not graph.entities[owner].context:
                raise fail(f"Unknown group owner {owner}")
            if (owner, name) in graph.groups or owner + "." + name in graph.entities:
                raise fail(f"Duplicate node/context/group name {owner}.{name}")
            if name in {"global", "node", "view", "import", "Relation", "ref"}:
                raise fail(f"Reserved group name {name}")
            graph.groups[owner, name] = None
            continue
        name, owner, group = str(parts.pop(0)), path(parts.pop(0)), str(parts.pop(0))
        if (owner, group) not in graph.groups:
            raise fail(f"Group must be declared before contributions: {owner}.{group}")
        signature = graph.schema.get(name)
        if signature is None or name not in graph.source_names:
            raise fail(f"Unregistered or unimported relation {name}")
        payload = json.loads(str(parts.pop(0))) if len(parts) == 2 else None
        key = owner, group, name
        bindings, previous_payload = contributions.setdefault(key, ({}, None))
        if payload is not None:
            if previous_payload is not None and payload != previous_payload:
                raise fail(f"Conflicting payloads on {name}")
            contributions[key] = bindings, payload
        for binding in parts[0].children:
            role, target = str(binding.children[0]), path(binding.children[1])
            if role not in signature.roles or target not in graph.entities:
                raise fail(f"Unknown role or forward/non-entity target: {name}.{role}={target}")
            if role in bindings and bindings[role] != target:
                raise fail(f"Conflicting role {name}.{role}")
            bindings[role] = target
    for (owner, group, name), (bindings, payload) in contributions.items():
        graph.add_source_map(owner, name, group, bindings, payload)
    if set(graph.groups) != {(owner, group) for owner, group, _ in contributions}:
        raise fail("An explicit-u group must contain at least one relation contribution")
    return graph
