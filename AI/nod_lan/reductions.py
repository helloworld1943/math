"""Semantic reductions and inverse emission for the actual Nod Lark grammar."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from functools import lru_cache

from lark import Transformer, UnexpectedInput
from lark.exceptions import VisitError

from nod.language import GRAMMAR, LanguageError, make_parser, parse


@dataclass(frozen=True)
class Meaning:
    kind: str
    value: str = ""
    roles: tuple[tuple[str, Meaning], ...] = ()
    members: tuple[Meaning, ...] = ()
    flags: tuple[str, ...] = ()

    def role(self, name: str) -> Meaning | None:
        return next((value for key, value in self.roles if key == name), None)

    def need(self, name: str) -> Meaning:
        result = self.role(name)
        if result is None:
            raise LanguageError("req", f"{self.kind} needs {name}")
        return result


def term(kind: str, label: str = "", *, members=(), flags=(), **roles: Meaning) -> Meaning:
    return Meaning(kind, label, tuple(roles.items()), tuple(members), tuple(flags))


WRAPPERS = {
    "item", "statement", "expression", "arrow_expr", "or_expr", "and_expr",
    "equality", "comparison", "sum", "product", "unary", "postfix", "atom", "type",
    "abstract_member", "result_atom", "result_type", "class_decl", "class_sort",
}
MODIFIERS = {
    "public_item": "public",
    "public_abstract_alias": "public", "public_required_method": "public",
    "public_named_family_case": "public", "public_family_function": "public",
    "const_field": "const", "const_parameter": "const", "const_declaration": "const",
    "static_function": "static",
}
LISTS = {
    "start": "project", "parameters": "parameters", "arguments": "arguments",
    "initializers": "initializers", "block": "block",
    "family_class_context": "metadata", "family_instance_context": "payload",
}
BINARY = {
    "+": "add", "-": "subtract", "*": "multiply", "/": "divide", "%": "remainder",
    "==": "equal", "!=": "not_equal", "<": "less", "<=": "less_equal",
    ">": "greater", ">=": "greater_equal", "&&": "and_also", "||": "or_else",
    "&": "and", "|": "or",
}
UNARY = {"!": "not", "+": "positive", "-": "negative"}


def name(value: Meaning) -> str:
    if value.kind not in {"name", "reference"}:
        raise LanguageError("reduction", "Expected a simple or qualified name")
    return value.value


def binding(kind: str, children: list[Meaning]) -> Meaning:
    annotation = children[0]
    if len(children) > 1:
        return term(kind, name(children[1]), type=annotation)
    if annotation.kind == "annotation":
        return term(kind, name(annotation.need("value")), type=annotation.need("view"))
    return term(kind, type=annotation, flags=("unnamed",))


class Reducer(Transformer):
    """Erase grammar wrappers; allocate only source-language semantic constructs."""

    def __init__(self) -> None:
        super().__init__()
        self.trace: list[dict[str, str]] = []

    def __default__(self, data, children, _meta):
        kind = str(data)
        if kind in MODIFIERS:
            result = replace(children[0], flags=tuple(sorted(set(children[0].flags) | {MODIFIERS[kind]})))
        elif kind in LISTS:
            result = term(LISTS[kind], members=children)
        elif kind == "name":
            result = term("name", str(children[0]))
        elif kind == "path":
            result = term("name", ".".join(name(child) for child in children))
        elif kind in {"variable", "named_type"}:
            result = term("reference", name(children[0]))
        elif kind == "family_reference":
            result = term("family_reference", ".".join(name(child) for child in children))
        elif kind in {"integer", "decimal", "string", "boolean", "nil_literal"}:
            value = str(children[0])
            if kind == "integer":
                value = str(int(value))
            elif kind == "string":
                value = json.loads(value)
            result = term({"integer": "integer", "decimal": "float", "string": "string",
                           "boolean": "bool", "nil_literal": "nil"}[kind], "" if kind == "nil_literal" else value)
        elif kind in {"sort", "sort_type", "class_sort_level"}:
            result = term("sort", str(int(str(children[0]))))
        elif kind == "class_sort_name":
            result = term("reference", name(children[0]))
        elif kind == "package_block":
            result = term("package", name(children[0]), members=children[1:])
        elif kind == "import_decl":
            result = term("import", name(children[0]))
        elif kind in {"field", "public_field", "parameter"}:
            result = binding("parameter" if kind == "parameter" else "field", children)
            if kind == "public_field":
                result = replace(result, flags=(*result.flags, "public"))
        elif kind == "public_const_field":
            result = replace(children[0], flags=tuple(sorted(set(children[0].flags) | {"public", "const"})))
        elif kind in {"type_alias", "public_type_alias"}:
            result = term("alias", name(children[0]), definition=children[1],
                          flags=("public",) if kind == "public_type_alias" else ())
        elif kind == "define_decl":
            result = term("define", name(children[0]), sort=children[1])
        elif kind in {"class_decl", "abstract_class", "family_class", "named_family"}:
            class_name, *contents = children
            semantic_kind = {"class_decl": "class", "abstract_class": "abstract",
                             "family_class": "owned_family", "named_family": "family"}[kind]
            roles = {}
            if kind == "named_family":
                roles["sort"] = term("reference", name(contents.pop(0)))
            elif contents and contents[0].kind in {"sort", "reference"}:
                roles["sort"] = contents.pop(0)
            result = term(semantic_kind, name(class_name), members=contents, **roles)
        elif kind == "named_family_case":
            result = term("family_case", name(children[0]), members=children[1:])
        elif kind in {"function", "procedure", "constructor", "family_formation",
                      "family_introduction", "named_family_function", "required_method", "required_procedure"}:
            method_name, parameters, *tail = children
            roles = {"parameters": parameters}
            has_body = kind not in {"required_method", "required_procedure"}
            if has_body:
                roles["body"] = tail.pop()
            if tail:
                roles["returns"] = tail.pop(0)
            semantic_kind = {"procedure": "function", "required_procedure": "required",
                             "required_method": "required", "family_formation": "formation",
                             "family_introduction": "introduction", "named_family_function": "case_function"}.get(kind, kind)
            flags = ("procedure",) if kind in {"procedure", "required_procedure"} else ()
            result = term(semantic_kind, name(method_name), flags=flags, **roles)
        elif kind == "contract_function":
            contract, method_name, body = children
            result = term("contract", name(method_name), contract=contract, body=body)
        elif kind == "declaration":
            declared_type, declared_name, *initializer = children
            roles = {"type": declared_type}
            if initializer:
                roles["initializer"] = initializer[0]
            result = term("variable", name(declared_name), **roles)
        elif kind == "assignment":
            result = term("assign", target=children[0], value=children[1])
        elif kind in {"print_stmt", "return_stmt", "require_stmt", "expression_statement", "check_command"}:
            result = term({"print_stmt": "print", "return_stmt": "return",
                           "require_stmt": "require", "expression_statement": "evaluate",
                           "check_command": "check"}[kind], value=children[0])
        elif kind == "if_stmt":
            roles = {"condition": children[0], "then": children[1]}
            if len(children) == 3:
                roles["else"] = children[2]
            result = term("if", **roles)
        elif kind == "while_stmt":
            result = term("while", condition=children[0], body=children[1])
        elif kind == "match_stmt":
            result = term("match", subject=children[0], members=children[1:])
        elif kind == "case_clause":
            result = term("match_case", name(children[1]), layout=term("reference", name(children[0])),
                          body=children[2])
        elif kind in {"annotation", "arrow_type", "binary", "layout_type"}:
            if kind == "annotation":
                result = term("annotation", value=children[0], view=children[1])
            elif kind == "layout_type":
                result = term("view", layout=children[0], semantic=children[1])
            elif kind == "arrow_type":
                domain = children[0]
                if domain.kind == "annotation" and domain.need("value").kind == "reference":
                    result = term("dependent_arrow",
                                  binder=term("parameter", domain.need("value").value, type=domain.need("view")),
                                  codomain=children[2])
                else:
                    result = term("arrow", domain=domain, codomain=children[2])
            else:
                result = term(BINARY[str(children[1])], left=children[0], right=children[2])
        elif kind == "erased_type":
            base = children[0]
            result = base if base.kind == "reference" and base.value in {"Int", "Bool", "Float", "String"} else term(
                "view", semantic=base, flags=("type_only",))
        elif kind == "unary" and len(children) == 2:
            result = term(UNARY[str(children[0])], operand=children[1])
        elif kind == "member":
            result = term("member", name(children[1]), receiver=children[0])
        elif kind in {"call", "result_application"}:
            callee = children[0] if kind == "call" else term("reference", name(children[0]))
            result = term("call", callee=callee, arguments=children[1])
        elif kind == "class_literal":
            result = term("record", type=children[0], initializers=children[1])
        elif kind == "initializer":
            result = term("initializer", name(children[0]), value=children[1])
        elif kind == "match_subject" and len(children) == 1:
            result = term("reference", name(children[0]))
        elif kind in WRAPPERS and len(children) == 1:
            result = children[0]
        else:
            raise LanguageError("reduction", f"No semantic reduction for {kind}")
        if not isinstance(result, Meaning):
            raise LanguageError("reduction", f"{kind} did not produce a semantic value")
        if kind not in {"name", "path"} and not (len(children) == 1 and result is children[0]):
            self.trace.append({"production": kind, "meaning": result.kind})
        return result


@lru_cache(maxsize=1)
def source_parser():
    return make_parser()


def normalized_input(source: str) -> str:
    """Apply the editor's explicit implicit-main fragment convention."""
    from nod.language import tokenize
    tokens = tokenize(source)
    fragment = bool(tokens.tokens) and tokens.text(tokens.tokens[0]) != "package"
    return f"package main {{\n{source}\n}}" if fragment else source


