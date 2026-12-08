"""Grounded graph admission and literal evidence lookup, not English truth checking."""

import hashlib
import json
import re
import math
from datetime import date

from node import Graph
from .catalog import BY_NAME, KINDS, LITERAL_REQUIREMENTS


class DemoError(ValueError):
    pass


def exact_fields(value, fields, label):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise DemoError(f"{label} must have exactly these fields: {', '.join(fields)}")


def span(value, source, label):
    exact_fields(value, ("start", "end", "quote"), label)
    start, end, quote = value["start"], value["end"], value["quote"]
    if (type(start) is not int or type(end) is not int or not 0 <= start < end <= len(source)
            or not isinstance(quote, str) or quote != source[start:end]):
        raise DemoError(f"{label} must quote its exact nonempty source span (Python character offsets)")
    return dict(value)


def validate(source, proposal):
    if not isinstance(source, str) or not source.strip() or len(source) > 6000:
        raise DemoError("English text must contain 1–6000 characters")
    exact_fields(proposal, ("entities", "requirements"), "Graph proposal")
    entities, facts = proposal["entities"], proposal["requirements"]
    if not isinstance(entities, list) or not 1 <= len(entities) <= 150:
        raise DemoError("A graph needs 1–150 entities")
    if not isinstance(facts, list) or len(facts) > 400:
        raise DemoError("A graph permits at most 400 requirements")
    admitted, by_id = [], {}
    for entity in entities:
        if not isinstance(entity, dict):
            raise DemoError("Entity must be an object")
        exact_fields(entity, ("id", "label", "kind", "mentions", *(("value",) if "value" in entity else ())), "Entity")
        symbol, label, kind, mentions = (entity[key] for key in ("id", "label", "kind", "mentions"))
        if not isinstance(symbol, str) or not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]{0,63}", symbol):
            raise DemoError("Entity IDs must be short node identifiers")
        if symbol in by_id:
            raise DemoError(f"Duplicate entity {symbol}")
        if not isinstance(label, str) or not label.strip() or len(label) > 120:
            raise DemoError(f"{symbol}: label must contain 1–120 characters")
        if kind not in KINDS:
            raise DemoError(f"{symbol}: unknown entity kind")
        if not isinstance(mentions, list) or not 1 <= len(mentions) <= 20:
            raise DemoError(f"{symbol}: supply 1–20 grounded mentions")
        row = {"id": symbol, "label": label, "kind": kind,
               "mentions": [span(item, source, f"mention of {symbol}") for item in mentions]}
        if "value" in entity:
            row["value"] = entity["value"]
        admitted.append(row)
        by_id[symbol] = row
    requirements = []
    seen = set()
    for fact in facts:
        exact_fields(fact, ("predicate", "arguments", "polarity", "mode", "evidence"), "Requirement")
        name, args = fact["predicate"], fact["arguments"]
        if not isinstance(name, str) or name not in BY_NAME:
            raise DemoError(f"Unknown Req predicate {name!r}")
        spec = BY_NAME[name]
        if (not isinstance(args, list) or len(args) != len(spec.inputs)
                or any(not isinstance(arg, str) or arg not in by_id for arg in args)):
            raise DemoError(f"{name} needs {len(spec.inputs)} declared node arguments")
        for index, (arg, kinds) in enumerate(zip(args, spec.kinds)):
            if by_id[arg]["kind"] not in kinds:
                raise DemoError(f"{name} input {spec.inputs[index]} does not permit kind {by_id[arg]['kind']}")
        if fact["polarity"] not in ("positive", "negative") or fact["mode"] not in (
            "asserted", "attributed", "uncertain", "conditional",
        ):
            raise DemoError(f"{name}: invalid polarity or attribution mode")
        evidence = span(fact["evidence"], source, f"evidence for {name}")
        key = (name, tuple(args), fact["polarity"], fact["mode"], evidence["start"], evidence["end"])
        if key in seen:
            raise DemoError(f"Repeated identical requirement {name}")
        seen.add(key)
        requirements.append({**fact, "arguments": list(args), "evidence": evidence})
    for entity in admitted:
        if "value" not in entity:
            continue
        permits = [fact["predicate"] for fact in requirements
                   if fact["predicate"] in LITERAL_REQUIREMENTS and fact["arguments"] == [entity["id"]]
                   and fact["polarity"] == "positive" and fact["mode"] == "asserted"]
        if not permits:
            raise DemoError(f"{entity['id']}: a literal value requires a positive asserted Req from the six-kind whitelist")
        for name in permits:
            check_literal(name, entity["value"], entity["id"])
    return {"entities": admitted, "requirements": requirements}


def check_literal(name, value, symbol):
    valid = False
    if name == "Req_IsNumber":
        valid = type(value) is int or type(value) is float and math.isfinite(value)
    elif name in ("Req_IsName", "Req_IsCountry", "Req_IsCity"):
        valid = isinstance(value, str) and bool(value.strip()) and len(value) <= 120
    elif name == "Req_IsDate":
        if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            try:
                date.fromisoformat(value)
            except ValueError:
                valid = False
            else:
                valid = True
    elif name == "Req_IsTime":
        valid = isinstance(value, str) and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value) is not None
    if not valid:
        raise DemoError(f"{symbol}: literal does not satisfy {name}: {LITERAL_REQUIREMENTS[name]}")


