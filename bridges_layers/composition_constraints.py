"""Generic graph-wide schema constraints, separate from semantic Req programs."""

from dataclasses import dataclass

from .x_syntax import Ref, XError


@dataclass(frozen=True)
class Constraint:
    kind: str
    selector: tuple[str, ...]
    operands: tuple[str, ...]
    source: str


KINDS = {"ordered", "owned", "placed", "owner", "require", "oneof", "forbid",
         "unique", "ownerfact", "children"}


def parse_constraint(statement):
    head, separator, body = statement.partition(":")
    words = head.split()
    kind = words[0][1:]
    if kind not in KINDS:
        raise ValueError(f"Unknown composition constraint {words[0]}")
    selector = tuple(words[1:])
    operands = tuple(body.replace("|", " ").split()) if separator else ()
    if not selector:
        raise ValueError(f"Missing selector in {statement}")
    if kind in ("owner", "require", "oneof", "forbid", "ownerfact", "children") and not operands:
        raise ValueError(f"Missing operands in {statement}")
    return Constraint(kind, selector, operands, statement)


def subjects(constraint, model, schema):
    first, *conditions = constraint.selector
    for symbol in model.definitions:
        if not matches_fact(symbol, first, model, schema):
            continue
        applies = True
        for condition in conditions:
            if condition.startswith("owner=") or condition.startswith("owner!="):
                negative = condition.startswith("owner!=")
                expected = condition.split("=", 1)[1]
                actual = model.owners.get(symbol)
                found = actual is not None and matches_fact(actual, expected, model, schema)
                applies = applies and found != negative
            else:
                negative = condition.startswith("!")
                found = matches_fact(symbol, condition.lstrip("!"), model, schema)
                applies = applies and found != negative
        if applies:
            yield symbol


def matches_fact(symbol, name, model, schema):
    allowed = schema.expand(name)
    return any(row.name in allowed for row in model.by_subject[symbol])


def require(condition, message, line):
    if not condition:
        raise XError(message, line, "composition")


def check_constraint(constraint, symbol, model, schema):
    kind, operands = constraint.kind, constraint.operands
    row = model.definitions[symbol]
    line = row.line
    present = lambda name: matches_fact(symbol, name, model, schema)
    if kind == "owner":
        owner = model.owners.get(symbol)
        require(owner is not None and any(matches_fact(owner, name, model, schema) for name in operands),
                f"Invalid or missing lexical owner of {symbol}: {constraint.source}", line)
    elif kind == "ownerfact":
        owner = model.owners.get(symbol)
        require(owner is not None and all(matches_fact(owner, name, model, schema) for name in operands),
                f"The owner of {symbol} needs {' '.join(operands)}", line)
    elif kind == "require":
        for name in operands:
            require(present(name), f"Missing {name} for {symbol}", line)
    elif kind == "oneof":
        require(sum(present(name) for name in operands) == 1,
                f"Exactly one of {' | '.join(operands)} is required for {symbol}", line)
    elif kind == "forbid":
        for name in operands:
            require(not present(name), f"{name} is forbidden for {symbol}: {constraint.source}", line)
    elif kind == "children":
        relation, slot, *allowed = operands
        for child_row in model.properties.get((symbol, relation), ()):
            child = child_row.arguments[int(slot)].name
            require(any(matches_fact(child, name, model, schema) for name in allowed),
                    f"Invalid member {child} of {symbol}: {constraint.source}", child_row.line)
    else:
        raise ValueError(f"{kind} is a topology constraint, not a local constraint")
    return {"entity": symbol, "constraint": constraint.source}


def validate_ownership(model):
    """Ownership cycles are invalid even before selecting owner-type constraints."""
    for child, owner in model.owners.items():
        seen, current = {child}, owner
        while current in model.owners:
            require(current not in seen and len(seen) < 128,
                    f"Cyclic or excessively deep lexical ownership at {child}", model.definitions[child].line)
            seen.add(current)
            current = model.owners[current]
    return {"ownershipEdges": len(model.owners)}


def validate_topology(model, schema):
    """Validate owned links, ordered edges, placements and reachability once."""
    placements = {}
    ordered = {}
    for constraint in schema.constraints:
        kind, selector = constraint.kind, constraint.selector
        if kind in ("owner", "ownerfact", "require", "oneof", "forbid", "children"):
            continue
        if kind == "placed":
            continue
        name, *settings = selector
        for row in model.records:
            if row.name != name:
                continue
            args = row.arguments
            if kind == "ordered":
                owner_slot, index_slot = map(int, settings)
                key = (args[owner_slot].name, name)
                ordered.setdefault(key, []).append((args[index_slot], row))
            elif kind == "owned":
                owner_slot, child_slot, *flags = settings
                owner = args[int(owner_slot)].name
                child_args = args[int(child_slot.rstrip("*")):] if child_slot.endswith("*") else (
                    args[int(child_slot)],)
                for child in child_args:
                    require(model.owners.get(child.name) == owner,
                            f"{child.name} must explicitly belong to scope {owner}", row.line)
                    if "placement" in flags:
                        placements.setdefault(child.name, []).append(row)
            elif kind == "unique":
                slot = settings[0]
                values = args[int(slot.rstrip("*")):] if slot.endswith("*") else (args[int(slot)],)
                require(len(values) == len(set(values)), f"Repeated graph operand in {name}", row.line)
    for key, pairs in ordered.items():
        pairs.sort(key=lambda pair: pair[0])
        require([index for index, _ in pairs] == list(range(len(pairs))),
                f"{key[1]} positions must be unique and contiguous from zero", pairs[-1][1].line)
        model.ordered_records[key] = tuple(row for _, row in pairs)
    for child, rows in placements.items():
        require(len(rows) == 1, f"{child} has multiple ordered placements", rows[-1].line)
    for constraint in schema.constraints:
        if constraint.kind == "placed":
            for name in constraint.selector:
                for symbol in subjects(Constraint("placed", (name,), (), constraint.source), model, schema):
                    require(len(placements.get(symbol, ())) == 1,
                            f"{symbol} needs exactly one ordered placement", model.definitions[symbol].line)
    context_members = {}
    for symbol, parent in model.containers.items():
        if parent is not None:
            context_members.setdefault(parent, []).append(symbol)
    reached, pending = set(), [model.goal]
    while pending:
        symbol = pending.pop()
        if symbol in reached:
            continue
        reached.add(symbol)
        if model.containers[symbol] is not None:
            pending.append(model.containers[symbol])
        pending.extend(arg.name for row in model.by_subject[symbol] if row.name not in schema.reach_skip
                       for arg in row.arguments[1:] if isinstance(arg, Ref))
        if symbol in model.contexts:
            pending.extend(context_members.get(symbol, ()))
    require(reached == set(model.definitions), "Orphan X entities are not permitted", 1)
    return {"orderedLists": len(ordered), "placedEntities": len(placements), "reachableEntities": len(reached)}
