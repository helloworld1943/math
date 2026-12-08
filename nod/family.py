"""Lower owned family sections to checked schema and instance layouts."""

from dataclasses import replace

from .language import Description, LanguageError


class FamilyLowerer:
    def __init__(self, composer, source):
        self.c, self.source = composer, source

    def info(self, node):
        return self.c.descriptions[node]

    def text(self, node):
        return node.value.decode("utf-8")

    def spelling(self, name):
        return self.text(self.info(name).children[0])

    def error(self, node, message):
        info = self.info(node)
        raise LanguageError("type", message, info.line, info.column)

    def make(self, kind, *children):
        node = self.c.compose(kind, tuple(children))
        origin = self.info(self.source)
        self.c.descriptions[node] = replace(self.info(node), line=origin.line, column=origin.column)
        return node

    def name(self, text):
        node = self.c.graph.create_node(value=text.encode())
        self.c.graph.edit_link(node, 0, self.c.graph.root)
        origin = self.info(self.source)
        self.c.descriptions[node] = Description("NAME", (), (), origin.line, origin.column, token=True)
        return self.make("name", node)

    def variable(self, *parts):
        return self.make("variable", self.make("path", *(self.name(part) for part in parts)))

    def transform(self, node, receiver, schema, evidence, *, formation=False):
        info = self.info(node)
        if info.token:
            return node
        if info.kind == "family_reference":
            parts = [self.spelling(child) for child in info.children]
            return self.variable("this" if formation else receiver, *parts)
        children = tuple(self.transform(child, receiver, schema, evidence, formation=formation)
                         for child in info.children)
        if children == info.children:
            return node
        result = self.c.compose(info.kind, children)
        self.c.descriptions[result] = replace(self.info(result), line=info.line, column=info.column)
        return result

    def result(self, node, schema, target):
        info = self.info(node)
        if info.kind != "layout_type":
            self.error(node, f"A family constructor must explicitly return {schema}@{target}")
        left, right = info.children
        left_info = self.info(left)
        left_parts = self.info(left_info.children[0]).children if left_info.kind == "named_type" else ()
        if len(left_parts) != 1 or self.spelling(left_parts[0]) != schema:
            self.error(node, "A family constructor must preserve its declaring class layout")
        if target == "class":
            if self.info(right).kind != "family_reference" or self.info(right).children:
                self.error(node, "An instance constructor must return its selected family as ClassName@class")
        else:
            right_info = self.info(right)
            parts = self.info(right_info.children[0]).children if right_info.kind == "named_type" else ()
            if len(parts) != 1 or self.spelling(parts[0]) not in ("Prop", "Type"):
                self.error(node, "A family formation function must return ClassName@Prop or ClassName@Type")
            return self.spelling(parts[0])

    def expand(self):
        name, *rest = self.info(self.source).children
        schema = self.spelling(name)
        evidence = "__family_" + schema
        receiver = "__family"
        class_section, instance_section = rest[-2:]
        sort = rest[:-2]
        fields, formations, payload, introductions = [], [], [], []
        for section, members, functions, function_kind in (
            (class_section, fields, formations, "family_formation"),
            (instance_section, payload, introductions, "family_introduction"),
        ):
            for member in self.info(section).children:
                public = self.info(member).kind == "public_family_function"
                function = self.info(member).children[0] if public else member
                if self.info(function).kind == function_kind:
                    functions.append((function, public))
                else:
                    members.append(member)
        if len(formations) != 1 or not introductions:
            self.error(self.source, "A family requires exactly one formation function and at least one instance constructor")
        formation, formation_public = formations[0]
        formation_name, parameters, result, body = self.info(formation).children
        if self.spelling(formation_name) != schema:
            self.error(formation, "The formation function must have the declaring class's name")
        universe = self.result(result, schema, "Prop/Type")
        for member in fields:
            if self.contains_family_reference(member):
                self.error(member, "Use preceding field names in the class context; class refers to a selected family only in the instance context")
        schema_sort = sort or [self.make("class_sort_level", self.integer("2"))]
        metadata = self.make("family_schema_marker", self.name(evidence), class_section)
        schema_node = self.make("class_decl", name, *schema_sort, *fields, metadata)
        payload = [self.transform(member, receiver, schema, evidence) for member in payload]
        receiver_field = self.make("const_field", self.make("field",
            self.make("layout_type", self.make("named_type", self.make("path", self.name(schema))),
                      self.make("named_type", self.make("path", self.name(universe)))),
            self.name(receiver)))
        instance_marker = self.make("family_instance_marker", self.name(schema), self.name(receiver), instance_section)
        evidence_node = self.make("class_decl", self.name(evidence), receiver_field, *payload, instance_marker)
        formation_body = self.transform(body, receiver, schema, evidence, formation=True)
        generated = [schema_node, evidence_node,
                     self.make("constructor", self.make("path", formation_name), parameters, result, formation_body)]
        visibility = [False, False, formation_public]
        seen = set()
        for function, public in introductions:
            function_name, parameters, result, body = self.info(function).children
            spelling = self.spelling(function_name)
            if spelling in seen or spelling == schema:
                self.error(function, f"Duplicate or reserved family constructor '{spelling}'")
            seen.add(spelling)
            self.result(result, schema, "class")
            receiver_type = self.info(self.info(receiver_field).children[0]).children[0]
            receiver_parameter = self.make("const_parameter",
                self.make("parameter", receiver_type, self.name(receiver)))
            parameters = self.make("parameters", receiver_parameter,
                *(self.transform(child, receiver, schema, evidence)
                  for child in self.info(parameters).children))
            initialization = self.make("statement", self.make("assignment",
                self.variable("this", receiver), self.variable(receiver)))
            body = self.transform(body, receiver, schema, evidence)
            body = self.make("block", initialization, *self.info(body).children)
            result = self.make("layout_type", self.make("named_type", self.make("path", self.name(evidence))),
                               self.make("named_type", self.make("path", self.name(receiver))))
            generated.append(self.make("constructor", self.make("path", self.name(evidence), function_name),
                                       parameters, result, body))
            visibility.append(public)
        return list(zip(generated, visibility))

    def contains_family_reference(self, node):
        info = self.info(node)
        return info.kind == "family_reference" or any(self.contains_family_reference(child) for child in info.children)

    def integer(self, text):
        node = self.name(text)
        return self.info(node).children[0]