def lower(source: str, filename: str = "main.nod") -> tuple[Meaning, list[dict[str, str]]]:
    # Nod's own parser enforces source limits; fragments are not an error fallback.
    actual = normalized_input(source)
    try:
        parse(actual)
        tree = source_parser().parse(actual)
        reducer = Reducer()
        result = reducer.transform(tree)
        if not isinstance(result, Meaning):
            raise LanguageError("reduction", "Expected a semantic project")
        return result, reducer.trace
    except VisitError as error:
        if isinstance(error.orig_exc, LanguageError):
            error.orig_exc.file = filename
            raise error.orig_exc from error
        raise
    except UnexpectedInput as error:
        raise LanguageError("syntax", str(error).splitlines()[0]) from error
    except LanguageError as error:
        error.file = filename
        raise


def expression(value: Meaning) -> str:
    kind = value.kind
    e = lambda role: expression(value.need(role))
    if kind in {"reference", "name"}:
        return value.value
    if kind == "family_reference":
        return "class" + ("." + value.value if value.value else "")
    if kind in {"integer", "float", "bool"}:
        return value.value
    if kind == "string":
        return json.dumps(value.value, ensure_ascii=True)
    if kind == "nil":
        return "nil"
    if kind == "sort":
        return f"Sort({value.value})"
    if kind == "view":
        return f"@@{e('semantic')}" if "type_only" in value.flags else f"{e('layout')}@{e('semantic')}"
    if kind == "annotation":
        return f"({e('value')}:{e('view')})"
    if kind == "arrow":
        return f"({e('domain')}->{e('codomain')})"
    if kind == "dependent_arrow":
        binder = value.need("binder")
        return f"(({binder.value}:{expression(binder.need('type'))})->{e('codomain')})"
    if kind in BINARY.values():
        operator = next(symbol for symbol, meaning in BINARY.items() if meaning == kind)
        return f"({e('left')} {operator} {e('right')})"
    if kind in UNARY.values():
        operator = next(symbol for symbol, meaning in UNARY.items() if meaning == kind)
        return f"({operator}{e('operand')})"
    if kind == "member":
        return f"{e('receiver')}.{value.value}"
    if kind == "call":
        return f"{e('callee')}({','.join(map(expression, value.need('arguments').members))})"
    if kind == "record":
        items = [f"{item.value}:{expression(item.need('value'))}" for item in value.need("initializers").members]
        return f"{e('type')}{{{','.join(items)}}}"
    raise LanguageError("req", f"{kind} is not an expression/type")


