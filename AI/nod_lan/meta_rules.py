"""Safe Rel decoration as specified by grammar-computation.txt."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, Iterator, Mapping

from lark import Lark, Tree, UnexpectedInput

from nod.language import LanguageError

if TYPE_CHECKING:
    from .semantic_graph import RelGraph, Signature


def invalid(message: str) -> LanguageError:
    return LanguageError("rules", message)


@dataclass(frozen=True)
class Application:
    name: str
    arguments: tuple[str, ...]
    payload: str | None = None


@dataclass(frozen=True)
class Member:
    name: str
    kind: str
    contents: tuple[Application | Member, ...] = ()
    target: str | None = None


@dataclass(frozen=True)
class Rule:
    head: tuple[Application | Member, ...]
    body: tuple[Application | Member, ...]
    text: str
    compact: bool


GRAMMAR = r"""
start: "<!" side "<=" side "!>"
?side: context | applications
?context: NAME annotation* "{" pattern* "}" -> context
        | NAME annotation* "[" pattern* "]" -> sequence
?pattern: context
        | "node" NAME annotation* ";" -> node
        | "ref" "(" path ")" NAME annotation* ";" -> reference
        | application ";"?
annotation: "@" NAME ["(" argument ")"]
applications: application (("&&"|";") application)* ";"?
application: NAME "(" payload? arguments ")"
payload: argument "|"
arguments: argument ("," argument)*
?argument: path | STRING
path: NAME ("." NAME)*
NAME: /[A-Za-z_][A-Za-z0-9_]*/
STRING: /"(?:[^"\\\x00-\x1f]|\\.)*"/
%import common.WS
%ignore WS
%ignore /\/\/[^\n]*/
%ignore /(?s:\/\*.*?\*\/)/
"""


@lru_cache(maxsize=1)
def parser() -> Lark:
    # A unary application and a context's unary annotation share a prefix.
    # Rules are small; recognize the complete side before choosing that form.
    return Lark(GRAMMAR, parser="lalr", maybe_placeholders=False)


def compile_rule(text: str, schema: Mapping[str, Signature]) -> Rule:
    def path(tree) -> str:
        return ".".join(map(str, tree.children)) if isinstance(tree, Tree) else str(tree)

    def convert(tree: Tree):
        kind = str(tree.data)
        if kind == "application":
            name, *parts = tree.children
            payload = path(parts.pop(0).children[0]) if parts[0].data == "payload" else None
            arguments = tuple(path(arg) for arg in parts[0].children)
            signature = schema.get(str(name))
            arity = len(signature.roles) if signature else {"CheckCtx": 1, "CheckSameRef": 2}.get(str(name))
            if arity != len(arguments) or payload is not None and (signature is None or not signature.payload):
                raise invalid(f"Unregistered or wrong-signature application {name}")
            return Application(str(name), arguments, payload)
        if kind == "applications":
            return tuple(convert(child) for child in tree.children)
        parts = list(tree.children)
        target = path(parts.pop(0)) if kind == "reference" else None
        name = str(parts.pop(0))
        annotations = []
        while parts and parts[0].data == "annotation":
            annotation = parts.pop(0)
            relation = str(annotation.children[0])
            if relation not in schema or len(schema[relation].roles) != 1:
                raise invalid("Only registered unary annotations abbreviate rule member patterns")
            payload = path(annotation.children[1]) if len(annotation.children) > 1 else None
            if payload is not None and not schema[relation].payload:
                raise invalid(f"{relation} forbids annotation payloads")
            annotations.append(Application(relation, (name,), payload))
        member = Member(name, "ref" if kind == "reference" else kind,
                        tuple(convert(child) for child in parts), target)
        return member, tuple(annotations)

    def flatten(value):
        if isinstance(value, Application):
            return (value,)
        if isinstance(value, tuple) and len(value) == 2 and isinstance(value[0], Member):
            member, annotations = value
            contents = tuple(pattern for child in member.contents for pattern in flatten(child))
            return (Member(member.name, member.kind, contents, member.target), *annotations)
        return tuple(pattern for child in value for pattern in flatten(child))

    try:
        parsed = parser().parse(text)
    except UnexpectedInput as error:
        raise invalid(f"Invalid rule: {error.get_context(text, span=30).strip()}") from error
    head, body = (flatten(convert(child)) for child in parsed.children)
    compact = all(isinstance(item, Application) for item in head + body)
    if not compact and (len(head) != 1 or len(body) != 1 or not isinstance(head[0], Member) or not isinstance(body[0], Member)):
        raise invalid("Structural rules need one explicit owner context on each side")

    def variables(patterns, conclusion: bool) -> dict[str, str]:
        bindings = {}
        def bind(value: str, kind: str) -> None:
            if value.startswith('"'):
                if kind != "literal":
                    raise invalid("A quoted payload cannot name a node")
                json.loads(value)
                return
            for variable in value.split("."):
                if variable in bindings and bindings[variable] != kind:
                    raise invalid(f"{variable} used as entity and literal")
                bindings[variable] = kind
        def visit(item):
            if isinstance(item, Application):
                if not conclusion and item.name.startswith("Check"):
                    raise invalid("Checks are conclusions, not relation premises")
                for arg in item.arguments:
                    bind(arg, "node")
                if item.payload is not None:
                    bind(item.payload, "literal")
            else:
                if conclusion and item.kind in {"node", "ref"}:
                    raise invalid("Simple rules cannot allocate entities or refs")
                bind(item.name, "node")
                if item.target is not None:
                    bind(item.target, "node")
                for child in item.contents:
                    visit(child)
        for item in patterns:
            visit(item)
        return bindings
    inputs, outputs = variables(body, False), variables(head, True)
    if any(inputs.get(name) != kind for name, kind in outputs.items()):
        raise invalid("A conclusion contains an unbound or differently typed variable")

    def apps(patterns):
        for item in patterns:
            if isinstance(item, Application):
                yield item
            else:
                yield from apps(item.contents)
    premises = list(apps(body))
    for application in apps(head):
        if len(set(application.arguments)) > 1 and not application.name.startswith("Check"):
            if not any(set(application.arguments) <= set(premise.arguments) for premise in premises):
                raise invalid("A conclusion joins entities without a matched connecting relation")

    def context_kinds(patterns):
        result = {}
        for item in patterns:
            if isinstance(item, Member):
                if item.kind in {"context", "sequence"}:
                    if item.name in result and result[item.name] != item.kind:
                        raise invalid("A context variable has conflicting kinds")
                    result[item.name] = item.kind
                nested = context_kinds(item.contents)
                if any(name in result and result[name] != kind for name, kind in nested.items()):
                    raise invalid("A context variable has conflicting kinds")
                result.update(nested)
        return result
    before, after = context_kinds(body), context_kinds(head)
    if any(name in before and before[name] != kind for name, kind in after.items()):
        raise invalid("A rule cannot change a context kind")
    return Rule(head, body, text, compact)


@lru_cache(maxsize=32)
def catalogue_rules(texts: tuple[str, ...], declared: tuple[Signature, ...]) -> tuple[Rule, ...]:
    schema = {signature.name: signature for signature in declared}
    return tuple(compile_rule(text, schema) for text in texts)


def matches(graph: RelGraph, rule: Rule, index, budget: list[int]) -> Iterator[tuple[str, dict[str, str]]]:
    def bind(env, variable, value):
        if variable.startswith('"'):
            return env if json.loads(variable) == value else None
        if "." in variable:
            components = variable.split(".")
            if all(component in env for component in components):
                if all(graph.entities[env[child]].parent == env[parent] for parent, child in zip(components, components[1:])):
                    return env if env[components[-1]] == value else None
            return None
        if variable in env:
            return env if env[variable] == value else None
        return {**env, variable: value}

    def step():
        budget[0] += 1
        if budget[0] > 2_000_000:
            raise LanguageError("limit", "Decoration matching budget exceeded")

    def application(app, owner, env):
        for relation in index.get((owner, app.name), ()):
            step()
            if not graph.local(relation) or (app.payload is None) != (relation.payload is None):
                continue
            candidate = env
            for variable, value in zip(app.arguments, relation.arguments):
                candidate = bind(candidate, variable, value)
                if candidate is None:
                    break
            if candidate is not None and app.payload is not None:
                candidate = bind(candidate, app.payload, relation.payload)
            if candidate is not None:
                yield candidate

    def premises(patterns, owner, env):
        if not patterns:
            yield env
            return
        app, *rest = patterns
        for candidate in application(app, owner, env):
            yield from premises(rest, owner, candidate)

    def context(pattern, identity, env):
        entity = graph.entities[identity]
        if entity.kind != pattern.kind:
            return
        env = bind(env, pattern.name, identity)
        if env is None:
            return
        declarations = [item for item in pattern.contents if isinstance(item, Member)]
        applications = [item for item in pattern.contents if isinstance(item, Application)]
        def members(position, previous, bindings):
            if position == len(declarations):
                yield from premises(applications, identity, bindings)
                return
            declaration = declarations[position]
            for offset, target in enumerate(graph.members[identity]):
                step()
                if entity.kind == "sequence" and offset <= previous:
                    continue
                member = graph.entities[target]
                candidate = bind(bindings, declaration.name, target)
                if candidate is None or member.kind != declaration.kind:
                    continue
                if member.context:
                    candidates = context(declaration, target, candidate)
                elif declaration.target is not None:
                    linked = bind(candidate, declaration.target, member.target)
                    candidates = () if linked is None else (linked,)
                else:
                    candidates = (candidate,)
                for matched in candidates:
                    yield from members(position + 1, offset, matched)
        yield from members(0, -1, env)
    if rule.compact:
        seed = rule.body[0]
        owners = {owner for owner, name in index if name == seed.name}
        for owner in graph.entities:
            if owner in owners:
                for env in premises(rule.body, owner, {}):
                    yield owner, env
    else:
        root = rule.body[0]
        for identity in graph.members:
            for env in context(root, identity, {}):
                yield identity, env


def conclusions(graph: RelGraph, rule: Rule, owner: str, env: dict[str, str]):
    additions = []
    def value(variable):
        return json.loads(variable) if variable.startswith('"') else env[variable.split(".")[-1]]
    def visit(item, context):
        if isinstance(item, Member):
            target = value(item.name)
            if graph.entities[target].kind != item.kind:
                raise invalid("Conclusion context kind does not match")
            for child in item.contents:
                visit(child, target)
            return
        args = tuple(value(arg) for arg in item.arguments)
        if item.name == "CheckCtx":
            if not graph.entities[args[0]].context:
                raise invalid(f"Context check failed for {args[0]}: {rule.text}")
        elif item.name == "CheckSameRef":
            def dereference(identity):
                while graph.entities[identity].target is not None:
                    identity = graph.entities[identity].target
                return identity
            if dereference(args[0]) != dereference(args[1]):
                raise invalid(f"Reference check failed: {rule.text}")
        else:
            additions.append((context, item.name, args, value(item.payload) if item.payload is not None else None))
    for head in rule.head:
        visit(head, owner)
    return additions


def apply_rules(graph: RelGraph, rules: tuple[Rule, ...]) -> None:
    original, provenance = graph.relations, graph.derived
    graph.relations, graph.derived = original.copy(), provenance.copy()
    published = False
    try:
        budget = [0]
        while True:
            before = len(graph.relations)
            index = defaultdict(list)
            for relation in graph.relations:
                index[relation.owner, relation.name].append(relation)
            for rule in rules:
                for owner, env in matches(graph, rule, index, budget):
                    for target_owner, name, args, payload in conclusions(graph, rule, owner, env):
                        graph.add(target_owner, name, *args, payload=payload, reason=rule.text)
            if before == len(graph.relations):
                break
        published = True
    finally:
        if not published:
            graph.relations, graph.derived = original, provenance
