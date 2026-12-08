"""Semantic u+ entities, fixed-signature facts, decoration and inverse mapping."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from lark import Lark, Tree, UnexpectedInput

from node import Graph
from nod.language import LanguageError

from .reductions import UNARY, Meaning, term
from .meta_rules import compile_rule, conclusions, is_literal, matches


MAX_REQ = 12_000_000
MAX_ENTITIES = 150_000
SPEC = Path(__file__).with_name("grammar-rules-nod.text")


def fail(message: str) -> LanguageError:
    return LanguageError("req", message)


@dataclass(frozen=True)
class Shape:
    marker: str
    roles: tuple[tuple[str, str], ...] = ()
    text: str = ""
    members: bool = False
    context: bool = True


SHAPES = {
    "unit": Shape("Req_IsSourceUnit", text="Req_FileName", members=True),
    "package": Shape("Req_IsPackage", text="Req_PackageName", members=True),
    "import": Shape("Req_IsImport", text="Req_ImportPath", context=False),
    "class": Shape("Req_IsClass", (("sort", "Req_ClassSort"),), members=True),
    "abstract": Shape("Req_IsAbstractClass", members=True),
    "family": Shape("Req_IsFamily", (("sort", "Req_FamilySort"),), members=True),
    "owned_family": Shape("Req_IsOwnedFamily", (("sort", "Req_ClassSort"),), members=True),
    "family_case": Shape("Req_IsNamedCase", members=True),
    "metadata": Shape("Req_IsFamilyMetadata", members=True),
    "payload": Shape("Req_IsFamilyPayload", members=True),
    "alias": Shape("Req_IsAlias", (("definition", "Req_AliasDefinition"),), context=False),
    "define": Shape("Req_IsDeclaredType", (("sort", "Req_DeclaredSort"),), context=False),
    "field": Shape("Req_IsField", (("type", "Req_HasType"),), context=False),
    "parameter": Shape("Req_IsParameter", (("type", "Req_HasType"),), context=False),
    "variable": Shape("Req_IsStorageDeclaration", (("type", "Req_HasType"), ("initializer", "Req_Initializer")), context=False),
    "parameters": Shape("Req_IsParameterList", members=True),
    "arguments": Shape("Req_IsArgumentList", members=True),
    "initializers": Shape("Req_IsInitializerList", members=True),
    "block": Shape("Req_IsBlock", members=True),
    "function": Shape("Req_IsFunction", (("parameters", "Req_Parameters"), ("returns", "Req_ReturnView"), ("body", "Req_Body"))),
    "constructor": Shape("Req_IsConstructor", (("parameters", "Req_Parameters"), ("returns", "Req_ReturnView"), ("body", "Req_Body"))),
    "contract": Shape("Req_IsContractImplementation", (("contract", "Req_CompleteContract"), ("body", "Req_Body"))),
    "required": Shape("Req_IsRequiredMethod", (("parameters", "Req_Parameters"), ("returns", "Req_ReturnView"))),
    "formation": Shape("Req_IsFormation", (("parameters", "Req_Parameters"), ("returns", "Req_ReturnView"), ("body", "Req_Body"))),
    "introduction": Shape("Req_IsIntroduction", (("parameters", "Req_Parameters"), ("returns", "Req_ReturnView"), ("body", "Req_Body"))),
    "case_function": Shape("Req_IsCaseIntroduction", (("parameters", "Req_Parameters"), ("returns", "Req_ReturnView"), ("body", "Req_Body"))),
    "assign": Shape("Req_IsAssignment", (("target", "Req_AssignmentTarget"), ("value", "Req_AssignedValue"))),
    "print": Shape("Req_IsPrint", (("value", "Req_PrintedValue"),)),
    "return": Shape("Req_IsReturn", (("value", "Req_ReturnedValue"),)),
    "require": Shape("Req_IsRequire", (("value", "Req_RequiredValue"),)),
    "evaluate": Shape("Req_IsExpressionStatement", (("value", "Req_EvaluatedValue"),)),
    "check": Shape("Req_IsCheck", (("value", "Req_CheckSubject"),)),
    "if": Shape("Req_IsIf", (("condition", "Req_Condition"), ("then", "Req_Then"), ("else", "Req_Else"))),
    "while": Shape("Req_IsWhile", (("condition", "Req_Condition"), ("body", "Req_StatementBody"))),
    "match": Shape("Req_IsMatch", (("subject", "Req_Subject"),), members=True),
    "match_case": Shape("Req_IsMatchCase", (("layout", "Req_CasePattern"), ("body", "Req_StatementBody"))),
    "reference": Shape("", text="Req_NameReference", context=False),
    "family_reference": Shape("", text="Req_FamilyReferencePath", context=False),
    "integer": Shape("", text="Req_IntValue", context=False),
    "float": Shape("", text="Req_FloatValue", context=False),
    "string": Shape("", text="Req_StringValue", context=False),
    "bool": Shape("", text="Req_BoolValue", context=False),
    "nil": Shape("Req_IsNilExpression", context=False),
    "sort": Shape("", text="Req_SortLevel", context=False),
    "view": Shape("Req_IsView", (("semantic", "Req_SemanticType"), ("layout", "Req_Layout"))),
    "arrow": Shape("Req_IsArrow", (("domain", "Req_Domain"), ("codomain", "Req_Codomain"))),
    "dependent_arrow": Shape("Req_IsDependentArrow", (("binder", "Req_Binder"), ("codomain", "Req_Codomain"))),
    "annotation": Shape("Req_IsAnnotation", (("value", "Req_AnnotatedValue"), ("view", "Req_AnnotatedView"))),
    "member": Shape("Req_IsMemberProjection", (("receiver", "Req_Receiver"),), "Req_MemberName"),
    "call": Shape("Req_IsCall", (("callee", "Req_Callee"), ("arguments", "Req_Arguments"))),
    "record": Shape("Req_IsRecordConstruction", (("type", "Req_ConstructionType"), ("initializers", "Req_Initializers"))),
    "initializer": Shape("Req_IsFieldInitializer", (("value", "Req_InitializerValue"),), "Req_FieldName"),
}
OPERATORS = {
    "add": "Req_Add", "subtract": "Req_Subtract", "multiply": "Req_Multiply",
    "divide": "Req_Divide", "remainder": "Req_Remainder", "equal": "Req_Equal",
    "not_equal": "Req_NotEqual", "less": "Req_Less", "less_equal": "Req_LessEqual",
    "greater": "Req_Greater", "greater_equal": "Req_GreaterEqual",
    "and_also": "Req_AndAlso", "or_else": "Req_OrElse", "and": "Req_And", "or": "Req_Or",
    "not": "Req_Not", "positive": "Req_Positive", "negative": "Req_Negative",
}
FLAGS = {
    "public": "Req_IsPublic", "const": "Req_IsConst", "static": "Req_IsStatic",
    "procedure": "Req_IsProcedure", "type_only": "Req_IsTypeOnly", "unnamed": "Req_IsUnnamed",
}
SCALARS = {name: "Req_Is" + name for name in ("Int", "Bool", "Float", "String")}
NAMED = {
    "class", "abstract", "family", "owned_family", "family_case", "field", "parameter",
    "variable", "alias", "define", "function", "constructor", "contract", "required",
    "formation", "introduction", "case_function", "match_case",
}
OPTIONAL = {"sort", "returns", "initializer", "else", "layout"}
STATEMENTS = {"variable", "alias", "assign", "print", "return", "require", "evaluate", "if", "while", "match"}
ITEMS = STATEMENTS | {"class", "abstract", "family", "owned_family", "function",
                      "constructor", "contract", "define", "import", "check"}
MEMBERS = {
    "unit": {"package"}, "package": ITEMS,
    "class": {"field", "alias"}, "abstract": {"alias", "required"},
    "family": {"family_case"}, "family_case": {"field", "alias", "case_function"},
    "owned_family": {"metadata", "payload"},
    "metadata": {"field", "alias", "formation"},
    "payload": {"field", "alias", "introduction"},
    "parameters": {"parameter"}, "initializers": {"initializer"},
    "block": STATEMENTS, "match": {"match_case"},
}

SHAPES["main"] = Shape("Req_IsMain", members=True)
MEMBERS["main"] = ITEMS
LOCAL_ROLES = {
    ("print", "value"): "Req_PrintValue", ("return", "value"): "Req_ReturnValue",
    ("require", "value"): "Req_RequireValue", ("evaluate", "value"): "Req_EvalValue",
    ("assign", "target"): "Req_SetTarget", ("assign", "value"): "Req_SetValue",
    ("check", "value"): "Req_CheckValue",
    ("if", "condition"): "Req_IfCondition", ("if", "then"): "Req_ThenBody",
    ("if", "else"): "Req_ElseBody",
    ("while", "condition"): "Req_WhileCondition", ("while", "body"): "Req_LoopBody",
    ("match", "subject"): "Req_MatchValue",
    ("match_case", "layout"): "Req_CaseType", ("match_case", "body"): "Req_CaseBody",
    ("view", "semantic"): "Req_SemanticTypeRef", ("view", "layout"): "Req_LayoutRef",
    ("arrow", "domain"): "Req_DomainType", ("arrow", "codomain"): "Req_CodomainType",
    ("dependent_arrow", "binder"): "Req_BoundParam", ("dependent_arrow", "codomain"): "Req_CodomainType",
    ("member", "receiver"): "Req_OnReceiver",
    ("call", "callee"): "Req_CallTarget", ("call", "arguments"): "Req_CallInputs",
    ("record", "type"): "Req_RecordType", ("record", "initializers"): "Req_RecordValues",
    ("initializer", "value"): "Req_FieldValue",
    ("annotation", "value"): "Req_ViewValue", ("annotation", "view"): "Req_ViewType",
    ("contract", "contract"): "Req_ContractType",
}
for _callable in ("function", "constructor", "contract", "required", "formation", "introduction", "case_function"):
    LOCAL_ROLES[(_callable, "parameters")] = "Req_Params"
    LOCAL_ROLES[(_callable, "body")] = "Req_FunctionBody"
ROLE_KINDS = {
    "parameters": "parameters", "arguments": "arguments", "initializers": "initializers",
    "body": "block", "then": "block", "else": "block", "binder": "parameter",
}
SEQUENCES = {"main", "unit", "package", "parameters", "arguments", "initializers", "block"}
ELIDE_MARKERS = {
    "field", "parameter", "variable", "parameters", "arguments", "initializers", "block",
    "alias", "define", "print", "return", "require", "evaluate", "assign", "check",
    "if", "while", "match", "match_case", "view", "arrow", "dependent_arrow",
    "member", "call", "record", "initializer", "annotation", "contract",
}
ROLE_SEEDS = {"alias": "Req_AliasDefinition", "define": "Req_DeclaredSort"}
LOCAL_SEEDS = {
    "print": "Req_PrintValue", "return": "Req_ReturnValue", "require": "Req_RequireValue",
    "evaluate": "Req_EvalValue", "assign": "Req_SetTarget", "check": "Req_CheckValue",
    "if": "Req_IfCondition", "while": "Req_WhileCondition", "match": "Req_MatchValue",
    "match_case": "Req_CaseType", "view": "Req_SemanticTypeRef", "arrow": "Req_DomainType",
    "dependent_arrow": "Req_BoundParam", "member": "Req_OnReceiver", "call": "Req_CallTarget",
    "record": "Req_RecordType", "initializer": "Req_FieldValue", "annotation": "Req_ViewValue",
    "contract": "Req_ContractType",
}
EFFECTS = {
    "print": "Req_PrintExpr", "return": "Req_ReturnExpr", "require": "Req_RequireExpr",
    "evaluate": "Req_EvalExpr", "check": "Req_CheckExpr",
}


@lru_cache(maxsize=1)
def catalogue() -> tuple[dict[str, tuple[str, ...]], tuple]:
    text = SPEC.read_text()
    signatures = {}
    for name, raw in re.findall(r"^    (Req_\w+)\(([^()]*)\)$", text, re.M):
        parameters = tuple(part.strip() for part in raw.split(","))
        if name in signatures and signatures[name] != parameters:
            raise fail(f"Conflicting catalogue signature {name}")
        signatures[name] = parameters
    rules = [compile_rule(block, signatures) for block in re.findall(r"^<![\s\S]*?!>", text, re.M)]
    for shape in SHAPES.values():
        for predicate, expected in (
            *(([(shape.marker, ("x",))]) if shape.marker else []),
            *(([(shape.text, ("x", "v"))]) if shape.text else []),
            *((predicate, ("x", "y")) for _, predicate in shape.roles),
        ):
            if signatures.get(predicate) != expected:
                raise fail(f"Semantic profile signature missing: {predicate}")
    return signatures, tuple(rules)


@dataclass(frozen=True)
class Fact:
    owner: str
    predicate: str
    targets: tuple[str, ...]
    literal: str | None = None


@dataclass(frozen=True)
class Entity:
    path: str
    context: bool
    parent: str
    reference: str | None = None
    children: list[str] = field(default_factory=list)
    ordered: bool = False


class SemanticGraph:
    def __init__(self) -> None:
        self.entities = {"global": Entity("global", True, "")}
        self.facts: dict[Fact, None] = {}
        self.derived: dict[Fact, str] = {}
        self.serial = 0
        self.signatures = catalogue()[0]

    def entity(self, parent: str, preferred: str = "", *, context: bool = False,
               reference: str | None = None, exact: bool = False, ordered: bool = False) -> str:
        if len(self.entities) >= MAX_ENTITIES:
            raise LanguageError("limit", "Too many semantic entities")
        if parent not in self.entities or not self.entities[parent].context:
            raise fail("An entity's owner must be an existing context")
        valid = re.fullmatch(r"(?!global$|node$|ref$)[A-Za-z_][A-Za-z0-9_]*", preferred)
        local = preferred if valid else ""
        if not local or f"{parent}.{local}" in self.entities:
            if exact:
                raise fail(f"Duplicate or reserved graph name {preferred}")
            while True:
                self.serial += 1
                local = f"_g{self.serial}"
                if f"{parent}.{local}" not in self.entities:
                    break
        path = f"{parent}.{local}"
        if ordered and not context:
            raise fail("Only contexts can be ordered")
        self.entities[path] = Entity(path, context, parent, reference, ordered=ordered)
        self.entities[parent].children.append(path)
        return path

    def add(self, owner: str, predicate: str, *targets: str, literal: str | None = None,
            reason: str = "") -> bool:
        signatures, _ = catalogue()
        signature = signatures.get(predicate)
        if signature is None:
            raise fail(f"Unknown predicate {predicate}; checked facts cannot be forged")
        wanted = sum(not is_literal(parameter) for parameter in signature)
        if (len(targets) != wanted or literal is None and "v" in signature
                or literal is not None and not any(map(is_literal, signature))):
            raise fail(f"Wrong signature for {predicate}")
        if owner not in self.entities or not self.entities[owner].context:
            raise fail("A fact's owner must be a context")
        if any(target not in self.entities for target in targets):
            raise fail(f"Unknown target in {predicate}")
        if len({owner, *targets}) != len(targets) + 1:
            raise fail(f"Owner/argument output targets must be pairwise distinct in {predicate}")
        if literal is not None:
            try:
                literal.encode("utf-8")
            except UnicodeEncodeError as error:
                raise fail("Literals require valid Unicode scalar values") from error
        fact = Fact(owner, predicate, tuple(targets), literal)
        if fact in self.facts:
            return False
        if len(self.facts) >= 1_000_000:
            raise LanguageError("limit", "Too many semantic facts")
        self.facts[fact] = None
        if reason:
            self.derived[fact] = reason
        return True

    def decorate(self) -> None:
        self.apply_rules(catalogue()[1])

    def apply_rules(self, rules) -> None:
        original_facts, original_derived = self.facts, self.derived
        self.facts, self.derived = self.facts.copy(), self.derived.copy()
        committed = False
        try:
            while True:
                before = len(self.facts)
                index = defaultdict(list)
                for fact in self.facts:
                    index[fact.owner, fact.predicate].append(fact)
                for rule in rules:
                    for owner, env in matches(self, rule, index):
                        for context, predicate, targets, literal in conclusions(self, rule, owner, env):
                            self.add(context, predicate, *targets, literal=literal, reason=rule.text)
                if len(self.facts) == before:
                    break
            committed = True
        finally:
            if not committed:
                self.facts, self.derived = original_facts, original_derived

    def render(self, decorated: bool = False) -> str:
        selected = [fact for fact in self.facts if decorated or fact not in self.derived]
        by_owner = defaultdict(list)
        for fact in selected:
            by_owner[fact.owner].append(fact)
        inline_predicates = {shape.text for shape in SHAPES.values() if shape.text} | set(EFFECTS.values()) | {
            "Req_HasNamedType", "Req_ReturnsNamedType",
        }
        lines = []
        def walk(path: str, depth: int) -> None:
            entity = self.entities[path]
            indent = "    " * depth
            local = path.rsplit(".", 1)[-1]
            if not entity.context:
                if entity.reference is not None:
                    lines.append(indent + f"ref({entity.reference}) {local};")
                else:
                    lines.append(indent + f"node {local};")
                return
            opening, closing = ("[", "]") if entity.ordered else ("{", "}")
            lines.append(indent + local + opening)
            grouped = set()
            for child in entity.children:
                walk(child, depth + 1)
                if not self.entities[child].context:
                    for fact in by_owner[path]:
                        if fact.targets == (child,) and fact.predicate in inline_predicates:
                            args = child.rsplit(".", 1)[-1]
                            if fact.literal is not None:
                                args += "," + json.dumps(fact.literal, ensure_ascii=True)
                            lines[-1] += " " + fact.predicate + "(" + args + ");"
                            grouped.add(fact)
            for fact in by_owner[path]:
                if fact in grouped:
                    continue
                args = [target.rsplit(".", 1)[-1] if self.entities[target].parent == path else target
                        for target in fact.targets]
                if fact.literal is not None:
                    args.append(json.dumps(fact.literal, ensure_ascii=True))
                lines.append(indent + "    " + fact.predicate + "(" + ",".join(args) + ");")
            lines.append(indent + closing)
        walk("global", 0)
        result = "\n".join(lines) + "\n"
        if len(result) > MAX_REQ:
            raise LanguageError("limit", "Semantic Req text exceeds the size limit")
        return result

    def snapshot(self) -> dict[str, int]:
        graph = Graph()
        handles = {"global": graph.root}
        for path, entity in self.entities.items():
            if path == "global":
                continue
            targets = [handles[entity.parent]]
            if entity.reference is not None:
                targets.append(handles[entity.reference])
            if len(set(targets)) != len(targets):
                raise fail("A ref cannot target its own owning context")
            create = graph.create_context if entity.context else graph.create_entity
            node = create(len(targets))
            for slot, target in enumerate(targets):
                graph.edit_link(node, slot, target)
            handles[path] = node
        for fact in self.facts:
            targets = [handles[fact.owner], *(handles[target] for target in fact.targets)]
            payload = json.dumps([fact.predicate, fact.literal], ensure_ascii=True).encode()
            node = graph.create_node(len(targets), value=payload)
            for slot, target in enumerate(targets):
                graph.edit_link(node, slot, target)
        snapshot = graph.commit()
        return {"entities": len(self.entities) - 1, "facts": len(self.facts),
                "physicalNodes": len(snapshot.node_order),
                "orderedContexts": sum(entity.ordered for entity in self.entities.values())}


REQ_GRAMMAR = r"""
start: "global" "{" entry* "}"
?entry: "node" NAME ";" -> node
      | NAME "{" entry* "}" -> context
      | NAME "[" entry* "]" -> sequence
      | "ref" "(" path ")" NAME ";" -> reference
      | NAME "(" path ("," path)? ("," STRING)? ")" ";" -> fact