def emit(value: Meaning, depth: int = 0) -> str:
    kind = value.kind
    prefix = ("public " if "public" in value.flags else "") + ("const " if "const" in value.flags else "")
    e = lambda role: expression(value.need(role))
    body = lambda role="body": emit(value.need(role), depth)
    if kind in {"project", "unit"}:
        return "\n".join(emit(member, depth) for member in value.members)
    if kind == "package":
        return f"package {value.value} {{\n" + "\n".join(emit(member, depth + 1) for member in value.members) + "\n}"
    if kind == "import":
        return f"import {value.value};"
    if kind in {"field", "parameter", "variable"}:
        declared_type = e("type")
        # Formal signatures accept explicit view/type atoms, not arbitrary
        # parenthesized wrapper expressions around those atoms.
        binding_text = declared_type + (f" {value.value}" if value.value else "")
        if value.role("initializer"):
            binding_text += "=" + e("initializer")
        return prefix + binding_text + ("" if kind == "parameter" else ";")
    if kind == "alias":
        return prefix + f"TypeAlias {value.value}={e('definition')};"
    if kind == "define":
        return prefix + f"Define {value.value}:{e('sort')};"
    if kind in {"class", "abstract", "family", "owned_family", "family_case"}:
        members = [emit(member, depth + 1) for member in value.members]
        if kind == "family_case":
            return prefix + value.value + ":{\n" + "\n".join(members) + "\n}"
        header = "class " + ("abstract " if kind == "abstract" else "") + value.value
        if value.role("sort"):
            header += ("@" if kind == "family" else ":") + e("sort")
        separator = ",\n" if kind == "family" else "\n"
        return prefix + header + "{\n" + separator.join(members) + "\n}"
    if kind in {"metadata", "payload"}:
        return "[\n" + "\n".join(emit(member, depth + 1) for member in value.members) + "\n]"
    if kind in {"function", "constructor", "contract", "required", "formation", "introduction", "case_function"}:
        static = "static " if "static" in value.flags else ""
        if kind == "contract":
            return prefix + static + f"func {e('contract')} {value.value} " + body()
        constructor = "constructor " if kind == "constructor" else ""
        parameters = ",".join(emit(member) for member in value.need("parameters").members)
        function_name = ("constructor " if kind == "introduction" else "") + value.value
        result = " " + e("returns") if value.role("returns") else ""
        ending = ";" if kind == "required" else " " + body()
        return prefix + static + constructor + f"func {function_name}({parameters}){result}{ending}"
    if kind == "block":
        return "{\n" + "\n".join(emit(member, depth + 1) for member in value.members) + "\n}"
    if kind == "assign":
        return e("target") + "=" + e("value") + ";"
    if kind in {"print", "require"}:
        return kind + "(" + e("value") + ");"
    if kind in {"return", "check"}:
        return kind + " " + e("value") + ";"
    if kind == "evaluate":
        return e("value") + ";"
    if kind == "if":
        return f"if({e('condition')})" + body("then") + ("else" + body("else") if value.role("else") else "")
    if kind == "while":
        return f"while({e('condition')})" + body()
    if kind == "match":
        return f"match ({e('subject')}) {{\n" + "\n".join(emit(member, depth + 1) for member in value.members) + "\n}"
    if kind == "match_case":
        return f"case {e('layout')} {value.value} " + body()
    raise LanguageError("req", f"Cannot emit {kind} as a declaration/statement")