def build(source, proposal, *, origin="AI proposal"):
    accepted = validate(source, proposal)
    graph = Graph()
    entities = {}
    for entity in accepted["entities"]:
        node = graph.create_entity(value=json.dumps(entity, sort_keys=True).encode())
        graph.edit_link(node, 0, graph.root)
        entities[entity["id"]] = node
    fact_nodes = []
    for fact in accepted["requirements"]:
        targets = tuple(dict.fromkeys(entities[arg] for arg in fact["arguments"]))
        node = graph.create_node(len(targets), value=json.dumps(fact, sort_keys=True).encode())
        for slot, target in enumerate(targets):
            graph.edit_link(node, slot, target)
        fact_nodes.append(node)
    snapshot = graph.commit()
    fingerprint = hashlib.sha256(json.dumps([
        (node.number, node.kind, node.value.hex() if node.value else None,
         [snapshot.get_output(node, slot).number for slot in range(snapshot.get_output_count(node))])
        for node in snapshot.node_order
    ], separators=(",", ":")).encode()).hexdigest()
    nodes = [{"id": 0, "outputs": [], "kind": "root", "label": "Foundation root"}]
    for entity in accepted["entities"]:
        node = entities[entity["id"]]
        nodes.append({"id": node.number, "outputs": [0], "kind": "entity", "label": entity["label"],
                      "symbol": entity["id"], "role": entity["kind"], "context": None,
                      "mentions": entity["mentions"], "isContext": False,
                      **({"value": entity["value"]} if "value" in entity else {})})
    for index, (fact, node) in enumerate(zip(accepted["requirements"], fact_nodes)):
        spec = BY_NAME[fact["predicate"]]
        outputs = [snapshot.get_output(node, slot).number for slot in range(snapshot.get_output_count(node))]
        nodes.append({"id": node.number, "outputs": outputs, "kind": "requirement",
                      "label": fact["predicate"], "predicate": fact["predicate"], "subject": fact["arguments"][0],
                      "record": index, "context": None, "polarity": fact["polarity"], "mode": fact["mode"],
                      "evidence": fact["evidence"], "contract": spec.meaning,
                      "arguments": [{"node": entities[arg].number, "symbol": arg} for arg in fact["arguments"]],
                      "argumentSlots": [outputs.index(entities[arg].number) for arg in fact["arguments"]]})
    lines = ["// English graph dialect, not executable Nod/X semantic input.",
             "// Predicate names alone omit polarity, attribution and evidence; keep graph JSON authoritative."]
    lines.extend(f"node {entity['id']}"
                 + (f" = {json.dumps(entity['value'], ensure_ascii=False, allow_nan=False)}" if "value" in entity else "")
                 + f"; // {entity['label'].replace(chr(10), ' ')}"
                 for entity in accepted["entities"])
    for fact in accepted["requirements"]:
        lines.append(f"{fact['predicate']}({', '.join(fact['arguments'])});"
                     f" // {fact['polarity']}, {fact['mode']}; evidence: {json.dumps(fact['evidence']['quote'])}")
    return {"source": source, "proposal": accepted, "origin": origin, "structuralAccepted": True,
            "semanticVerified": False, "xText": "\n".join(lines) + "\n",
            "graph": {"fingerprint": fingerprint, "root": 0, "nodes": nodes,
                      "edges": sum(len(node["outputs"]) for node in nodes)},
            "boundary": "Reference/arity/kind/source-span structure and six-kind literal permission are checked. "
                        "AI classifications and interpretations are not certified facts. No RL training is performed."}


def answer(source, proposal, query):
    data = validate(source, proposal)
    exact_fields(query, ("predicate", "arguments"), "Question plan")
    name, args = query["predicate"], query["arguments"]
    if not isinstance(name, str) or name not in BY_NAME:
        raise DemoError("Question must select a documented Req predicate")
    if (not isinstance(args, list) or len(args) != len(BY_NAME[name].inputs)
            or any(not isinstance(arg, str) or arg not in {e["id"] for e in data["entities"]} for arg in args)):
        raise DemoError("Question plan must use the relation's arity and existing entity IDs")
    by_id = {entity["id"]: entity for entity in data["entities"]}
    if any(by_id[arg]["kind"] not in kinds for arg, kinds in zip(args, BY_NAME[name].kinds)):
        raise DemoError("Question arguments do not match the relation's declared entity kinds")
    matches = [{"record": index, **row} for index, row in enumerate(data["requirements"])
               if row["predicate"] == name and row["arguments"] == args]
    assertions = [row for row in matches if row["mode"] == "asserted"]
    polarities = {row["polarity"] for row in assertions}
    result = ("conflict" if len(polarities) == 2 else "yes" if polarities == {"positive"}
              else "no" if polarities == {"negative"} else "unknown")
    return {"answer": result, "query": query, "evidence": assertions, "otherMentions": [
        row for row in matches if row["mode"] != "asserted"],
        "meaning": "Exact asserted graph-fact lookup, not world truth or a logical entailment engine. "
                   "Missing facts are unknown; attribution and uncertainty do not become assertions."}
