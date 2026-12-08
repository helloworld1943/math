"""Local positive decoration and ordered-subsequence patterns from grammar-meta."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

from lark import Lark, Tree
from nod.language import LanguageError


def invalid(message: str) -> LanguageError:
    return LanguageError("rules", message)


def is_literal(parameter: str) -> bool:
    return parameter in {"v", "{v}"}


@dataclass(frozen=True)
class Application:
    predicate: str
    arguments: tuple[str, ...]


@dataclass(frozen=True)
class Member:
    name: str
    kind: str
    contents: tuple = ()
    target: str = ""


@dataclass(frozen=True)
class Rule:
    head: tuple
    body: tuple
    text: str
    compact: bool


GRAMMAR = r"""
start: "<!" side "<=" side "!>"
?side: context | applications
?context: NAME "{" pattern* "}" -> unordered
        | NAME "[" pattern* "]" -> ordered
?pattern: context
        | "node" NAME ";" -> node
        | "ref" "(" path ")" NAME ";" -> reference
        | application ";"?
applications: application (("&&"|";") application)* ";"?
application: NAME "(" argument ("," argument)* ")"
?argument: path | STRING
path: NAME ("." NAME)*
NAME: /[A-Za-z_][A-Za-z0-9_]*/
STRING: /"(?:[^"\\\x00-\x1f]|\\.)*"/
%import common.WS
%ignore WS
"""


@lru_cache(maxsize=1)
def parser():
    return Lark(GRAMMAR, parser="lalr")


def compile_rule(text: str, signatures: dict[str, tuple[str, ...]]) -> Rule:
    def convert(tree):
        kind = str(tree.data)
        if kind == "path":
            return ".".join(map(str, tree.children))
        if kind == "application":
            name, *args = tree.children
            arguments = tuple(convert(arg) if isinstance(arg, Tree) else str(arg) for arg in args)
            parameters = signatures.get(str(name))
            if str(name) in {"CheckCtx", "CheckSameRef"}:
                parameters = ("x",) if str(name) == "CheckCtx" else ("x", "y")
            if parameters is None or not len(parameters) - ("{v}" in parameters) <= len(arguments) <= len(parameters):
                raise invalid(f"Unknown or wrong-arity application {name}")
            return Application(str(name), arguments)
        if kind in {"unordered", "ordered"}:
            return Member(str(tree.children[0]), kind, tuple(convert(child) for child in tree.children[1:]))
        if kind == "node":
            return Member(str(tree.children[0]), "node")
        if kind == "reference":
            return Member(str(tree.children[1]), "reference", target=convert(tree.children[0]))
        return tuple(convert(child) for child in tree.children)
    parsed = parser().parse(text)
    head, body = (convert(child) for child in parsed.children)
    compact = isinstance(head, tuple) and isinstance(body, tuple)
    if isinstance(head, tuple) != isinstance(body, tuple):
        raise invalid("Both sides must use the same compact/full form")
    head = head if isinstance(head, tuple) else (head,)
    body = body if isinstance(body, tuple) else (body,)

    def variables(patterns, declarations: bool) -> dict[str, str]:
        result = {}
        def bind(name, kind):
            if name.startswith('"'):
                if kind != "literal":
                    raise invalid("Quoted literals cannot name nodes")
                json.loads(name)
                return
            if "." in name:
                raise invalid("Use directly bound local variables, not descendant argument paths")
            if name in result and result[name] != kind:
                raise invalid(f"{name} used as both entity and literal")
            result[name] = kind
        def walk(pattern):
            if isinstance(pattern, Application):
                params = signatures.get(pattern.predicate, ("x",) if pattern.predicate == "CheckCtx" else ("x", "y"))
                for arg, param in zip(pattern.arguments, params):
                    bind(arg, "literal" if is_literal(param) else "node")
            else:
                if not declarations and pattern.kind in {"node", "reference"}:
                    raise invalid("Conclusions cannot create entities or references")
                bind(pattern.name, "node")
                if pattern.target:
                    bind(pattern.target, "node")
                for child in pattern.contents:
                    walk(child)
        for pattern in patterns:
            walk(pattern)
        return result
    inputs, outputs = variables(body, True), variables(head, False)
    if any(inputs.get(name) != kind for name, kind in outputs.items()):
        raise invalid("A conclusion contains an unbound or differently typed argument")
    # A multi-node conclusion must project an existing matched relation.
    def applications(patterns):
        for pattern in patterns:
            if isinstance(pattern, Application):
                yield pattern
            else:
                yield from applications(pattern.contents)
    premises = list(applications(body))
    if any(app.predicate.startswith("Check") for app in premises):
        raise invalid("Checks belong in conclusions, not Req premises")
    def context_kinds(patterns):
        result = {}
        for pattern in patterns:
            if isinstance(pattern, Member) and pattern.kind in {"ordered", "unordered"}:
                if pattern.name in result and result[pattern.name] != pattern.kind:
                    raise invalid("A context variable has conflicting kinds")
                result[pattern.name] = pattern.kind
                nested = context_kinds(pattern.contents)
                if any(name in result and result[name] != kind for name, kind in nested.items()):
                    raise invalid("A context variable has conflicting kinds")
                result.update(nested)
        return result
    before_kinds, after_kinds = context_kinds(body), context_kinds(head)
    if any(name in before_kinds and before_kinds[name] != kind for name, kind in after_kinds.items()):
        raise invalid("A conclusion cannot change an existing context's kind")
    for app in applications(head):
        if app.predicate.startswith("Check"):
            continue
        nodes = {arg for arg, parameter in zip(app.arguments, signatures[app.predicate]) if not is_literal(parameter)}
        if len(nodes) > 1 and not any(nodes <= {
            arg for arg, parameter in zip(p.arguments, signatures[p.predicate]) if not is_literal(parameter)
        } for p in premises if p.predicate in signatures):
            raise invalid("A conclusion joins nodes without an existing connecting relation")
    return Rule(head, body, text, compact)


def matches(graph, rule: Rule, index):
    def bind(env, variable, value):
        if variable.startswith('"'):
            return env if json.loads(variable) == value else None
        if variable in env:
            return env if env[variable] == value else None
        return {**env, variable: value}

    def match_application(app, owner, env):
        for fact in index.get((owner, app.predicate), ()):
            if any(graph.entities[target].parent != owner for target in fact.targets):
                continue
            values = (*fact.targets, *((fact.literal,) if fact.literal is not None else ()))
            if len(values) != len(app.arguments):
                continue
            candidate = env
            for variable, value in zip(app.arguments, values):
                candidate = bind(candidate, variable, value)
                if candidate is None:
                    break
            if candidate is not None:
                yield candidate

    def match_context(pattern, identity, env):
        entity = graph.entities[identity]
        if not entity.context or entity.ordered != (pattern.kind == "ordered"):
            return
        env = bind(env, pattern.name, identity)
        if env is None:
            return
        declarations = [child for child in pattern.contents if isinstance(child, Member)]
        applications = [child for child in pattern.contents if isinstance(child, Application)]

        def members(position, previous, used, bindings):
            if position == len(declarations):
                yield from premises(applications, identity, bindings)
                return
            declaration = declarations[position]
            for offset, target in enumerate(entity.children):
                if target in used or entity.ordered and offset <= previous:
                    continue
                member = graph.entities[target]
                candidate = bind(bindings, declaration.name, target)
                if candidate is None:
                    continue
                if declaration.kind in {"ordered", "unordered"}:
                    candidates = match_context(declaration, target, candidate)
                elif declaration.kind == "node" and not member.context and member.reference is None:
                    candidates = (candidate,)
                elif declaration.kind == "reference" and member.reference is not None:
                    linked = bind(candidate, declaration.target, member.reference)
                    candidates = () if linked is None else (linked,)
                else:
                    continue
                for matched in candidates:
                    yield from members(position + 1, offset, used | {target}, matched)
        yield from members(0, -1, set(), env)

    def premises(patterns, owner, env):
        if not patterns:
            yield env
            return
        pattern, *rest = patterns
        for candidate in match_application(pattern, owner, env):
            yield from premises(rest, owner, candidate)

    if rule.compact:
        seed = rule.body[0]
        owners = {owner for owner, predicate in index if predicate == seed.predicate}
        for owner in graph.entities:
            if owner not in owners:
                continue
            for env in premises(rule.body, owner, {}):
                yield owner, env
    else:
        root = rule.body[0]
        for identity, entity in graph.entities.items():
            if entity.context:
                for env in match_context(root, identity, {}):
                    yield identity, env


def conclusions(graph, rule, owner, env):
    signatures = graph.signatures
    additions = []
    def walk(pattern, context):
        if isinstance(pattern, Member):
            identity = env[pattern.name]
            if not graph.entities[identity].context:
                raise invalid("A conclusion owner is not a context")
            for child in pattern.contents:
                walk(child, identity)
            return
        values = tuple(json.loads(arg) if arg.startswith('"') else env[arg] for arg in pattern.arguments)
        if pattern.predicate == "CheckCtx":
            if not graph.entities[values[0]].context:
                raise invalid(f"Context check failed for {values[0]}: {rule.text}")
        elif pattern.predicate == "CheckSameRef":
            def dereference(identity):
                while graph.entities[identity].reference is not None:
                    identity = graph.entities[identity].reference
                return identity
            if dereference(values[0]) != dereference(values[1]):
                raise invalid(f"Reference check failed: {rule.text}")
        else:
            params = signatures[pattern.predicate]
            targets = tuple(value for value, parameter in zip(values, params) if not is_literal(parameter))
            literal = next((value for value, parameter in zip(values, params) if is_literal(parameter)), None)
            additions.append((context, pattern.predicate, targets, literal))
    for head in rule.head:
        walk(head, owner)
    return additions