def expand_package(composer, children):
    expanded = [children[0]]
    for item in children[1:]:
        info = composer.descriptions[item]
        node = info.children[0] if info.kind == "item" else item
        public = composer.descriptions[node].kind == "public_item"
        if public:
            node = composer.descriptions[node].children[0]
        kind = composer.descriptions[node].kind
        if kind not in ("family_class", "named_family"):
            expanded.append(item)
            continue
        lowerer = NamedFamilyLowerer if kind == "named_family" else FamilyLowerer
        for declaration, function_public in lowerer(composer, node).expand():
            if composer.descriptions[declaration].kind in ("class_decl", "define_decl"):
                expose = public
                if kind == "named_family" and any(
                    composer.descriptions[child].kind == "family_case_marker"
                    for child in composer.descriptions[declaration].children
                ):
                    expose = public and function_public
            else:
                expose = function_public
            if expose:
                declaration = composer.compose("public_item", (declaration,))
            expanded.append(composer.compose("item", (declaration,)))
    return tuple(expanded)


class NamedFamilyLowerer(FamilyLowerer):
    def type_name(self, spelling):
        return self.make("named_type", self.make("path", self.name(spelling)))

    def members(self, block, expected):
        fields, functions = [], []
        for member in self.info(block).children[1:]:
            public = self.info(member).kind == "public_family_function"
            function = self.info(member).children[0] if public else member
            if self.info(function).kind == "named_family_function":
                name, *rest = self.info(function).children
                if self.spelling(name) != expected:
                    self.error(function, f"The constructor in case '{expected}' must be named '{expected}'")
                functions.append((function, public))
            else:
                fields.append(member)
        if len(functions) > 1:
            self.error(block, f"Case '{expected}' has more than one constructor")
        return fields, functions

    def expand(self):
        name, universe_node, *blocks = self.info(self.source).children
        schema, universe = self.spelling(name), self.spelling(universe_node)
        if universe not in ("Type", "Prop"):
            self.error(universe_node, "A named family must live in Prop or Type")
        cases, formation, seen = [], None, set()
        for block in blocks:
            public = self.info(block).kind == "public_named_family_case"
            block = self.info(block).children[0] if public else block
            case = self.spelling(self.info(block).children[0])
            if case in seen:
                self.error(block, f"Duplicate family case '{case}'")
            seen.add(case)
            if case == "cls":
                formation = block, public
            else:
                cases.append((case, block, public))
        if not cases:
            self.error(self.source, "A named family needs at least one construction case")
        layouts = {case: f"__family_{schema}_{case}" for case, _, _ in cases}
        entries = [self.make("family_case_entry", self.name(case), self.name(layout))
                   for case, layout in layouts.items()]
        marker = self.make("family_cases_marker", *entries, *blocks)
        generated = []
        receiver = "__family"
        if formation is None:
            generated.append((self.make("define_decl", name, self.type_name(universe), marker), False))
        else:
            block, case_public = formation
            fields, functions = self.members(block, "cls")
            if len(functions) != 1:
                self.error(block, "The cls context needs exactly one func cls formation function")
            for member in fields:
                if self.contains_family_reference(member):
                    self.error(member, "Use preceding field names in the cls context")
            function, public = functions[0]
            _, params, *tail = self.info(function).children
            body = tail[-1]
            result = self.make("layout_type", self.type_name(schema), self.type_name(universe))
            if len(tail) == 2:
                declared_universe = self.result(tail[0], schema, "Prop/Type")
                if declared_universe != universe:
                    self.error(tail[0], "Formation result must preserve the family's declared universe")
            schema_node = self.make("class_decl", name,
                self.make("class_sort_level", self.integer("2")), *fields, marker)
            generated.append((schema_node, False))
            body = self.transform(body, receiver, schema, "", formation=True)
            generated.append((self.make("constructor",
                self.make("path", self.name(schema), self.name("cls")), params, result, body),
                public or case_public))
        for case, block, case_public in cases:
            fields, functions = self.members(block, case)
            if not functions and fields:
                self.error(block, f"Nonempty case '{case}' needs an explicit constructor")
            if functions:
                function, public = functions[0]
                _, params, *tail = self.info(function).children
                body = tail[-1]
                if len(tail) == 2:
                    result = tail[0]
                    if formation is not None:
                        self.result(result, schema, "class")
                    else:
                        parts = (self.info(self.info(result).children[0]).children
                                 if self.info(result).kind == "named_type" else ())
                        if len(parts) != 1 or self.spelling(parts[0]) != schema:
                            self.error(result, "A case constructor must return its declaring family")
            else:
                params, body, public = self.make("parameters"), self.make("block"), False
            layout = layouts[case]
            context = receiver if formation is not None else schema
            fields = [self.transform(member, context, schema, layout) for member in fields]
            body = self.transform(body, context, schema, layout)
            params = self.transform(params, context, schema, layout)
            metadata = []
            if formation is not None:
                receiver_type = self.make("layout_type", self.type_name(schema), self.type_name(universe))
                receiver_field = self.make("const_field",
                    self.make("field", receiver_type, self.name(receiver)))
                metadata = [receiver_field,
                    self.make("family_instance_marker", self.name(schema), self.name(receiver), block)]
                params = self.make("parameters",
                    self.make("const_parameter", self.make("parameter", receiver_type, self.name(receiver))),
                    *self.info(params).children)
                body = self.make("block", self.make("statement", self.make("assignment",
                    self.variable("this", receiver), self.variable(receiver))), *self.info(body).children)
                semantic = self.type_name(receiver)
            else:
                semantic = self.type_name(schema)
            case_marker = self.make("family_case_marker", self.name(schema), self.name(case), block)
            generated.append((self.make("class_decl", self.name(layout), *metadata, *fields, case_marker),
                              public or case_public))
            result = self.make("layout_type", self.type_name(layout), semantic)
            generated.append((self.make("constructor", self.make("path", self.name(layout)),
                params, result, body), public or case_public))
        return generated
