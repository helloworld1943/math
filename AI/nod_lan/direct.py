"""Bound references and receiver-relative locations for execution-oriented Req."""

from __future__ import annotations

from collections import defaultdict

from .reductions import Meaning, term
from .semantic_graph import (
    Decoder, Encoder, EFFECTS, Fact, NAMED, SCALARS, fail,
)


CALLABLES = {"function", "constructor", "contract", "required", "formation", "introduction", "case_function"}
CLASS_SCOPES = {"class", "abstract", "family", "family_case", "metadata", "payload", "owned_family"}


class DirectEncoder(Encoder):
    def __init__(self) -> None:
        super().__init__()
        self.kinds: dict[str, str] = {}
        self.names = defaultdict(dict)
        self.fields = defaultdict(dict)
        self.parameters: dict[str, str] = {}
        self.receivers: dict[str, str] = {}
        self.methods = defaultdict(dict)

    def lookup(self, spelling: str, scope: str) -> str | None:
        while scope:
            if spelling in self.names[scope]:
                return self.names[scope][spelling]
            parameters = self.parameters.get(scope)
            if parameters and spelling in self.names[parameters]:
                return self.names[parameters][spelling]
            scope = self.graph.entities[scope].parent
        return None

    def receiver(self, scope: str) -> str | None:
        while scope:
            if self.kinds.get(scope) in CALLABLES:
                return self.receivers.get(scope)
            scope = self.graph.entities[scope].parent
        return None

    def entered(self, value: Meaning, identity: str, parent: str) -> None:
        self.kinds[identity] = value.kind
        if value.kind in NAMED and value.kind not in {
            "field", "constructor", "match_case", "formation", "introduction", "case_function",
        }:
            self.names[parent][value.value] = identity
        if value.kind == "parameter" and "unnamed" in value.flags:
            owner = self.graph.entities[parent].parent
            receiver = self.receivers.get(owner)
            declared = value.role("type")
            if receiver and declared is not None and declared.kind == "reference":
                field = self.fields[receiver].get(declared.value)
                if field and self.kinds.get(field) == "field":
                    self.names[parent][declared.value] = identity
        if value.kind == "match_case":
            self.names[identity][value.value] = identity
        if value.kind in {"field", "alias"} and self.kinds.get(parent) in CLASS_SCOPES:
            self.fields[parent][value.value] = identity
        if value.kind == "parameters":
            self.parameters[parent] = identity
        if value.kind in CALLABLES:
            if value.kind in {"case_function", "formation", "introduction"}:
                owner = parent
            else:
                selector = value.value if value.kind == "constructor" and "." not in value.value else value.value.rpartition(".")[0]
                owner = self.lookup(selector, parent) if selector else None
            if owner:
                self.methods[owner][value.value.rsplit(".", 1)[-1]] = identity
                if "static" not in value.flags:
                    self.receivers[identity] = owner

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
        if len(parts) == 2 and self.kinds.get(base) in CLASS_SCOPES:
            target = self.methods[base].get(parts[1]) or self.fields[base].get(parts[1])
            if target and self.kinds.get(target) != "field":
                return target
        return None

    def encode_member(self, value: Meaning, parent: str) -> str:
        target = self.bound(value, parent)
        if target is not None:
            return self.graph.entity(parent, reference=target)
        return super().encode_member(value, parent)

    def encode(self, value: Meaning, parent: str, preferred: str = "") -> str:
        if value.kind == "reference":
            bound = self.bound(value, parent)
            if bound is not None:
                return bound
            parts = value.value.split(".")
            base = self.lookup(parts[0], parent)
            if len(parts) > 1 and base is not None:
                result = self.graph.entity(parent, preferred)
                self.graph.add(parent, "Req_Member", base, result, literal=".".join(parts[1:]))
                return result
        if value.kind == "assign":
            statement = self.graph.entity(parent, preferred, context=True)
            target = self.encode(value.need("target"), statement)
            source = self.encode(value.need("value"), statement)
            if target == source:
                source = self.graph.entity(statement, reference=source)
            self.graph.add(statement, "Req_Assign", target, source)
            return statement
        if value.kind in EFFECTS:
            operand = value.need("value")
            bound = self.bound(operand, parent)
            identity = (self.graph.entity(parent, preferred, reference=bound) if bound is not None
                        else self.encode(operand, parent, preferred))
            self.graph.add(parent, EFFECTS[value.kind], identity)
            return identity
        return super().encode(value, parent, preferred)