def grammar_coverage() -> dict[str, object]:
    origins = {str(rule.origin.name) for rule in source_parser().rules
               if not str(rule.origin.name).startswith("__")}
    aliases = {str(rule.alias) for rule in source_parser().rules if rule.alias is not None}
    handled = set(WRAPPERS) | set(MODIFIERS) | set(LISTS) | {
        "name", "path", "variable", "named_type", "family_reference", "integer", "decimal",
        "string", "boolean", "nil_literal", "sort", "sort_type", "class_sort_level",
        "class_sort_name", "package_block", "import_decl", "field", "public_field", "public_type_alias",
        "parameter", "public_const_field", "type_alias", "define_decl", "class_decl",
        "abstract_class", "family_class", "named_family", "named_family_case", "function",
        "procedure", "constructor", "family_formation", "family_introduction",
        "named_family_function", "required_method", "required_procedure", "contract_function",
        "declaration", "assignment", "print_stmt", "return_stmt", "require_stmt",
        "expression_statement", "check_command", "if_stmt", "while_stmt", "match_stmt",
        "case_clause", "annotation", "arrow_type", "binary", "layout_type", "erased_type",
        "unary", "member", "call", "result_application", "class_literal", "initializer",
        "match_subject",
    }
    return {"productions": len(origins), "aliases": len(aliases),
            "missing": sorted((origins | aliases) - handled), "grammar": GRAMMAR}
