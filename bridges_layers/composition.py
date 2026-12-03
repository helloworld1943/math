"""Generic reader/matcher for the declarative graph-composition schema.

No Nod, Lark, or language-specific per-relation predicates are used here.
"""

from dataclasses import dataclass
from pathlib import Path
import re

from .x_syntax import Ref, XError
from .composition_constraints import parse_constraint, KINDS, subjects, check_constraint, validate_topology, validate_ownership

PATH = Path(__file__).with_name("composition.lark")


@dataclass(frozen=True)
class Schema:
    arguments: str
    role: str = ""
    repeat: bool = False
    rest: str = ""


class Composition:
    def __init__(self, source: str):
        self.source = source
        self.schemas = {}
        self.groups = {}
        self.templates = {}
        self.constraints = []
        self.ownership = None
        self.entry = None
        self.context = None
        self.reach_skip = set()
        statements, current = [], ""
        for line in source.splitlines():
            line = line.partition("//")[0].strip()
            if not line:
                continue
            if line.startswith("|"):
                if not current:
                    raise ValueError("A schema continuation needs a preceding rule")
                current += " " + line
            else:
                if current:
                    statements.append(current)
                current = line
        if current:
            statements.append(current)
        rules = {}
        for statement in statements:
            if statement.startswith("%"):
                parts = statement.split()
                if parts[0] == "%context":
                    if len(parts) != 2 or self.context is not None:
                        raise ValueError(f"Invalid context metadata: {statement}")
                    self.context = parts[1]
                    continue
                if parts[0] in ("%ownership", "%entry", "%reach_skip"):
                    directive, *values = parts
                    if directive == "%reach_skip":
                        if not values:
                            raise ValueError("A reachability exclusion needs a relation name")
                        self.reach_skip.update(values)
                    else:
                        expected = 3 if directive == "%ownership" else 2
                        if len(values) != expected or any(not value.isdigit() for value in values[1:]):
                            raise ValueError(f"Invalid build metadata: {statement}")
                        attribute = "ownership" if directive == "%ownership" else "entry"
                        if getattr(self, attribute) is not None:
                            raise ValueError(f"Duplicate {directive} metadata")
                        setattr(self, attribute, (values[0], *(int(value) for value in values[1:])))
                    continue
                if parts[0][1:] in KINDS:
                    self.constraints.append(parse_constraint(statement))
                    continue
                directive, name = parts[:2]
                if not re.fullmatch(r"Req_[A-Za-z_0-9]+", name) or name in self.schemas:
                    raise ValueError(f"Invalid/duplicate composition name {name}")
                if directive == "%group" and len(parts) == 2:
                    self.schemas[name] = Schema("n")
                    self.groups[name] = ()
                elif directive in ("%entity", "%relation"):
                    role = parts[2] if directive == "%entity" else ""
                    options = parts[3:] if role else parts[2:]
                    if not re.fullmatch(r"[nsi](?: [nsi])*(?: n\*)?(?: repeat)?", " ".join(options)):
                        raise ValueError(f"Invalid argument shape for {name}")
                    shape = "".join(option for option in options if option in ("n", "s", "i"))
                    self.schemas[name] = Schema(shape, role, "repeat" in options, "n" if "n*" in options else "")
                else:
                    raise ValueError(f"Invalid composition declaration {statement}")
            else:
                name, separator, body = statement.partition(":")
                if not separator or name in rules:
                    raise ValueError(f"Invalid/duplicate composition rule {statement}")
                rules[name] = body.strip()
        if set(rules) != set(self.schemas):
            raise ValueError("Every declared Req needs exactly one composition rule")
        for name, body in rules.items():
            alternatives = [part.strip() for part in body.split("|")]
            if name in self.groups:
                if any(value not in self.schemas for value in alternatives):
                    raise ValueError(f"Unknown group alternative in {name}")
                self.groups[name] = tuple(alternatives)
            else:
                tuples = []
                for alternative in alternatives:
                    if not alternative.startswith("(") or not alternative.endswith(")"):
                        raise ValueError(f"Expected an argument tuple in {name}")
                    items = tuple(item.strip() for item in alternative[1:-1].split(","))
                    for index, item in enumerate(items):
                        base = item.removesuffix("*")
                        if base not in self.schemas and base not in ("node", "text", "integer"):
                            raise ValueError(f"Unknown template operand {item}")
                        if item.endswith("*") and index != len(items) - 1:
                            raise ValueError("Only a final template operand may repeat")
                    tuples.append(items)
                self.templates[name] = tuple(tuples)
        for name in self.groups:
            self.expand(name)
        self.validate_constraints()
        for metadata in (self.ownership, self.entry):
            if metadata is not None:
                name, *slots = metadata
                if name not in self.schemas or any(
                    slot >= len(self.schemas[name].arguments) or self.schemas[name].arguments[slot] != "n"
                    for slot in slots
                ):
                    raise ValueError(f"Invalid graph build metadata for {name}")
        if not self.reach_skip <= self.schemas.keys():
            raise ValueError("Unknown reachability-exclusion relation")
        if self.context is not None and (
            self.context not in self.schemas or self.schemas[self.context] != Schema("n")
        ):
            raise ValueError("Context metadata needs a unary, non-classifying relation")

    def validate_constraints(self):
        for constraint in self.constraints:
            kind, selectors = constraint.kind, constraint.selector
            count = {"ordered": 3, "owned": (3, 4), "unique": 2}.get(kind)
            if count is not None:
                choices = (count,) if isinstance(count, int) else count
                if len(selectors) not in choices:
                    raise ValueError(f"Invalid constraint {constraint.source}")
                name = selectors[0]
                if name not in self.schemas or name in self.groups:
                    raise ValueError(f"Unknown edge relation {name}")
                slots = selectors[1:3] if kind in ("owned", "ordered") else selectors[1:2]
                for slot in slots:
                    if not slot.rstrip("*").isdigit():
                        raise ValueError(f"Invalid argument slot in {constraint.source}")
                    index = int(slot.rstrip("*"))
                    spec = self.schemas[name]
                    if index >= len(spec.arguments) and not (slot.endswith("*") and spec.rest and index == len(spec.arguments)):
                        raise ValueError(f"Argument slot outside {name}")
                spec = self.schemas[name]
                if kind in ("owned", "ordered"):
                    if selectors[1].endswith("*") or spec.arguments[int(selectors[1])] != "n":
                        raise ValueError(f"The owning slot must be a fixed node argument: {constraint.source}")
                    child = selectors[2]
                    expected = "i" if kind == "ordered" else "n"
                    if (kind == "ordered" and child.endswith("*") or
                            (spec.arguments[int(child.rstrip("*"))] if int(child.rstrip("*")) < len(spec.arguments)
                             else spec.rest) != expected):
                        raise ValueError(f"Invalid index/child slot type: {constraint.source}")
                    if child.endswith("*") and spec.rest != "n":
                        raise ValueError(f"A variadic child slot needs a declared node tail: {constraint.source}")
                if kind == "owned" and len(selectors) == 4 and selectors[3] != "placement":
                    raise ValueError(f"Unknown owned-edge flag in {constraint.source}")
                continue
            names = list(selectors) if kind == "placed" else [selectors[0], *(
                item.split("=", 1)[1] if item.startswith(("owner=", "owner!=")) else item.lstrip("!")
                for item in selectors[1:])]
            names += list(constraint.operands[2:] if kind == "children" else constraint.operands)
            if kind == "children":
                if len(constraint.operands) < 3:
                    raise ValueError(f"Missing child alternatives in {constraint.source}")
                relation, slot = constraint.operands[:2]
                if (relation not in self.schemas or not slot.isdigit()
                        or int(slot) >= len(self.schemas[relation].arguments)
                        or self.schemas[relation].arguments[int(slot)] != "n"):
                    raise ValueError(f"Invalid child constraint {constraint.source}")
            if any(name not in self.schemas for name in names):
                raise ValueError(f"Unknown constraint name in {constraint.source}")

    def validate_graph(self, model, invoke=None):
        if model.structure_validated:
            return model.structure_report
        for row in model.records:
            if invoke:
                invoke("Req_CompositionTemplate", row.id)
            else:
                self.validate(row, model)
                if row.name in self.groups:
                    model.consumed.add(row.id)
            if row.name == self.context:
                model.consumed.add(row.id)
        if invoke:
            invoke("Req_CompositionOwnership", model.goal)
        else:
            validate_ownership(model)
        for index, constraint in enumerate(self.constraints):
            if constraint.kind in ("ordered", "owned", "placed", "unique"):
                continue
            for symbol in subjects(constraint, model, self):
                if invoke:
                    invoke("Req_CompositionConstraint", index, symbol)
                else:
                    check_constraint(constraint, symbol, model, self)
        report = invoke("Req_CompositionTopology", model.goal) if invoke else validate_topology(model, self)
        model.structure_report = report
        model.structure_validated = True
        return report

    def expand(self, name, active=()):
        if name not in self.groups:
            return (name,)
        if name in active:
            raise ValueError(f"Cyclic composition group {name}")
        return tuple(dict.fromkeys(value for alternative in self.groups[name]
                                   for value in self.expand(alternative, (*active, name))))

    def validate(self, row, model):
        if row.name == self.context and row.arguments[0].name not in model.contexts:
            raise XError(f"{row.name} requires a context declaration", row.line, "composition")
        if row.name in self.groups:
            allowed = self.expand(row.name)
            subject = row.arguments[0].name
            support = [other for other in model.by_subject[subject]
                       if other.id < row.id and other.name in allowed]
            if not support:
                raise XError(f"{row.name}({subject}) requires an earlier supporting fact on {subject}: "
                             + " | ".join(allowed), row.line, "composition")
            return {"template": row.name, "support": support[0].id}
        for template in self.templates[row.name]:
            repeated = template[-1].endswith("*")
            fixed = len(template) - int(repeated)
            if len(row.arguments) < fixed or not repeated and len(row.arguments) != fixed:
                continue
            expected = (*template[:fixed], *((template[-1][:-1],) * (len(row.arguments) - fixed)))
            if all(self.matches(value, name, model) for value, name in zip(row.arguments, expected)):
                return {"template": "(" + ", ".join(template) + ")", "support": None}
        raise XError(f"Composition mismatch for {row.name}: expected " +
                     " | ".join("(" + ", ".join(template) + ")" for template in self.templates[row.name]),
                     row.line, "composition")

    def matches(self, value, name, model):
        if name == "text":
            return isinstance(value, str)
        if name == "integer":
            return type(value) is int and value >= 0
        if not isinstance(value, Ref):
            return False
        if name == "node":
            return value.name in model.definitions
        if name == self.context:
            return value.name in model.contexts
        return model.definitions[value.name].name in self.expand(name)

    def report(self):
        return {"file": "bridges_layers/composition.lark", "source": self.source,
                "constraints": [item.source for item in self.constraints],
                "build": {"ownership": self.ownership, "entry": self.entry,
                          "reachSkip": sorted(self.reach_skip), "context": self.context},
                "groups": [{"name": name, "alternatives": values, "expanded": self.expand(name)}
                           for name, values in self.groups.items()],
                "templates": [{"name": name, "alternatives": values} for name, values in self.templates.items()]}

    def excerpt(self, name):
        if name in self.groups:
            return name + ": " + " | ".join(self.groups[name])
        if name in self.templates:
            template = name + ":\n    " + "\n  | ".join("(" + ", ".join(items) + ")"
                                                       for items in self.templates[name])
            constraints = [item.source for item in self.constraints if name in item.selector or name in item.operands]
            return template + ("\n\n" + "\n".join(constraints) if constraints else "")
        return "Derived checking judgment; not a written X composition relation."


COMPOSITION = Composition(PATH.read_text(encoding="utf-8"))