class DirectDecoder(Decoder):
    def __init__(self, graph) -> None:
        super().__init__(graph)
        self.binding_entities = set()
        self.parameter_owners = {}
        self.class_entities = set()
        self.member_results: dict[str, Fact] = {}
        self.callable_receivers = {}
        self.direct_assignments = {}
        self.case_bindings = set()
        self.positions = {path: position for position, path in enumerate(graph.entities)}
        for fact in graph.facts:
            if fact.predicate in {
                "Req_IsClass", "Req_IsAbstractClass", "Req_IsFamily", "Req_IsOwnedFamily", "Req_IsNamedCase",
                "Req_IsFunction", "Req_IsConstructor", "Req_IsContractImplementation", "Req_IsRequiredMethod",
                "Req_IsFormation", "Req_IsIntroduction", "Req_IsCaseIntroduction", "Req_IsAlias", "Req_IsDeclaredType",
                "Req_AliasDefinition", "Req_DeclaredSort", "Req_IsParameter", "Req_IsStorageDeclaration",
                "Req_HasNamedType", "Req_HasType", *SCALARS.values(),
            }:
                self.binding_entities.add(fact.targets[0])
            if fact.predicate in {"Req_IsClass", "Req_IsAbstractClass", "Req_IsFamily", "Req_IsOwnedFamily",
                                  "Req_IsNamedCase", "Req_IsFamilyMetadata", "Req_IsFamilyPayload"}:
                self.class_entities.add(fact.targets[0])
            if fact.predicate == "Req_Params":
                self.parameter_owners[fact.targets[0]] = fact.owner
            elif fact.predicate == "Req_Parameters":
                self.parameter_owners[fact.targets[1]] = fact.targets[0]
            elif fact.predicate in {"Req_ConstructorClass", "Req_InstanceMethod"}:
                self.callable_receivers[fact.targets[0]] = fact.targets[1]
            elif fact.predicate == "Req_Member":
                if fact.targets[1] in self.member_results:
                    raise fail("Conflicting member projections")
                self.member_results[fact.targets[1]] = fact
            elif fact.predicate == "Req_Assign":
                if fact.owner in self.direct_assignments:
                    raise fail("Each ordered assignment context must contain one assignment")
                self.direct_assignments[fact.owner] = fact
            if fact.predicate == "Req_ContractType":
                self.binding_entities.add(fact.owner)
            if fact.predicate == "Req_CaseType":
                self.binding_entities.add(fact.owner)
                self.case_bindings.add(fact.owner)
            if fact.predicate == "Req_CasePattern":
                self.binding_entities.add(fact.targets[0])
                self.case_bindings.add(fact.targets[0])
        # A family case/legacy payload function has an implicit receiver even
        # though it is not an external class-owned constructor declaration.
        for identity in graph.entities:
            if any(fact.predicate in {"Req_IsCaseIntroduction", "Req_IsIntroduction", "Req_IsFormation"}
                   for fact in self.by_subject[identity]):
                self.callable_receivers[identity] = graph.entities[identity].parent
        self.role_targets.difference_update(self.binding_entities)

    def source_name(self, identity: str) -> str:
        fact = self.one(identity, "Req_SourceName")
        return fact.literal if fact and fact.literal is not None else identity.rsplit(".", 1)[-1]

    def ancestors(self, identity: str):
        while identity:
            yield identity
            identity = self.graph.entities[identity].parent

    def binding_value(self, identity: str, use: str) -> Meaning:
        name = self.source_name(identity)
        parent = self.graph.entities[identity].parent
        ancestors = set(self.ancestors(use))
        if not name and self.parameter_owners.get(parent):
            inferred = self.one(identity, "Req_HasNamedType")
            if inferred is None or inferred.literal is None:
                raise fail("An unnamed binding has no schema-directed source name")
            name = inferred.literal
        if identity in self.case_bindings:
            if identity not in ancestors:
                raise fail("A match binding is visible only in its own case body")
            return term("reference", name)
        if parent in self.class_entities and identity not in self.class_entities:
            if any(fact.predicate in {"Req_IsAlias", "Req_AliasDefinition"} for fact in self.by_subject[identity]):
                return term("reference", name if parent in ancestors else self.source_name(parent) + "." + name)
            # Fields are locations selected on the current invocation receiver,
            # never singleton storage belonging to the class declaration.
            if any(self.callable_receivers.get(scope) == parent for scope in ancestors):
                return term("reference", "this." + name)
            raise fail(f"Field {identity} requires a matching current receiver")
        parameter_owner = self.parameter_owners.get(parent)
        if parameter_owner is not None and parameter_owner not in ancestors:
            raise fail(f"Parameter {identity} is outside this invocation scope")
        if parent not in ancestors and parameter_owner is None:
            raise fail(f"Binding {identity} is outside the lexical scope of {use}")
        if "." not in name:
            rank = self.positions
            shadow = None
            for scope in self.ancestors(use):
                containers = [scope, *(parameters for parameters, owner in self.parameter_owners.items() if owner == scope)]
                for container in containers:
                    if container in self.class_entities:
                        continue
                    for candidate in self.graph.entities[container].children:
                        if candidate not in self.binding_entities or rank[candidate] > rank[use]:
                            continue
                        candidate_name = name if candidate == identity else self.source_name(candidate)
                        if candidate_name == name:
                            shadow = candidate
                            break
                    if shadow is not None:
                        break
                if shadow is not None:
                    break
            if shadow is not None and shadow != identity:
                root_scope = parent == "global" or any(
                    fact.predicate in {"Req_IsMain", "Req_IsPackage"} for fact in self.by_subject[parent])
                if not root_scope:
                    raise fail(f"Binding {identity} is shadowed at this use site")
                package = "main"
                for scope in self.ancestors(parent):
                    package_fact = self.one(scope, "Req_PackageName")
                    if package_fact is not None:
                        if package_fact.literal is None:
                            raise fail("A package needs its exact name")
                        package = package_fact.literal
                        break
                name = package + "." + name
        return term("reference", name)

    def read(self, identity: str, use: str, default_kind: str = "") -> Meaning:
        if identity in self.binding_entities and not default_kind:
            return self.binding_value(identity, use)
        return self.decode(identity, default_kind)

    def role_value(self, target: str, owner: str, default_kind: str = "") -> Meaning:
        return self.read(target, owner, default_kind)

    def _decode(self, identity: str, default_kind: str, effect: bool = True) -> Meaning:
        if effect and identity in self.effects:
            return super()._decode(identity, default_kind, effect)
        entity = self.graph.entities[identity]
        if entity.reference is not None and entity.reference in self.binding_entities:
            return self.binding_value(entity.reference, identity)
        if identity in self.direct_assignments:
            fact = self.direct_assignments[identity]
            self.used.add(fact)
            return term("assign", target=self.read(fact.targets[0], identity),
                        value=self.read(fact.targets[1], identity))
        if identity in self.member_results:
            fact = self.member_results[identity]
            self.used.add(fact)
            if fact.literal is None:
                raise fail("A member projection needs its field path")
            import re
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*", fact.literal):
                raise fail("Invalid member path")
            receiver = self.read(fact.targets[0], identity)
            if receiver.kind == "reference":
                return term("reference", receiver.value + "." + fact.literal)
            for name in fact.literal.split("."):
                receiver = term("member", name, receiver=receiver)
            return receiver
        return super()._decode(identity, default_kind, effect)
