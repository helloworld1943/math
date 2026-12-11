"""Semantic Nod forms encoded as named role maps and shared declarations."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

from nod.language import LanguageError

from .reductions import BINARY, UNARY, Meaning, term
from .semantic_graph import RelGraph, Relation, fail


@dataclass(frozen=True)
class Form:
    relation: str
    roles: tuple[tuple[str, str], ...] = ()
    members: str = ""


FORMS = {
    "main": Form("Core_Main", members="item"),
    "unit": Form("Core_Source", members="package"),
    "package": Form("Core_Package", members="item"),
    "class": Form("Core_Class", members="field"),
    "abstract": Form("Core_Abstract", members="required"),
    "family": Form("Core_Family", members="family_case"),
    "owned_family": Form("Core_OwnedFamily", members="family_section"),
    "family_case": Form("Core_CaseLayout", members="field"),
    "metadata": Form("Core_Metadata", members="field"),
    "payload": Form("Core_Payload", members="field"),
    "alias": Form("Core_Alias", (("definition", "definition"),)),
    "define": Form("Core_Define", (("sort", "sort"),)),
    "function": Form("Core_Method", (("owner", "owner"), ("parameters", "params"), ("body", "body"))),
    "constructor": Form("Core_Constructor", (("owner", "owner"), ("parameters", "params"), ("body", "body"))),
    "contract": Form("Core_Contract", (("owner", "owner"), ("contract", "type"), ("body", "body"))),
    "required": Form("Core_Required", (("parameters", "params"),)),
    "formation": Form("Core_Formation", (("parameters", "params"), ("body", "body"))),
    "introduction": Form("Core_Introduction", (("parameters", "params"), ("body", "body"))),
    "case_function": Form("Core_CaseConstructor", (("parameters", "params"), ("body", "body"))),
    "assign": Form("Core_Assign", (("target", "target"), ("value", "value"))),
    "call": Form("Core_Call", (("callee", "callee"), ("arguments", "args"))),
    "record": Form("Core_Record", (("type", "type"), ("initializers", "fields"))),
    "member": Form("Core_Project", (("receiver", "receiver"),)),
    "view": Form("Core_View", (("layout", "layout"), ("semantic", "type"))),
    "erased_view": Form("Core_TypeOnly", (("semantic", "type"),)),
    "arrow": Form("Core_Arrow", (("domain", "domain"), ("codomain", "codomain"))),
    "dependent_arrow": Form("Core_Dependent", (("binder", "param"), ("codomain", "codomain"))),
    "annotation": Form("Core_As", (("value", "value"), ("view", "type"))),
    "if": Form("Core_If", (("condition", "condition"), ("then", "then"))),
    "while": Form("Core_While", (("condition", "condition"), ("body", "body"))),
    "match": Form("Core_Match", (("subject", "subject"), ("cases", "cases"))),
    "match_case": Form("Core_CaseOf", (("layout", "layout"), ("body", "body"))),
}
BINARY_RELATIONS = {
    "add": "Core_Add", "subtract": "Core_Subtract", "multiply": "Core_Multiply",
    "divide": "Core_Divide", "remainder": "Core_Remainder", "equal": "Core_Equal",
    "not_equal": "Core_NotEqual", "less": "Core_Less", "less_equal": "Core_LessEqual",
    "greater": "Core_Greater", "greater_equal": "Core_GreaterEqual",
    "and_also": "Core_AndAlso", "or_else": "Core_OrElse", "and": "Core_And", "or": "Core_Or",
}
UNARY_RELATIONS = {"not": "Core_Not", "positive": "Core_Positive", "negative": "Core_Negative"}
FORMS.update({kind: Form(name, (("left", "left"), ("right", "right"))) for kind, name in BINARY_RELATIONS.items()})
FORMS.update({kind: Form(name, (("operand", "operand"),)) for kind, name in UNARY_RELATIONS.items()})
BY_RELATION = {form.relation: kind for kind, form in FORMS.items()}
PRIMITIVES = {name: "Core_" + name for name in ("Int", "Bool", "Float", "String", "Type", "Prop")}
LITERALS = {
    "integer": "Core_Integer", "float": "Core_Decimal", "string": "Core_Text",
    "bool": "Core_Boolean", "sort": "Core_Sort", "reference": "Core_Name",
    "family_reference": "Core_Selected", "import": "Core_Import",
}
EFFECTS = {"print": "Core_Print", "return": "Core_Return", "require": "Core_Require", "evaluate": "Core_Eval", "check": "Core_Check"}
FLAGS = {flag: "Core_" + flag.capitalize() for flag in ("public", "const", "static", "procedure", "unnamed")}
CALLABLES = {"function", "constructor", "contract", "required", "formation", "introduction", "case_function"}
CLASSES = {"class", "abstract", "family", "owned_family", "family_case", "metadata", "payload"}
BINDINGS = {"field", "parameter", "variable"}
NAMED = BINDINGS | (CLASSES - {"metadata", "payload"}) | CALLABLES | {"alias", "define", "match_case", "package"}
LISTS = {"parameters", "arguments", "initializers", "block", "cases"}
SUGGESTIONS = {
    "add": "sum", "subtract": "difference", "multiply": "product", "divide": "quotient",
    "remainder": "remainder", "equal": "equal", "not_equal": "different",
    "assign": "assign", "if": "branch", "while": "loop", "match": "match",
    "view": "view", "erased_view": "type_only", "arrow": "arrow", "dependent_arrow": "dependent",
    "annotation": "as", "record": "record",
    "metadata": "metadata", "payload": "payload",
}


def suggested(value: Meaning) -> str:
    if value.kind in EFFECTS:
        return value.kind.replace("evaluate", "eval") + "_" + suggested(value.need("value"))
    if value.kind in {"reference", "name"}:
        return value.value.rsplit(".", 1)[-1] or "value"
    if value.kind == "call":
        callee = suggested(value.need("callee"))
        return "construct" if callee[:1].isupper() else callee
    if value.kind == "assign":
        return "set_" + suggested(value.need("target"))
    return SUGGESTIONS.get(value.kind, "value")


class Encoder:
    def __init__(self) -> None:
        self.graph = RelGraph()
        self.kinds: dict[str, str] = {}
        self.meanings: dict[str, Meaning] = {}
        self.names: dict[str, dict[str, str]] = defaultdict(dict)
        self.fields: dict[str, dict[str, str]] = defaultdict(dict)
        self.parameters: dict[str, str] = {}
        self.receivers: dict[str, str] = {}
        self.methods: dict[str, dict[str, str]] = defaultdict(dict)
        self.groups: dict[tuple[str, str, bool], list[str]] = defaultdict(list)

    def lookup(self, spelling: str, scope: str) -> str | None:
        while scope:
            if spelling in self.names[scope]:
                return self.names[scope][spelling]
            params = self.parameters.get(scope)
            if params and spelling in self.names[params]:
                return self.names[params][spelling]
            scope = self.graph.entities[scope].parent
        return None

    def receiver(self, scope: str) -> str | None:
        while scope:
            if self.kinds.get(scope) in CALLABLES:
                return self.receivers.get(scope)
            scope = self.graph.entities[scope].parent
        return None

    def bound(self, value: Meaning, scope: str) -> str | None:
        if value.kind != "reference":
            return None
        parts = value.value.split(".")
        if parts[0] == "this":
            receiver = self.receiver(scope)
            return self.fields[receiver].get(parts[1]) if receiver and len(parts) == 2 else None
        base = self.lookup(parts[0], scope)
        if base is None or len(parts) == 1:
            return base
        if len(parts) == 2 and self.kinds.get(base) in CLASSES:
            target = self.methods[base].get(parts[1]) or self.fields[base].get(parts[1])
            if target and self.kinds.get(target) != "field":
                return target
        return None

    def note(self, identity: str, value: Meaning) -> None:
        parent = self.graph.entities[identity].parent
        self.kinds[identity], self.meanings[identity] = value.kind, value
        if value.kind in NAMED and value.kind not in {
            "field", "constructor", "formation", "introduction", "case_function", "match_case",
        }:
            self.names[parent][value.value] = identity
        if value.kind == "match_case":
            self.names[identity][value.value] = identity
        if value.kind in {"field", "alias"} and self.kinds.get(parent) in CLASSES:
            self.fields[parent][value.value] = identity
        if value.kind == "parameters":
            self.parameters[parent] = identity
        if value.kind == "parameter" and "unnamed" in value.flags:
            owner = self.graph.entities[parent].parent
            receiver = self.receivers.get(owner)
            declared = value.role("type")
            if receiver and declared is not None and declared.kind == "reference":
                prototype = self.fields[receiver].get(declared.value)
                if prototype and self.kinds[prototype] == "field":
                    self.names[parent][declared.value] = identity

    def relation(self, identity: str, name: str, *members: str, payload: str | None = None) -> None:
        owner = self.graph.entities[identity].parent
        arguments = (identity, *members)
        if any((rel.owner, rel.name, rel.arguments, rel.payload) == (owner, name, arguments, payload)
               for rel in self.graph.relations):
            return
        attachable = (not members or self.graph.entities[identity].context and all(
            self.graph.entities[member].parent == identity for member in members
        ))
        candidates = self.groups[owner, identity, attachable]
        group = next((candidate for candidate in candidates if not any(
            rel.owner == owner and rel.group == candidate and rel.name == name
            for rel in self.graph.relations
        )), None)
        if group is None:
            suffix = 1
            group = f"v{suffix}"
            while owner + "." + group in self.graph.entities or (owner, group) in self.graph.groups:
                suffix += 1
                group = f"v{suffix}"
            candidates.append(group)
        self.graph.add(owner, name, *arguments, payload=payload, group=group)

    def label(self, identity: str, source: str) -> None:
        if identity.rsplit(".", 1)[-1] != source:
            self.relation(identity, "Core_Label", payload=source)

    def encode_returns(self, identity: str, value: Meaning, owner_ref: str | None = None) -> None:
        if value.kind == "reference" and value.value in PRIMITIVES:
            self.relation(identity, "Core_ReturnType", payload=value.value)
            return
        owner_target = (self.reference_target(owner_ref) or owner_ref) if owner_ref is not None else None
        if (owner_target is not None and self.kinds.get(owner_target) in {"class", "abstract"}
                and self.bound(value, identity) == owner_target):
            target = owner_ref
        else:
            target = self.encode(value, identity, "result")
        self.relation(identity, "Core_Returns", target)

    def encode(self, value: Meaning, parent: str, preferred: str = "") -> str:
        if value.kind in EFFECTS:
            identity = self.encode(value.need("value"), parent, preferred or suggested(value))
            self.relation(identity, EFFECTS[value.kind])
            return identity
        if value.kind == "initializer":
            identity = self.encode(value.need("value"), parent, value.value)
            self.label(identity, value.value)
            return identity
        if value.kind == "reference":
            bound = self.bound(value, parent)
            if bound is not None and bound != parent:
                return self.reference(parent, preferred or suggested(value), bound)
            parts = value.value.split(".")
            base = self.lookup(parts[0], parent)
            if len(parts) > 1 and base is not None and base != parent:
                identity = self.reference(parent, preferred or suggested(value), base)
                self.relation(identity, "Core_Select", payload=".".join(parts[1:]))
                return identity

        original_kind = value.kind
        if value.kind == "view" and "type_only" in value.flags:
            value = term("erased_view", **dict(value.roles))
        if value.kind == "match":
            value = term("match", **dict(value.roles), cases=term("cases", members=value.members))
        roles = dict(value.roles)
        owner_name = ""
        if value.kind in {"function", "constructor", "contract"}:
            owner_name = value.value if value.kind == "constructor" and "." not in value.value else value.value.rpartition(".")[0]
            if not owner_name:
                raise fail("An external callable needs an explicit class owner")
            roles = {"owner": term("reference", owner_name), **roles}
            owner = self.lookup(owner_name, parent)
        elif value.kind in {"formation", "introduction", "case_function"}:
            owner = parent
        else:
            owner = None

        binding_type = roles.pop("type") if value.kind in BINDINGS else None
        simple_type = binding_type if binding_type is not None and binding_type.kind == "reference" else None
        form = FORMS.get(value.kind)
        context = bool(form or value.kind in LISTS or binding_type is not None and (
            simple_type is None or "initializer" in roles))
        if simple_type is not None and "initializer" in roles:
            initializer = roles["initializer"]
            if (initializer.kind == "reference" and initializer.value.split(".")[0] != value.value
                    and self.bound(initializer, parent) is not None):
                context = False
        if value.kind in {*BINARY_RELATIONS, *UNARY_RELATIONS, "assign", "call", "member"} and form:
            direct = [self.bound(roles[role], parent) for role, _ in form.roles]
            if direct and all(target is not None and target != parent for target in direct) and len(set(direct)) == len(direct):
                context = False
        kind = "sequence" if value.kind in LISTS | {"main", "unit", "package"} or form and form.members and len(value.members) > 1 else "context"
        desired = value.value if value.kind in NAMED else preferred or suggested(value)
        source_label = value.value
        default_constructor = value.kind == "constructor" and value.value == owner_name
        if value.kind in {"function", "constructor", "contract"}:
            desired = "create_" + owner_name.replace(".", "_") if default_constructor else value.value.rsplit(".", 1)[-1]
            source_label = value.value.rsplit(".", 1)[-1]
        if "unnamed" in value.flags:
            desired = "argument"
        if value.kind == "unit":
            desired = value.value.replace(".nod", "").replace("/", "_")
        identity = self.graph.declare(parent, desired or preferred or "value", kind if context else "node", fresh=True)
        self.note(identity, value if original_kind != "view" else term("view", **dict(value.roles)))
        if owner is not None and value.kind in CALLABLES:
            self.methods[owner][source_label] = identity
            if "static" not in value.flags:
                self.receivers[identity] = owner
        if value.kind in NAMED and not default_constructor and "unnamed" not in value.flags:
            self.label(identity, source_label)
        if default_constructor:
            self.relation(identity, "Core_Default")
        for flag in value.flags:
            if flag in FLAGS:
                self.relation(identity, FLAGS[flag])
        if value.kind in LISTS:
            for index, member in enumerate(value.members):
                self.encode(member, identity, f"arg{index + 1}" if value.kind == "arguments" else suggested(member))
            return identity
        if value.kind in LITERALS:
            if value.kind == "reference" and value.value in PRIMITIVES:
                self.relation(identity, PRIMITIVES[value.value])
            else:
                self.relation(identity, LITERALS[value.kind], payload=value.value)
            return identity
        if value.kind == "nil":
            self.relation(identity, "Core_Nil")
            return identity
        if value.kind == "unit":
            self.relation(identity, "Core_File", payload=value.value)
        if value.kind == "member":
            self.relation(identity, "Core_Label", payload=value.value)

        if binding_type is not None:
            if simple_type is not None:
                if simple_type.value in PRIMITIVES:
                    self.relation(identity, PRIMITIVES[simple_type.value])
                else:
                    self.relation(identity, "Core_TypeName", payload=simple_type.value)
            else:
                target = self.encode(binding_type, identity, "type")
                self.relation(identity, "Core_Typed", target)
            if "initializer" in roles:
                target = self.bound(roles["initializer"], identity)
                if target is None or target == identity:
                    target = self.encode(roles["initializer"], identity, suggested(roles["initializer"]))
                self.relation(identity, "Core_Init", target)
            return identity
        if form is None:
            raise fail(f"No Rel form for {value.kind}")
        role_targets = []
        for semantic_role, rel_role in form.roles:
            if semantic_role == "body" and "returns" in roles:
                owner_ref = role_targets[0] if role_targets and form.roles[0][0] == "owner" else None
                self.encode_returns(identity, roles["returns"], owner_ref)
            child = roles[semantic_role]
            if semantic_role == "owner" and owner is not None:
                role_targets.append(owner)
            else:
                declaration = self.bound(child, identity)
                if declaration is not None and declaration != identity and declaration not in role_targets:
                    role_targets.append(declaration)
                else:
                    role_targets.append(self.encode(child, identity, rel_role))
        self.relation(identity, form.relation, *role_targets)
        if "returns" in roles and "body" not in dict(form.roles):
            self.encode_returns(identity, roles["returns"])
        if value.kind in {"class", "family", "owned_family"} and "sort" in roles:
            target = self.encode(roles["sort"], identity, "sort")
            self.relation(identity, "Core_Universe", target)
        if value.kind == "if" and "else" in roles:
            target = self.encode(roles["else"], identity, "else_body")
            self.relation(identity, "Core_Else", target)
        for member in value.members:
            self.encode(member, identity)
        return identity


    def reference(self, parent: str, name: str, declaration: str) -> str:
        identity = self.graph.declare(parent, name, fresh=True)
        self.relation(identity, "Core_Reference", declaration)
        return identity

    def reference_target(self, identity: str) -> str | None:
        return next((relation.arguments[1] for relation in self.graph.relations
                     if relation.name == "Core_Reference" and relation.arguments[0] == identity), None)


ITEMS = {"class", "abstract", "family", "owned_family", "function", "constructor", "contract",
         "alias", "define", "variable", "import", "check", "assign", "print", "return", "require",
         "evaluate", "if", "while", "match"}
STATEMENTS = ITEMS - {"class", "abstract", "family", "owned_family", "function", "constructor",
                      "contract", "define", "import", "check"}
ALLOWED_MEMBERS = {
    "main": ITEMS, "package": ITEMS, "unit": {"package"},
    "class": {"field", "alias"}, "abstract": {"alias", "required"},
    "family": {"family_case"}, "family_case": {"field", "alias", "case_function"},
    "owned_family": {"metadata", "payload"},
    "metadata": {"field", "alias", "formation"},
    "payload": {"field", "alias", "introduction"},
    "parameters": {"parameter"}, "block": STATEMENTS, "cases": {"match_case"},
    "initializers": {"initializer"},
}
EXPRESSION_KINDS = set(BINARY.values()) | set(UNARY.values()) | {
    "reference", "family_reference", "integer", "float", "string", "bool", "nil", "sort",
    "view", "arrow", "dependent_arrow", "annotation", "member", "call", "record",
}


class Reader:
    def __init__(self, graph: RelGraph) -> None:
        self.graph = graph
        self.by_subject: dict[str, list[Relation]] = defaultdict(list)
        self.used: set[Relation] = set()
        self.visited: set[str] = set()
        self.active: set[str] = set()
        self.kinds: dict[str, str] = {}
        self.parameter_owners: dict[str, str] = {}
        self.receivers: dict[str, str] = {}
        self.bindings: set[str] = set()
        self.case_bindings: set[str] = set()
        self.positions = {path: position for position, path in enumerate(graph.entities)}
        for relation in graph.relations:
            if relation.roles != graph.schema[relation.name].roles:
                raise fail(f"Nod execution requires complete roles for {relation.name}; missing "
                           + ", ".join(role for role in graph.schema[relation.name].roles if role not in relation.roles))
            self.by_subject[relation.arguments[0]].append(relation)
            if relation.name in BY_RELATION:
                identity = relation.arguments[0]
                kind = BY_RELATION[relation.name]
                if identity in self.kinds and self.kinds[identity] != kind:
                    raise fail(f"{identity} has conflicting semantic forms")
                self.kinds[identity] = kind
        for relation in graph.relations:
            if relation.name == "Core_Reference":
                self.final(relation.arguments[0])
        self._index()

    def _index(self) -> None:
        binding_lists = {"global"}
        dependent_binders = set()
        for identity, kind in self.kinds.items():
            form = FORMS[kind]
            application = next(rel for rel in self.by_subject[identity] if rel.name == form.relation)
            roles = dict(zip((role for role, _ in form.roles), application.arguments[1:]))
            if kind in {"main", "package", "class", "family_case", "metadata", "payload"}:
                binding_lists.add(identity)
            for role in ("parameters", "body", "then"):
                if role in roles:
                    binding_lists.add(roles[role])
            if kind == "dependent_arrow":
                dependent_binders.add(roles["binder"])
            if kind in CALLABLES:
                self.bindings.add(identity)
                if "parameters" in roles:
                    self.parameter_owners[roles["parameters"]] = identity
                owner = roles.get("owner")
                if owner is not None and not self.has(identity, "Core_Static"):
                    self.receivers[identity] = self.final(owner)
                elif kind in {"formation", "introduction", "case_function"}:
                    self.receivers[identity] = self.graph.entities[identity].parent
            if kind in CLASSES | {"alias", "define", "package"}:
                self.bindings.add(identity)
            if kind == "match_case":
                self.bindings.add(identity)
                self.case_bindings.add(identity)
        for relation in self.graph.relations:
            if relation.name == "Core_Else":
                binding_lists.add(relation.arguments[1])
        for identity, relations in self.by_subject.items():
            eligible = self.graph.entities[identity].parent in binding_lists or identity in dependent_binders
            if eligible and not any(rel.name in EFFECTS.values() for rel in relations) and any(
                rel.name in {*PRIMITIVES.values(), "Core_TypeName", "Core_Typed", "Core_Init"}
                for rel in relations
            ):
                self.bindings.add(identity)

    def has(self, identity: str, name: str) -> bool:
        return any(relation.name == name for relation in self.by_subject[identity])

    def one(self, identity: str, name: str) -> Relation | None:
        values = [relation for relation in self.by_subject[identity] if relation.name == name]
        if len(values) > 1:
            raise fail(f"Conflicting {name} applications on {identity}")
        self.used.update(values)
        return values[0] if values else None

    def payload(self, identity: str, name: str) -> str | None:
        relation = self.one(identity, name)
        if relation is None:
            return None
        if relation.payload is None:
            raise fail(f"{name} requires its payload in the Nod profile")
        return relation.payload

    def label(self, identity: str) -> str:
        return self.payload(identity, "Core_Label") if self.has(identity, "Core_Label") else identity.rsplit(".", 1)[-1]

    def final(self, identity: str) -> str:
        seen = set()
        while (target := self.reference_target(identity)) is not None:
            if identity in seen:
                raise fail("Cyclic Core_Reference evaluation")
            seen.add(identity)
            identity = target
        return identity

    def reference_target(self, identity: str) -> str | None:
        relation = self.one(identity, "Core_Reference")
        return relation.arguments[1] if relation is not None else None

    def ancestors(self, identity: str):
        while identity:
            yield identity
            identity = self.graph.entities[identity].parent

    def path(self, value: str, *, empty: bool = False) -> str:
        if empty and value == "":
            return value
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*", value):
            raise fail(f"Invalid semantic identifier/path {value!r}")
        return value

    def callable_name(self, identity: str) -> str:
        kind = self.kinds[identity]
        name = self.path(self.label(identity))
        if "." in name:
            raise fail("A callable label names its local selector, not embedded source")
        if kind in {"function", "constructor", "contract"}:
            relation = self.one(identity, FORMS[kind].relation)
            if relation is None:
                raise fail("Missing callable relation")
            owner = self.expression(relation.arguments[1], identity)
            if owner.kind != "reference":
                raise fail("An external callable owner must name a class")
            return owner.value if kind == "constructor" and self.has(identity, "Core_Default") else owner.value + "." + name
        return name

    def source_reference(self, target: str, use: str) -> Meaning:
        kind = self.kinds.get(target)
        parent = self.graph.entities[target].parent
        ancestors = set(self.ancestors(use))
        name = self.label(target)
        if kind == "package":
            return term("reference", self.path(name))
        if kind in CALLABLES:
            return term("reference", self.callable_name(target))
        if target in self.case_bindings:
            if target not in ancestors:
                raise fail("A case binding is visible only in its own case body")
            return term("reference", self.path(name))
        if self.kinds.get(parent) in CLASSES and (target not in self.kinds or kind == "alias"):
            if kind == "alias":
                return term("reference", name if parent in ancestors else self.label(parent) + "." + name)
            if any(self.receivers.get(scope) == parent for scope in ancestors):
                return term("reference", "this." + self.path(name))
            raise fail(f"Field {target} needs a matching current receiver")
        parameter_owner = self.parameter_owners.get(parent)
        if parameter_owner is not None:
            if parameter_owner not in ancestors:
                raise fail(f"Parameter {target} is outside this invocation scope")
            if self.has(target, "Core_Unnamed"):
                declared = self.binding_type(target, set())
                if declared.kind != "reference":
                    raise fail("Unnamed schema parameter has no stable name")
                name = declared.value
        elif parent not in ancestors:
            raise fail(f"Binding {target} is outside the lexical scope of {use}")
        self.path(name)
        # The target identity must not silently resolve to a shadowing name
        # when adapted to the shared kernel's symbol-based description ABI.
        nearest = None
        for scope in self.ancestors(use):
            if self.kinds.get(scope) in CLASSES:
                continue
            containers = [scope, *(params for params, owner in self.parameter_owners.items() if owner == scope)]
            for container in containers:
                for candidate in self.graph.members.get(container, []):
                    if candidate not in self.bindings or self.positions[candidate] > self.positions[use]:
                        continue
                    candidate_name = name if candidate == target else self.label(candidate)
                    if candidate_name == name:
                        nearest = candidate
                        break
                if nearest is not None:
                    break
            if nearest is not None:
                break
        if nearest is not None and nearest != target:
            if self.kinds.get(parent) not in {"main", "package"} and parent != "global":
                raise fail(f"Binding {target} is shadowed at this use site")
            package = self.label(parent) if self.kinds.get(parent) == "package" else "main"
            name = package + "." + name
        return term("reference", name)

    def relation_roles(self, identity: str, name: str) -> dict[str, str] | None:
        relation = self.one(identity, name)
        if relation is None:
            return None
        return dict(zip(self.graph.schema[name].roles[1:], relation.arguments[1:]))

    def binding_type(self, identity: str, consumed: set[str]) -> Meaning:
        primitives = [name for name, relation in PRIMITIVES.items() if self.one(identity, relation)]
        named = self.payload(identity, "Core_TypeName")
        typed = self.relation_roles(identity, "Core_Typed")
        if len(primitives) + (named is not None) + (typed is not None) != 1:
            raise fail(f"{identity} needs exactly one declared type/view")
        if primitives:
            return term("reference", primitives[0])
        if named is not None:
            return term("reference", self.path(named))
        if typed is None:
            raise fail("Missing declared type")
        target = typed["type"]
        consumed.add(target)
        return self.expression(target, identity)

    def flags(self, identity: str, kind: str) -> tuple[str, ...]:
        result = tuple(flag for flag, relation in FLAGS.items() if self.one(identity, relation))
        allowed = {
            "public": NAMED - {"parameter", "match_case", "package"},
            "const": BINDINGS,
            "static": {"function", "contract"},
            "procedure": {"function", "required"},
            "unnamed": {"parameter", "field"},
        }
        if any(kind not in allowed[flag] for flag in result):
            raise fail(f"Invalid modifier on {kind}")
        return result

    def expression(self, identity: str, use: str) -> Meaning:
        if (identity in self.bindings and identity != use
                and self.graph.entities[identity].parent != use):
            return self.source_reference(identity, use)
        target = self.reference_target(identity)
        if target is not None:
            self.visited.add(identity)
            base = (self.source_reference(target, use) if target in self.bindings
                    else self.expression(target, use))
            selected = self.payload(identity, "Core_Select")
            if selected is not None:
                self.path(selected)
                if base.kind == "reference":
                    return term("reference", base.value + "." + selected)
                for field in selected.split("."):
                    base = term("member", field, receiver=base)
            return base
        return self.read(identity, "expression", effects=False)

    def read(self, identity: str, expected: str = "item", *, effects: bool = True) -> Meaning:
        if identity in self.active:
            raise fail(f"Cyclic semantic expression/body at {identity}")
        if len(self.active) >= 200:
            raise LanguageError("limit", "Semantic expression nesting exceeds 200 levels")
        self.active.add(identity)
        self.visited.add(identity)
        try:
            selected_effects = [(kind, relation) for kind, name in EFFECTS.items()
                                if (relation := self.one(identity, name)) is not None] if effects else []
            if len(selected_effects) > 1:
                raise fail("One occurrence cannot carry multiple executable statements")
            if selected_effects:
                kind, _ = selected_effects[0]
                value = self._read(identity, "expression")
                return term(kind, value=value)
            return self._read(identity, expected)
        finally:
            self.active.remove(identity)

    def _read(self, identity: str, expected: str) -> Meaning:
        entity = self.graph.entities[identity]
        if self.reference_target(identity) is not None:
            if expected in BINDINGS | {"parameters", "block", "cases", "initializers"}:
                raise fail(f"A {expected} declaration cannot be a reference")
            return self.expression(identity, identity)
        kind = self.kinds.get(identity)
        if kind is None and (expected in BINDINGS or expected in {"item", "required"} and identity in self.bindings):
            kind = expected if expected in BINDINGS else "variable"
        if kind in BINDINGS:
            consumed: set[str] = set()
            declared = self.binding_type(identity, consumed)
            flags = self.flags(identity, kind)
            name = "" if "unnamed" in flags else self.path(self.label(identity))
            if "." in name:
                raise fail("A binding name must be a simple identifier")
            roles = {"type": declared}
            initializer = self.relation_roles(identity, "Core_Init")
            if initializer is not None:
                if kind != "variable":
                    raise fail("Fields and parameters cannot carry storage initializers")
                consumed.add(initializer["value"])
                roles["initializer"] = self.expression(initializer["value"], identity)
            local_consumed = {target for target in consumed if self.graph.entities[target].parent == identity}
            if set(self.graph.members.get(identity, [])) != local_consumed:
                raise fail(f"Unconnected binding members in {identity}")
            return term(kind, name, flags=flags, **roles)
        if kind is None and expected in LISTS:
            kind = expected
        if kind in LISTS:
            if entity.kind != "sequence":
                raise fail(f"{kind} must use an ordered [...] context")
            member_expected = {"parameters": "parameter", "arguments": "expression",
                               "initializers": "initializer", "block": "item", "cases": "match_case"}[kind]
            members = []
            for child in self.graph.members[identity]:
                if kind == "initializers":
                    value = self.read(child, "expression", effects=False)
                    members.append(term("initializer", self.path(self.label(child)), value=value))
                else:
                    members.append(self.read(child, member_expected))
            self.check_members(kind, members)
            return term(kind, members=members)
        if kind is None:
            primitives = [name for name, relation in PRIMITIVES.items() if self.one(identity, relation)]
            literals = [(name, value) for name, relation in LITERALS.items()
                        if (value := self.payload(identity, relation)) is not None]
            nil = self.one(identity, "Core_Nil")
            if len(primitives) + len(literals) + (nil is not None) != 1:
                raise fail(f"{identity} needs one expression/type meaning")
            if primitives:
                return term("reference", primitives[0])
            if nil is not None:
                return term("nil")
            literal_kind, value = literals[0]
            if literal_kind in {"reference", "import"}:
                self.path(value)
            if literal_kind == "family_reference":
                self.path(value, empty=True)
            if literal_kind in {"integer", "sort"} and not re.fullmatch(r"0|[1-9][0-9]{0,1023}", value):
                raise fail(f"Invalid {literal_kind} literal")
            if literal_kind == "float" and not re.fullmatch(r"[0-9]+\.[0-9]+([eE][+-]?[0-9]+)?|[0-9]+[eE][+-]?[0-9]+", value):
                raise fail("Invalid decimal literal")
            if literal_kind == "bool" and value not in {"true", "false"}:
                raise fail("Boolean literal must be true or false")
            return term(literal_kind, value)
        if not entity.context and kind not in {*BINARY_RELATIONS, *UNARY_RELATIONS, "assign", "call", "member"}:
            raise fail(f"{kind} needs a context")
        form = FORMS[kind]
        application = self.one(identity, form.relation)
        if application is None:
            raise fail("Missing semantic form")
        role_targets = dict(zip((role for role, _ in form.roles), application.arguments[1:]))
        roles, consumed = {}, set(role_targets.values())
        expected_roles = {"parameters": "parameters", "arguments": "arguments", "initializers": "initializers",
                          "body": "block", "then": "block", "cases": "cases", "binder": "parameter"}
        for role, target in role_targets.items():
            if role in expected_roles:
                roles[role] = self.read(target, expected_roles[role])
            else:
                roles[role] = self.expression(target, identity)
        returned = self.relation_roles(identity, "Core_Returns")
        return_type = self.payload(identity, "Core_ReturnType")
        if returned is not None and return_type is not None:
            raise fail("A callable needs one return description, not both Core_ReturnType and Core_Returns")
        if returned is not None or return_type is not None:
            if kind not in CALLABLES - {"contract"}:
                raise fail("Only explicit callable results can use Core_Returns or Core_ReturnType")
            if return_type is not None:
                if return_type not in PRIMITIVES:
                    raise fail("Core_ReturnType requires a primitive type name; use Core_Returns for named or compound views")
                roles["returns"] = term("reference", return_type)
            elif returned is not None:
                roles["returns"] = self.expression(returned["type"], identity)
                consumed.add(returned["type"])
        universe = self.relation_roles(identity, "Core_Universe")
        if universe:
            if kind not in {"class", "family", "owned_family"}:
                raise fail("Unexpected universe annotation")
            roles["sort"] = self.expression(universe["sort"], identity)
            consumed.add(universe["sort"])
        otherwise = self.relation_roles(identity, "Core_Else")
        if otherwise:
            if kind != "if":
                raise fail("Core_Else qualifies an if context")
            roles["else"] = self.read(otherwise["body"], "block")
            consumed.add(otherwise["body"])
        flags = self.flags(identity, kind)
        default = self.one(identity, "Core_Default")
        if default and kind != "constructor":
            raise fail("Only a constructor may be default")
        if kind in {"function", "required"} and (("procedure" in flags) == ("returns" in roles)):
            raise fail("An ordinary callable needs either a result or procedure, not both")
        if kind in {"constructor", "formation", "introduction"} and "returns" not in roles:
            raise fail("A constructor/formation requires its explicit result")
        label = self.label(identity)
        if kind in {"function", "constructor", "contract"}:
            label = self.callable_name(identity)
            roles.pop("owner")
        elif kind == "unit":
            filename = self.payload(identity, "Core_File")
            if filename is None:
                raise fail("A source unit requires Core_File")
            label = filename
        elif kind in NAMED:
            self.path(label)
            if kind != "package" and "." in label:
                raise fail("A declaration needs a simple source name")
        elif kind == "member":
            self.path(label)
        members = []
        remaining = [child for child in self.graph.members.get(identity, []) if child not in consumed]
        if form.members:
            if len(remaining) > 1 and entity.kind != "sequence":
                raise fail(f"Ordered {kind} members require [...]")
            for child in remaining:
                members.append(self.read(child, form.members))
            self.check_members(kind, members)
        elif remaining:
            raise fail(f"Unconnected operation members in {identity}")
        if kind == "erased_view":
            return term("view", flags=("type_only",), **roles)
        if kind == "match":
            return term("match", subject=roles["subject"], members=roles["cases"].members)
        return term(kind, label if kind in NAMED | {"unit", "member"} else "", members=members, flags=flags, **roles)

    def check_members(self, kind: str, members: list[Meaning]) -> None:
        allowed = ALLOWED_MEMBERS.get(kind)
        if allowed is not None and any(member.kind not in allowed for member in members):
            raise fail(f"Invalid semantic member in {kind}")
        if kind == "arguments" and any(member.kind not in EXPRESSION_KINDS for member in members):
            raise fail("Call arguments must be expressions")

    def root(self) -> Meaning:
        roots = self.graph.members["global"]
        if len(roots) > 1 and not all(self.kinds.get(child) in {"unit", "package", "class", "function", "constructor", "define"}
                                     for child in roots):
            raise fail("An executable main list needs program (Core_Main)[...]")
        members = [self.read(child) for child in roots]
        if any(member.kind not in ITEMS | {"main", "unit", "package"} for member in members):
            raise fail("Invalid top-level semantic entity")
        if self.visited != self.graph.entities.keys() - {"global"}:
            missing = self.graph.entities.keys() - self.visited - {"global"}
            raise fail(f"Unvisited semantic entities: {', '.join(sorted(missing)[:3])}")
        closure = RelGraph(self.graph.schema, imports=self.graph.imports)
        closure.rule_texts = self.graph.rule_texts
        closure.entities, closure.members = self.graph.entities, self.graph.members
        closure.relations = dict.fromkeys(self.used)
        closure.decorate()
        unused = self.graph.relations.keys() - closure.relations.keys()
        if unused:
            relation = next(iter(unused))
            raise fail(f"Relation has no validated semantic meaning: {relation.name} on {relation.arguments[0]}")
        return term("project", members=members)
