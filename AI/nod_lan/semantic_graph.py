"""The Rel graph core: signatures, ownership, local roles and annotated u+."""

from __future__ import annotations

import json
import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Mapping

from lark import Lark, Tree, UnexpectedInput

from node import Graph
from nod.language import LanguageError
from AI.worlds import DEFAULT_REGISTRY, Signature, WorldRegistry, split_name, world_name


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
    target: str | None = None

    @property
    def context(self) -> bool:
        return self.kind in {"context", "sequence"}


@dataclass(frozen=True)
class Relation:
    owner: str
    name: str
    arguments: tuple[str, ...]
    payload: str | None = None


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

    def declare(self, parent: str, name: str, kind: str = "node", *,
                target: str | None = None, fresh: bool = False) -> str:
        if len(self.entities) >= MAX_ENTITIES:
            raise LanguageError("limit", "Too many Rel entities")
        if parent not in self.entities or not self.entities[parent].context:
            raise fail("Every entity needs an existing owner context")
        if kind not in {"node", "ref", "context", "sequence"}:
            raise fail(f"Unknown entity kind {kind}")
        if fresh:
            name = re.sub(r"[^A-Za-z0-9_]", "_", name) or "value"
            if name[0].isdigit() or name in {"global", "node", "ref"}:
                name = "_" + name
            base = name
            while parent + "." + name in self.entities:
                key = parent, base
                self._names[key] = self._names.get(key, 1) + 1
                name = f"{base}_{self._names[key]}"
        elif not re.fullmatch(r"(?!global$)[A-Za-z_][A-Za-z0-9_]*", name):
            raise fail(f"Invalid or reserved local name {name!r}")
        path = parent + "." + name
        if path in self.entities:
            raise fail(f"Duplicate local declaration {path}")
        if (kind == "ref") != (target is not None):
            raise fail("Only reference entities have a target")
        if target is not None and (target not in self.entities or target == parent):
            raise fail("A ref needs an earlier target distinct from its owner")
        self.entities[path] = Entity(parent, kind, target)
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
            reason: str = "") -> bool:
        signature = self.schema.get(name)
        if signature is None:
            raise fail(f"Unregistered relation {name}; legacy Req_ is not accepted")
        if len(arguments) != len(signature.roles) or payload is not None and not signature.payload:
            raise fail(f"{name} requires roles {signature.roles}" + (" and permits val|" if signature.payload else " without a payload"))
        if owner not in self.entities or not self.entities[owner].context:
            raise fail("A relation owner must be an existing context")
        if any(arg not in self.entities for arg in arguments):
            raise fail(f"{name} targets an undeclared entity")
        if len(set((owner, *arguments))) != len(arguments) + 1:
            raise fail(f"{name}: owner and argument targets must be pairwise distinct")
        if len(arguments) > 1:
            group = arguments[0]
            if not self.entities[group].context:
                raise fail(f"{name}: the first argument must be a context")
            if any(self.entities[arg].parent != group for arg in arguments[1:]):
                raise fail(f"{name}: every later argument must be a direct member of {group}; use a local ref")
        if payload is not None:
            try:
                payload.encode("utf-8")
            except UnicodeEncodeError as error:
                raise fail("Relation payloads require valid Unicode scalar values") from error
        relation = Relation(owner, name, tuple(arguments), payload)
        if relation in self.relations:
            return False
        if len(self.relations) >= MAX_RELATIONS:
            raise LanguageError("limit", "Too many Rel applications")
        self.relations[relation] = None
        if reason:
            self.derived[relation] = reason
        return True

    def add_source(self, owner: str, name: str, *arguments: str, payload: str | None = None) -> None:
        split_name(name)
        if name not in self.source_names:
            raise fail(f"{name} is unavailable: import its exact world explicitly")
        self.add(owner, name, *arguments, payload=payload)

    def local(self, relation: Relation) -> bool:
        return self.entities[relation.arguments[0]].parent == relation.owner

    def _physical(self):
        physical = Graph()
        handles = {"global": physical.root}
        applications = {}
        for path, entity in self.entities.items():
            if path == "global":
                continue
            targets = [handles[entity.parent]]
            if entity.target is not None:
                targets.append(handles[entity.target])
            create = physical.create_context if entity.context else physical.create_entity
            node = create(len(targets))
            for slot, target in enumerate(targets):
                physical.edit_link(node, slot, target)
            handles[path] = node
        for relation in self.relations:
            targets = [handles[relation.owner], *(handles[arg] for arg in relation.arguments)]
            value = json.dumps([relation.name, relation.payload], ensure_ascii=True).encode()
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
                "referenceTarget": handles[entity.target].number if entity.target is not None else None,
                "outputs": outputs(node), "outputRoles": [] if path == "global" else
                ["owner", *(["reference"] if entity.target is not None else [])],
                "layer0Kind": node.kind,
            })
        for relation, node in applications.items():
            roles = self.schema[relation.name].roles
            nodes.append({
                "id": node.number, "position": positions[node], "kind": "relation",
                "label": relation.name, "isContext": False,
                "subject": ", ".join(f"{role}={target.rsplit('.', 1)[-1]}"
                                     for role, target in zip(roles, relation.arguments)),
                "context": handles[relation.owner].number, "owner": relation.owner,
                "payload": relation.payload,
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
        relations = [rel for rel in self.relations if decorated or rel not in self.derived]
        annotations: dict[str, list[str]] = defaultdict(list)
        by_owner: dict[str, list[Relation]] = defaultdict(list)
        tuples: dict[tuple[str, str], list[Relation]] = defaultdict(list)
        for rel in relations:
            if len(rel.arguments) > 1:
                tuples[rel.arguments[0], rel.name].append(rel)
        for rel in relations:
            subject = rel.arguments[0]
            if (annotated and self.local(rel)
                    and (len(rel.arguments) == 1 or len(tuples[subject, rel.name]) == 1)):
                payload = "" if rel.payload is None else "(" + json.dumps(rel.payload, ensure_ascii=True) + ")"
                annotations[subject].append(rel.name + payload)
                for role, argument in zip(self.schema[rel.name].roles[1:], rel.arguments[1:]):
                    annotations[argument].append(rel.name + "." + role)
            else:
                by_owner[rel.owner].append(rel)

        def argument(path: str, owner: str) -> str:
            return path.rsplit(".", 1)[-1] if self.entities[path].parent == owner else path

        def application(rel: Relation) -> str:
            prefix = "" if rel.payload is None else json.dumps(rel.payload, ensure_ascii=True) + "|"
            return rel.name + "(" + prefix + ",".join(argument(arg, rel.owner) for arg in rel.arguments) + ");"

        lines: list[str] = [*("import " + name + ";" for name in self.imports), ""] if self.imports else []
        def walk(path: str, depth: int) -> None:
            entity = self.entities[path]
            pad = "    " * depth
            ordered_annotations = sorted(annotations[path], key=lambda name: (
                0 if "." in name.split("(", 1)[0] else 1,
                0 if "." in name.split("(", 1)[0] else -len(self.schema[name.split("(", 1)[0]].roles)))
            suffix = " ".join("@" + name for name in ordered_annotations)
            title = path.rsplit(".", 1)[-1] + (" " + suffix if suffix else "")
            if entity.context:
                opening, closing = ("[", "]") if entity.kind == "sequence" else ("{", "}")
                if not self.members[path] and not by_owner[path]:
                    lines.append(pad + title + " " + opening + closing)
                else:
                    lines.append(pad + title + " " + opening)
                    for child in self.members[path]:
                        walk(child, depth + 1)
                        attached = [rel for rel in by_owner[path] if rel.arguments == (child,)]
                        for rel in attached:
                            lines[-1] += " " + application(rel)
                            by_owner[path].remove(rel)
                    lines.extend(pad + "    " + application(rel) for rel in by_owner[path])
                    lines.append(pad + closing)
            elif entity.target is not None:
                lines.append(pad + f"ref({argument(entity.target, entity.parent)}) " + title + ";")
            else:
                lines.append(pad + "node " + title + ";")
        walk("global", 0)
        result = "\n".join(lines) + "\n"
        if len(result) > MAX_TEXT:
            raise LanguageError("limit", "Rel graph exceeds text limit")
        return result

    def explicit_u(self) -> str:
        lines = [*("import " + name + ";" for name in self.imports), ""] if self.imports else []
        for path, entity in self.entities.items():
            if path == "global":
                continue
            name = path.rsplit(".", 1)[-1]
            if entity.target is not None:
                lines.append(f"ref({entity.parent},{entity.target},{name});")
            else:
                declaration = {"node": "node", "context": "ctx", "sequence": "ctx_seq"}[entity.kind]
                lines.append(f"{declaration}({entity.parent},{name});")
        for rel in self.relations:
            payload = "" if rel.payload is None else "," + json.dumps(rel.payload, ensure_ascii=True)
            lines.append(f"{rel.name}({rel.owner}{payload}|{','.join(rel.arguments)});")
        return "\n".join(lines) + ("\n" if lines else "")

    def decorate(self, rules=None) -> None:
        from .meta_rules import apply_rules, catalogue_rules
        apply_rules(self, catalogue_rules(self.rule_texts, tuple(self.schema.values())) if rules is None else rules)


U = r"""
start: entry*
?entry: "node" "(" path "," NAME ")" ";" -> node
      | "import" NAME ";" -> import_world
      | "ctx" "(" path "," NAME ")" ";" -> context
      | "ctx_seq" "(" path "," NAME ")" ";" -> sequence
      | "ref" "(" path "," path "," NAME ")" ";" -> reference
      | NAME "(" path ("," STRING)? "|" paths ")" ";" -> application
paths: path ("," path)*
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


def path_text(tree: Tree) -> str:
    return ".".join(map(str, tree.children))


def decoded_string(raw: str) -> str:
    try:
        value = json.loads(raw)
        value.encode("utf-8")
        return value
    except (ValueError, UnicodeEncodeError) as error:
        raise fail("Invalid Unicode JSON payload") from error


class PlusSource:
    """Linear reader: a unary application and a context header share a prefix."""

    skip = re.compile(r"(?:\s+|//[^\n]*|/\*[\s\S]*?\*/)*")
    token = re.compile(r'"(?:[^"\\\x00-\x1f]|\\.)*"|[A-Za-z_][A-Za-z0-9_]*|[.@{}\[\](),;|]')

    def __init__(self, text: str) -> None:
        self.text, self.position, self.current = text, 0, ""
        self.advance()

    def advance(self) -> str:
        previous = self.current
        match = self.skip.match(self.text, self.position)
        if match is not None:
            self.position = match.end()
        if self.position == len(self.text):
            self.current = ""
            return previous
        token = self.token.match(self.text, self.position)
        if token is None:
            raise fail(f"Invalid u+ character near offset {self.position}")
        self.current, self.position = token.group(), token.end()
        return previous

    def expect(self, value: str) -> None:
        if self.current != value:
            raise fail(f"Expected {value!r} near offset {self.position}, got {self.current!r}")
        self.advance()

    def name(self) -> str:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", self.current):
            raise fail(f"Expected a name near offset {self.position}")
        return self.advance()

    def path(self) -> Tree:
        parts = [self.name()]
        while self.current == ".":
            self.advance()
            parts.append(self.name())
        return Tree("path", parts)

    def parentheses(self) -> tuple[Tree, Tree | None]:
        self.expect("(")
        payload = None
        if self.current.startswith('"'):
            payload = Tree("payload", [self.advance()])
            self.expect("|")
        args = [self.path()]
        while self.current == ",":
            self.advance()
            args.append(self.path())
        self.expect(")")
        return Tree("paths", args), payload

    def annotation(self) -> Tree:
        self.expect("@")
        name = self.name()
        parts = [name]
        if self.current == ".":
            self.advance()
            parts.append(self.name())
        payload = None
        if self.current == "(":
            if len(parts) != 1:
                raise fail("Role annotations cannot carry payloads")
            self.advance()
            if not self.current.startswith('"'):
                raise fail("An annotation accepts one quoted payload, not node arguments")
            payload = Tree("annotation_payload", [self.advance()])
            self.expect(")")
        return Tree("annotation", [*parts, *([payload] if payload is not None else [])])

    def body(self, close: str, depth: int) -> list[Tree]:
        if depth > 80:
            raise LanguageError("limit", "Rel context nesting exceeds 80 levels")
        result = []
        while self.current != close:
            first = self.name()
            annotations = []
            target = None
            if first == "import":
                raise fail("World imports must precede global, not appear inside a graph")
            if first == "node" and self.current not in {"(", "@", "{", "["}:
                name, kind = self.name(), "node"
            elif first == "ref" and self.current == "(":
                paths, payload = self.parentheses()
                if len(paths.children) != 1 or payload is not None:
                    raise fail("A ref needs one existing target")
                target = paths.children[0]
                name, kind = self.name(), "reference"
            else:
                name, kind = first, "context"
                if self.current == "(":
                    paths, payload = self.parentheses()
                    self.expect(";")
                    result.append(Tree("application", [name, *([payload] if payload is not None else []), paths]))
                    continue
            while self.current == "@":
                annotations.append(self.annotation())
            if kind == "context":
                if self.current not in {"{", "["}:
                    raise fail(f"Context {name} needs {{...}} or [...]")
                kind = "sequence" if self.advance() == "[" else "context"
                contents = self.body("]" if kind == "sequence" else "}", depth + 1)
            else:
                self.expect(";")
                contents = []
            result.append(Tree(kind, [*([target] if target is not None else []), name, *annotations, *contents]))
        self.expect(close)
        return result

    def parse(self) -> Tree:
        imports = []
        while self.current == "import":
            self.advance()
            imports.append(Tree("import_world", [world_name(self.name())]))
            self.expect(";")
        self.expect("global")
        self.expect("{")
        result = Tree("start", [*imports, *self.body("}", 0)])
        if self.current:
            raise fail("Unexpected content after global {...}")
        return result


def parse_rel(text: str, *, notation: str = "u+", schema: Mapping[str, Signature] | None = None,
              registry: WorldRegistry = DEFAULT_REGISTRY) -> RelGraph:
    if not isinstance(text, str):
        raise fail("Rel input must be text")
    if len(text) > MAX_TEXT:
        raise LanguageError("limit", "Rel graph exceeds text limit")
    if notation not in {"u", "u+"}:
        raise fail("Select u or u+ notation explicitly")
    try:
        tree = u_parser().parse(text) if notation == "u" else PlusSource(text).parse()
    except UnexpectedInput as error:
        raise LanguageError("rel", error.get_context(text, span=35).strip(),
                            max(1, error.line), max(1, error.column)) from error
    imports = tuple(dict.fromkeys(world_name(str(entry.children[0])) for entry in tree.children if entry.data == "import_world"))
    graph = RelGraph(schema, imports=imports, registry=registry)
    if notation == "u":
        for entry in tree.children:
            kind = str(entry.data)
            parts = list(entry.children)
            if kind == "import_world":
                continue
            if kind == "application":
                name, owner, *parts = parts
                payload = decoded_string(str(parts.pop(0))) if len(parts) == 2 else None
                args = tuple(graph.resolve(path_text(owner), path_text(arg)) for arg in parts[0].children)
                graph.add_source(path_text(owner), str(name), *args, payload=payload)
            else:
                owner = path_text(parts.pop(0))
                target = graph.resolve(owner, path_text(parts.pop(0))) if kind == "reference" else None
                graph.declare(owner, str(parts[0]), "ref" if kind == "reference" else kind, target=target)
        return graph

    def visit(entries: list, owner: str, bindings: dict[str, tuple[dict[str, str], str | None]], depth: int) -> None:
        if depth > 80:
            raise LanguageError("limit", "Rel context nesting exceeds 80 levels")
        for entry in entries:
            kind = str(entry.data)
            parts = list(entry.children)
            if kind == "import_world":
                continue
            if kind == "application":
                name = str(parts.pop(0))
                payload = decoded_string(str(parts.pop(0).children[0])) if parts[0].data == "payload" else None
                arguments = tuple(graph.resolve(owner, path_text(arg)) for arg in parts[0].children)
                graph.add_source(owner, name, *arguments, payload=payload)
                continue
            target = graph.resolve(owner, path_text(parts.pop(0))) if kind == "reference" else None
            name = str(parts.pop(0))
            annotations = []
            while parts and parts[0].data == "annotation":
                annotations.append(parts.pop(0).children)
            identity = graph.declare(owner, name, "ref" if kind == "reference" else kind, target=target)
            own: dict[str, tuple[dict[str, str], str | None]] = {}
            unary = []
            for annotation in annotations:
                annotation = list(annotation)
                payload = decoded_string(str(annotation.pop().children[0])) if isinstance(annotation[-1], Tree) else None
                rel = str(annotation[0])
                signature = graph.schema.get(rel)
                if signature is None or rel not in graph.source_names:
                    raise fail(f"Unregistered annotation {rel}")
                if len(annotation) == 2:
                    role = str(annotation[1])
                    if rel not in bindings:
                        raise fail(f"{rel}.{role} has no header in directly owning context {owner}")
                    if role not in signature.roles[1:] or role in bindings[rel][0]:
                        raise fail(f"Unknown, duplicate or first-role binding {rel}.{role}")
                    bindings[rel][0][role] = identity
                else:
                    if len(signature.roles) > 1 and not graph.entities[identity].context:
                        raise fail(f"{rel} header requires a context")
                    if len(signature.roles) == 1:
                        unary.append((rel, payload))
                        continue
                    if rel in own and own[rel][1] != payload:
                        raise fail("One context/relation binding cannot have conflicting payload annotations")
                    own.setdefault(rel, ({}, payload))
            if graph.entities[identity].context:
                visit(parts, identity, own, depth + 1)
            for rel, payload in unary:
                graph.add_source(owner, rel, identity, payload=payload)
            for rel, (roles, payload) in own.items():
                signature = graph.schema[rel]
                missing = set(signature.roles[1:]) - roles.keys()
                if missing:
                    raise fail(f"{identity}: missing {rel} roles {', '.join(sorted(missing))}")
                graph.add_source(owner, rel, identity, *(roles[role] for role in signature.roles[1:]), payload=payload)
    visit(tree.children, "global", {}, 0)
    return graph