path: NAME ("." NAME)*
NAME: /[A-Za-z_][A-Za-z0-9_]*/
STRING: /"(?:[^"\\\x00-\x1f]|\\.)*"/
%import common.WS
%ignore WS
%ignore /\/\/[^\n]*/
%ignore /(?s:\/\*.*?\*\/)/
"""


@lru_cache(maxsize=1)
def req_parser():
    return Lark(REQ_GRAMMAR, parser="lalr")


def parse_req(text: str) -> SemanticGraph:
    if not isinstance(text, str):
        raise fail("Req input must be text")
    if len(text) > MAX_REQ:
        raise LanguageError("limit", "Req graph exceeds conversion size limit")
    try:
        tree = req_parser().parse(text)
    except UnexpectedInput as error:
        raise LanguageError("req", error.get_context(text, span=30).strip(),
                            max(1, error.line), max(1, error.column)) from error
    graph = SemanticGraph()
    def path_value(node: Tree) -> str:
        return ".".join(str(child) for child in node.children)
    def resolve(owner: str, source: str) -> str:
        target = source if source == "global" or source.startswith("global.") else owner + "." + source
        if target not in graph.entities:
            raise fail(f"Unknown or forward target {source} in {owner}; qualify outer names explicitly")
        return target
    def visit(entries, owner: str, depth: int = 0) -> None:
        if depth > 80:
            raise LanguageError("limit", "Req context nesting exceeds 80 levels")
        for entry in entries:
            kind = str(entry.data)
            if kind == "node":
                graph.entity(owner, str(entry.children[0]), exact=True)
            elif kind in {"context", "sequence"}:
                child = graph.entity(owner, str(entry.children[0]), context=True, exact=True, ordered=kind == "sequence")
                visit(entry.children[1:], child, depth + 1)
            elif kind == "reference":
                target = resolve(owner, path_value(entry.children[0]))
                graph.entity(owner, str(entry.children[1]), reference=target, exact=True)
            else:
                predicate, *arguments = entry.children
                targets, literal = [], None
                for argument in arguments:
                    if isinstance(argument, Tree):
                        targets.append(resolve(owner, path_value(argument)))
                    else:
                        try:
                            literal = json.loads(str(argument))
                        except ValueError as error:
                            raise fail("Invalid JSON literal") from error
                graph.add(owner, str(predicate), *targets, literal=literal)
    visit(tree.children, "global")
    return graph


class Encoder:
    def __init__(self) -> None:
        self.graph = SemanticGraph()
        self.owners: list[tuple[str, Meaning, str]] = []

    def entered(self, value: Meaning, identity: str, parent: str) -> None:
        pass

    def encode_member(self, value: Meaning, parent: str) -> str:
        return self.encode(value, parent)

    def encode(self, value: Meaning, parent: str, preferred: str = "") -> str:
        if value.kind in EFFECTS:
            identity = self.encode(value.need("value"), parent, preferred)
            self.graph.add(parent, EFFECTS[value.kind], identity)
            return identity
        if value.kind in OPERATORS:
            operands = self.graph.entity(parent, context=True, ordered=True)
            args = [value.need("operand")] if value.kind in UNARY.values() else [value.need("left"), value.need("right")]
            entries = [self.encode_member(argument, operands) for argument in args]
            self.order(operands, entries)
            result = self.graph.entity(parent)
            self.graph.add(parent, OPERATORS[value.kind], operands, result)
            return result
        shape = SHAPES.get(value.kind)
        if shape is None:
            raise fail(f"No semantic graph shape for {value.kind}")
        preferred = value.value if value.kind in NAMED else preferred
        ordered = shape.context and (value.kind in SEQUENCES or shape.members and len(value.members) > 1)
        identity = self.graph.entity(parent, preferred, context=shape.context, ordered=ordered)
        if value.kind in NAMED and (identity.rsplit(".", 1)[-1] != value.value):
            self.graph.add(parent, "Req_SourceName", identity, literal=value.value)
        if shape.marker and value.kind not in ELIDE_MARKERS:
            self.graph.add(parent, shape.marker, identity)
        if shape.text:
            self.graph.add(parent, shape.text, identity, literal=value.value)
        self.entered(value, identity, parent)
        if value.kind in {"function", "constructor", "contract"}:
            self.owners.append((identity, value, parent))
        for flag in value.flags:
            self.graph.add(parent, FLAGS[flag], identity)
        roles = dict(shape.roles)
        for role, child in value.roles:
            if role == "type" and value.kind in {"field", "parameter", "variable"} and child.kind == "reference":
                if child.value in SCALARS:
                    self.graph.add(parent, SCALARS[child.value], identity)
                else:
                    self.graph.add(parent, "Req_HasNamedType", identity, literal=child.value)
                continue
            if role == "returns" and child.kind == "reference":
                self.graph.add(parent, "Req_ReturnsNamedType", identity, literal=child.value)
                continue
            target = self.encode(child, identity if shape.context else parent, role)
            local = LOCAL_ROLES.get((value.kind, role))
            if local:
                self.graph.add(identity, local, target)
            else:
                self.graph.add(parent, roles[role], identity, target)
        members = [self.encode_member(child, identity) for child in value.members]
        self.order(identity, members)
        return identity

    def link_owners(self) -> None:
        classes = defaultdict(dict)
        source_names = {fact.targets[0]: fact.literal for fact in self.graph.facts
                        if fact.predicate == "Req_SourceName"}
        for fact in self.graph.facts:
            if fact.predicate in {"Req_IsClass", "Req_IsAbstractClass"}:
                identity = fact.targets[0]
                classes[self.graph.entities[identity].parent][
                    source_names.get(identity) or identity.rsplit(".", 1)[-1]] = identity
        for identity, value, parent in self.owners:
            selector = value.value if value.kind == "constructor" and "." not in value.value else value.value.rpartition(".")[0]
            owner = classes[parent].get(selector.rsplit(".", 1)[-1])
            if owner is not None:
                predicate = ("Req_ConstructorClass" if value.kind == "constructor" else
                             "Req_StaticOwner" if "static" in value.flags else "Req_InstanceMethod")
                self.graph.add(parent, predicate, identity, owner)

    def order(self, owner: str, entries: list[str]) -> None:
        if self.graph.entities[owner].ordered:
            return
        for earlier, later in zip(entries, entries[1:]):
            self.graph.add(owner, "Req_After", later, earlier)


class Decoder:
    def __init__(self, graph: SemanticGraph) -> None:
        self.graph = graph
        self.by_subject = defaultdict(list)
        self.by_owner = defaultdict(list)
        self.operators = {}
        self.effects = {}
        self.used: set[Fact] = set()
        self.visited: set[str] = set()
        self.active: set[str] = set()
        for fact in graph.facts:
            if fact.predicate in EFFECTS.values():
                if fact.targets[0] in self.effects:
                    raise fail("An expression occurrence cannot carry multiple statements")
                self.effects[fact.targets[0]] = fact
            if fact.predicate in OPERATORS.values():
                result = fact.targets[1]
                if result in self.operators:
                    raise fail("An expression result has conflicting operators")
                self.operators[result] = fact
            self.by_subject[fact.targets[0]].append(fact)
            self.by_owner[fact.owner].append(fact)
        self.auxiliary = {fact.targets[0] for fact in self.operators.values()}
        self.role_targets = {fact.targets[1] for fact in graph.facts
                             if any(fact.predicate == predicate for shape in SHAPES.values()
                                    for _, predicate in shape.roles)}
        self.role_targets.update(fact.targets[0] for fact in graph.facts if fact.predicate in LOCAL_ROLES.values())

    def facts(self, identity: str, predicate: str) -> list[Fact]:
        values = [fact for fact in self.by_subject[identity] if fact.predicate == predicate]
        self.used.update(values)
        return values

    def one(self, identity: str, predicate: str) -> Fact | None:
        values = self.facts(identity, predicate)
        if len(values) > 1:
            raise fail(f"Conflicting {predicate} on {identity}")
        return values[0] if values else None

    def ordered(self, owner: str, entries: list[str]) -> list[str]:
        if len(entries) < 2:
            return entries
        edges = [fact for fact in self.graph.facts if fact.owner == owner and fact.predicate == "Req_After"
                 and all(target in entries for target in fact.targets)]
        if self.graph.entities[owner].ordered:
            self.used.update(edges)
            positions = {entry: index for index, entry in enumerate(entries)}
            if any(positions[fact.targets[0]] <= positions[fact.targets[1]] for fact in edges):
                raise fail(f"Req_After contradicts ordered context {owner}")
            return entries
        if not edges:
            if owner == "global" and all(any(
                fact.predicate == "Req_IsSourceUnit" for fact in self.by_subject[entry]
            ) for entry in entries):
                # Source filenames, not this unordered map's allocation order,
                # determine project-file ordering in Nod.
                return entries
            declarations = {SHAPES[kind].marker for kind in {
                "class", "abstract", "family", "owned_family", "function",
                "constructor", "contract", "define", "import",
            }}
            if owner == "global" and all(any(
                fact.predicate in declarations for fact in self.by_subject[entry]
            ) for entry in entries):
                # Nod registers these declarations before checking uses;
                # this unordered root set contains no executable items.
                return entries
            raise fail(f"Semantic list {owner} needs an ordered [...] context or explicit Req_After relations")
        self.used.update(edges)
        remaining, result = set(entries), []
        while remaining:
            ready = [entry for entry in entries if entry in remaining
                     and not any(later == entry and earlier in remaining for fact in edges
                                 for later, earlier in [fact.targets])]
            if len(ready) != 1:
                raise fail(f"Cyclic or ambiguous semantic ordering in {owner}")
            result.append(ready[0])
            remaining.remove(ready[0])
        return result

    def decode(self, identity: str, default_kind: str = "") -> Meaning:
        if identity in self.active:
            raise fail("Cyclic expression/body relationships cannot be emitted")
        if len(self.active) > 200:
            raise LanguageError("limit", "Semantic expression nesting exceeds 200 levels")
        self.active.add(identity)
        self.visited.add(identity)
        try:
            return self._decode(identity, default_kind)
        finally:
            self.active.remove(identity)

    def role_value(self, target: str, owner: str, default_kind: str = "") -> Meaning:
        return self.decode(target, default_kind)

    def _decode(self, identity: str, default_kind: str, effect: bool = True) -> Meaning:
        if effect and identity in self.effects:
            fact = self.effects[identity]
            self.used.add(fact)
            operand = self._decode(identity, "", effect=False)
            if operand.kind in ITEMS | {"field", "parameter", "unit", "package", "main"}:
                raise fail("An effect operand must describe an expression, not a declaration")
            return term(next(kind for kind, predicate in EFFECTS.items() if predicate == fact.predicate), value=operand)
        entity = self.graph.entities[identity]
        if entity.reference is not None:
            # A reference position denotes the same semantic value, not a copied field.
            return self.decode(entity.reference)
        if identity in self.operators:
            fact = self.operators[identity]
            self.used.add(fact)
            operands = fact.targets[0]
            self.visited.add(operands)
            values = [self.decode(child) for child in self.ordered(
                operands, [child for child in self.graph.entities[operands].children
                           if child not in self.auxiliary and child not in self.role_targets])]
            kind = next(kind for kind, predicate in OPERATORS.items() if predicate == fact.predicate)
            wanted = 1 if kind in UNARY.values() else 2
            if len(values) != wanted:
                raise fail(f"{fact.predicate} needs {wanted} operands")
            return term(kind, **({"operand": values[0]} if wanted == 1 else {"left": values[0], "right": values[1]}))
        candidates = []
        for kind, shape in SHAPES.items():
            if (shape.marker and any(fact.predicate == shape.marker for fact in self.by_subject[identity])
                    or shape.text and any(fact.predicate == shape.text for fact in self.by_subject[identity])):
                candidates.append(kind)
        for kind, predicate in LOCAL_SEEDS.items():
            if any(fact.predicate == predicate for fact in self.by_owner[identity]) and kind not in candidates:
                candidates.append(kind)
        for kind, predicate in ROLE_SEEDS.items():
            if any(fact.predicate == predicate for fact in self.by_subject[identity]) and kind not in candidates:
                candidates.append(kind)
        # Refined classifications are checked by decoration, not alternative constructors.
        if "contract" in candidates:
            candidates = [kind for kind in candidates if kind != "function"]
        if "owned_family" in candidates:
            candidates = [kind for kind in candidates if kind != "family"]
        if "dependent_arrow" in candidates:
            candidates = [kind for kind in candidates if kind != "arrow"]
        if len(candidates) > 1:
            raise fail(f"Ambiguous semantic kind on {identity}: {candidates}")
        kind = candidates[0] if candidates else default_kind
        if not kind and any(fact.predicate in {*SCALARS.values(), "Req_HasNamedType", "Req_HasType", "Req_HasView"}
                            for fact in self.by_subject[identity]):
            kind = "variable"
        if not kind:
            raise fail(f"Unclassified semantic entity {identity}")
        shape = SHAPES[kind]
        if entity.context != shape.context:
            raise fail(f"{kind} must be a {'context' if shape.context else 'plain entity'}")
        if shape.marker:
            self.facts(identity, shape.marker)
        flags = tuple(flag for flag, predicate in FLAGS.items() if self.one(identity, predicate))
        allowed_flags = {
            "public": NAMED - {"parameter", "match_case"},
            "const": {"field", "parameter", "variable"},
            "static": {"function", "contract"},
            "procedure": {"function", "required"},
            "type_only": {"view"},
            "unnamed": {"field", "parameter"},
        }
        if any(kind not in allowed_flags[flag] for flag in flags):
            raise fail(f"Invalid modifier on {kind}")
        source_name = self.one(identity, "Req_SourceName")
        value = source_name.literal if source_name is not None else identity.rsplit(".", 1)[-1] if kind in NAMED else ""
        if shape.text:
            fact = self.one(identity, shape.text)
            if fact is None or fact.literal is None:
                raise fail(f"{identity} needs {shape.text}")
            value = fact.literal
        if value is None:
            raise fail("Missing semantic value")
        if kind in {"function", "constructor", "contract"}:
            selectors = [(predicate, fact) for predicate in (
                "Req_InstanceMethod", "Req_StaticOwner", "Req_ConstructorClass")
                         if (fact := self.one(identity, predicate)) is not None]
            if len(selectors) > 1:
                raise fail("A callable has conflicting owners")
            if selectors:
                predicate, fact = selectors[0]
                if (predicate == "Req_ConstructorClass") != (kind == "constructor"):
                    raise fail("Constructor ownership is not method ownership")
                if predicate == "Req_StaticOwner" and "static" not in flags:
                    flags = (*flags, "static")
                if predicate == "Req_InstanceMethod" and "static" in flags:
                    raise fail("Instance method cannot also be static")
                owner = fact.targets[1]
                if not any(row.predicate in {"Req_IsClass", "Req_IsAbstractClass"}
                           for row in self.by_subject[owner]):
                    raise fail("A callable owner must be a declared class")
                owner_name_fact = self.one(owner, "Req_SourceName")
                owner_name = owner_name_fact.literal if owner_name_fact else owner.rsplit(".", 1)[-1]
                if not owner_name:
                    raise fail("A callable owner needs a name")
                if not source_name and "." not in value:
                    value = owner_name + "." + value
                elif value != owner_name and value.rpartition(".")[0].rsplit(".", 1)[-1] != owner_name:
                    raise fail("Callable name and owner relation disagree")
        if "unnamed" in flags:
            value = ""
        if kind in NAMED and value:
            pattern = r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*"
            if not re.fullmatch(pattern, value) or (
                "." in value and kind not in {"function", "constructor", "contract"}):
                raise fail(f"Invalid source identifier {value!r}")
        if kind in {"reference", "import", "package", "member", "initializer"}:
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*", value):
                raise fail(f"Invalid name/path {value!r}")
        if kind == "family_reference" and value and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*", value):
            raise fail("Invalid selected-family projection")
        if kind in {"integer", "sort"} and not re.fullmatch(r"0|[1-9][0-9]{0,1023}", value):
            raise fail("Invalid nonnegative integer value")
        if kind == "float" and not re.fullmatch(r"[0-9]+\.[0-9]+([eE][+-]?[0-9]+)?|[0-9]+[eE][+-]?[0-9]+", value):
            raise fail("Invalid Float literal value")
        if kind == "bool" and value not in {"true", "false"}:
            raise fail("Bool literal must be true or false")
        roles, role_targets = {}, set()
        for role, predicate in shape.roles:
            fact = self.one(identity, predicate)
            local = LOCAL_ROLES.get((kind, role))
            local_facts = [candidate for candidate in self.by_owner[identity] if candidate.predicate == local]
            self.used.update(local_facts)
            if len(local_facts) > 1 or fact and local_facts:
                raise fail(f"Conflicting {role} on {identity}")
            shortcut = self.one(identity, "Req_HasNamedType" if role == "type" else "Req_ReturnsNamedType") if role in {"type", "returns"} else None
            if shortcut:
                if fact or local_facts or not shortcut.literal or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*", shortcut.literal):
                    raise fail(f"Invalid or conflicting named {role} on {identity}")
            scalar = []
            if role == "type":
                scalar = [scalar for scalar, requirement in SCALARS.items() if self.one(identity, requirement)]
                if len(scalar) > 1 or scalar and (fact or shortcut):
                    raise fail(f"Conflicting binding types on {identity}")
            if scalar:
                roles[role] = term("reference", scalar[0])
            elif shortcut:
                roles[role] = term("reference", shortcut.literal)
            elif fact or local_facts:
                target = fact.targets[1] if fact else local_facts[0].targets[0]
                roles[role] = self.role_value(target, identity, ROLE_KINDS.get(role, ""))
                role_targets.add(target)
            elif role not in OPTIONAL:
                raise fail(f"{kind} needs role {role}")
        if kind in {"function", "required"}:
            if ("procedure" in flags) == ("returns" in roles):
                raise fail("Callable must specify either a result or procedure, not both")
        if kind == "view" and (("type_only" in flags) == ("layout" in roles)):
            raise fail("A view needs either a layout or type-only erasure")
        auxiliary = set(role_targets)
        for role_target in role_targets:
            if role_target in self.operators:
                auxiliary.add(self.operators[role_target].targets[0])
        members = []
        if shape.members:
            remaining = [child for child in entity.children if child not in auxiliary
                         and child not in self.auxiliary and child not in self.role_targets]
            default = ("field" if kind in {"class", "family_case", "metadata", "payload"} else
                       "parameter" if kind == "parameters" else "")
            members = [self.decode(child, default) for child in self.ordered(identity, remaining)]
            allowed = MEMBERS.get(kind)
            if allowed is not None and any(member.kind not in allowed for member in members):
                raise fail(f"Invalid declaration/statement in {kind} scope")
            if kind == "arguments" and any(member.kind in ITEMS or member.kind in {"field", "parameter", "unit", "package"} for member in members):
                raise fail("Arguments must be expressions, not declarations/statements")
        elif entity.context and any(child not in self.visited for child in entity.children):
            raise fail(f"Unexpected unconnected members in {identity}")
        return term(kind, value, members=members, flags=flags, **roles)

    def root(self) -> Meaning:
        root = self.graph.entities["global"]
        members = [child for child in root.children if child not in self.auxiliary and child not in self.role_targets]
        result = term("project", members=[self.decode(child) for child in self.ordered("global", members)])
        if any(member.kind not in ITEMS | {"unit", "package", "main"} for member in result.members):
            raise fail("Invalid top-level semantic entity")
        if self.visited != set(self.graph.entities) - {"global"}:
            missing = set(self.graph.entities) - self.visited - {"global"}
            raise fail(f"Unconnected entities: {', '.join(sorted(missing)[:4])}")
        closure = SemanticGraph()
        closure.entities = self.graph.entities
        closure.facts = dict.fromkeys(self.used)
        closure.decorate()
        unused = set(self.graph.facts) - set(closure.facts)
        if unused:
            fact = next(iter(unused))
            raise fail(f"Fact has no semantic emitter: {fact.predicate} on {fact.targets[0]}")
        return result
