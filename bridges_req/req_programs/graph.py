"""Canonical fact consistency, lexical graph, package closure and order obligations."""

from . import register, REGISTRY


DEFINING = frozenset("""
Req_Builtin Req_IsClass Req_TypeAlias Req_Define Req_FunctionType Req_DependentFunctionType
Req_LayoutType Req_TypeOnly Req_Constructor Req_Method Req_StaticFunction Req_RequiredMethod
Req_Literal Req_Operation Req_Apply Req_Member Req_Assign Req_Return Req_Print Req_Require Req_Check
Req_Evaluate Req_Annotation Req_If Req_While Req_ClassValue Req_Match Req_Case
Req_ExternalReference Req_Block Req_Package
""".split())


def index(e):
    """Build indexes only; no source-language interpretation in this service."""
    for fact in e.db.facts:
        if fact.predicate not in REGISTRY:
            e.fail(fact, f"No registered program for {fact.predicate}", "unsupported")
        e.stats.setdefault(fact.predicate, {"facts": 0, "validate": 0, "infer": 0,
                                          "evaluate": 0, "type_value": 0, "execute": 0})["facts"] += 1
        if fact.predicate == "Req_InContext":
            parent, child = fact.args
            if child in e.contexts and e.contexts[child] != parent:
                e.fail(fact, f"Multiple lexical owners of {child}", "validation")
            e.contexts[child] = parent
        if fact.predicate == "Req_Name":
            node, name = fact.args
            if node in e.names and e.names[node] != name:
                e.fail(fact, f"Conflicting declaration names for {node}", "validation")
            e.names[node] = name
        if fact.predicate in DEFINING or fact.predicate == "Req_HasType":
            node = fact.args[0]
            if node in e.definitions:
                e.fail(fact, f"Incompatible or repeated semantic definitions for {node}", "validation")
            e.definitions[node] = fact
        if fact.predicate in ("Req_Parameter", "Req_SchemaParameter", "Req_ContractParameter", "Req_Receiver"):
            node = fact.args[1]
            if node in e.definitions:
                e.fail(fact, f"Conflicting input definitions for {node}", "validation")
            e.definitions[node] = fact
    for node in e.db.symbols:
        seen, current = set(), node
        while current in e.contexts:
            if current in seen:
                e.fail(None, f"Cyclic lexical context at {current}", "validation")
            if len(seen) > 128:
                e.fail(None, "Lexical context depth exceeds 128", "limit")
            seen.add(current)
            current = e.contexts[current]
    declaration_names = {}
    for node, name in e.names.items():
        key = (e.contexts.get(node), name)
        if key in declaration_names and declaration_names[key] != node:
            e.fail(None, f"Duplicate lexical binding {name}", "validation")
        declaration_names[key] = node
    entries = e.db.all("Req_Entry")
    if len(entries) != 1 or not e.db.has("Req_Package", entries[0].args[0]):
        e.fail(None, "Exactly one explicit entry package is required", "validation")
    packages = {fact.args[0] for fact in e.db.all("Req_Package")}
    if e.db.one("Req_Package", entries[0].args[0]).args[1] != "main":
        e.fail(None, "The entry package must be main")
    edges = {package: set() for package in packages}
    for fact in e.db.all("Req_Import"):
        owner, target = fact.args
        if owner not in packages or target not in packages:
            e.fail(fact, "Imports require explicit package definitions; external libraries are not implicit")
        edges[owner].add(target)
    for package in packages:
        edges[package].update(parent for parent in packages if descendant(e, package, parent))
    visiting, visited = set(), set()
    def visit(package):
        if package in visiting:
            e.fail(None, f"Cyclic package dependencies at {package}")
        if package in visited:
            return
        visiting.add(package)
        for dependency in sorted(edges[package], key=e.package_name):
            visit(dependency)
        visiting.remove(package)
        visited.add(package)
        e.package_order.append(package)
    for package in sorted(packages, key=e.package_name):
        visit(package)
    def reach(package):
        if package not in e.reachable:
            e.reachable.add(package)
            for dependency in edges[package]:
                reach(dependency)
    reach(entries[0].args[0])


@register(
    "Req_Package Req_Import Req_Entry Req_Name Req_InContext Req_Public Req_DeclarationFile "
    "Req_TopLevel Req_Block Req_Statement Req_MemberOrder Req_FunctionName Req_PackageFragment",
    concepts=("canonical fact uniqueness", "lexical ownership", "ordered blocks", "package DAG", "provenance separation"),
    services=("Database", "Engine.package"),
)
class GraphRules:
    @staticmethod
    def validate(e, f):
        p, a = f.predicate, f.args
        if p == "Req_Package":
            e.db.one(p, a[0], True)
            if any(other.args[1] == a[1] and other.args[0] != a[0] for other in e.db.all(p)):
                e.fail(f, "Duplicate package names", "validation")
            e.db.ordered("Req_TopLevel", a[0])
            fragments = e.db.ordered("Req_PackageFragment", a[0])
            if not fragments:
                e.fail(f, "A package requires explicit compilation fragments", "validation")
            if a[1] == "main" and (len(fragments) != 1 or fragments[0].args[2] != "entry"):
                e.fail(f, "Execution requires exactly one main block in the entry compilation unit")
        elif p in ("Req_TopLevel", "Req_Statement"):
            container = "Req_Package" if p == "Req_TopLevel" else "Req_Block"
            if not e.db.has(container, a[0]):
                e.fail(f, f"{p} requires a {container} owner", "validation")
            e.definition(a[2])
            e.db.ordered(p, a[0])
            if e.contexts.get(a[2]) != a[0]:
                e.fail(f, "Ordered item must belong to its explicit lexical container", "validation")
            allowed = {
                "Req_Assign", "Req_Return", "Req_Print", "Req_Require", "Req_Evaluate", "Req_Annotation",
                "Req_If", "Req_While", "Req_HasType", "Req_TypeAlias",
            }
            if p == "Req_TopLevel":
                allowed |= {"Req_IsClass", "Req_Method", "Req_StaticFunction", "Req_Constructor"}
            if e.definition(a[2]).predicate not in allowed:
                e.fail(f, "Ordered item has an invalid statement/declaration kind", "validation")
        elif p == "Req_Block":
            e.db.ordered("Req_Statement", a[0])
        elif p == "Req_InContext":
            if a[0] not in e.definitions:
                e.fail(f, f"Undefined lexical owner {a[0]}", "validation")
        elif p in ("Req_Name", "Req_FunctionName"):
            e.db.one(p, a[0], True)
            if p == "Req_FunctionName" and a[0] not in e.functions:
                e.fail(f, "FunctionName must describe a function", "validation")
            if p == "Req_Name" and a[1] in ("Int", "Bool", "Float", "String", "Type", "Prop", "SortU", "this"):
                e.fail(f, "Reserved lexical declaration name")
            if p == "Req_Name" and e.definition(a[0]).predicate not in (
                "Req_HasType", "Req_Parameter", "Req_IsClass", "Req_TypeAlias", "Req_Method",
                "Req_StaticFunction", "Req_Constructor",
            ):
                e.fail(f, "Binding names require a declaration/input node", "validation")
        elif p == "Req_Public":
            if not (a[0] in e.names or a[0] in e.functions):
                e.fail(f, "Only declarations may be exported", "validation")
            check_public_signature(e, a[0], f)
        elif p == "Req_MemberOrder":
            if not e.db.has("Req_IsClass", a[0]):
                e.fail(f, "MemberOrder owner must be a class", "validation")
            e.db.ordered(p, a[0])
        elif p == "Req_PackageFragment":
            if not e.db.has("Req_Package", a[0]) or a[2] not in ("entry", "additional", "standard"):
                e.fail(f, "Invalid compilation fragment", "validation")


def check_access(e, target, site):
    target = e.resolve(target)
    site_definition = e.definitions.get(site)
    selector = site_definition is not None and site_definition.predicate == "Req_Member"
    if any(field.args[1] == target for field in e.db.all("Req_ClassField")):
        literal = site_definition is not None and site_definition.predicate == "Req_ClassValue"
        if not selector and not literal:
            e.fail(None, "Stored fields require an explicit instance receiver")
    if target in e.functions and e.functions[target].predicate == "Req_Method":
        if e.db.has("Req_Receiver", target) and not selector:
            e.fail(None, "Instance methods require an explicit instance receiver")
    lexical_owner = e.contexts.get(target)
    if lexical_owner is not None and (
        e.db.has("Req_Block", lexical_owner)
        or e.definitions.get(target) is not None
        and e.definitions[target].predicate in ("Req_Parameter", "Req_Receiver")
    ):
        ancestors, current = {site}, site
        while current in e.contexts:
            current = e.contexts[current]
            ancestors.add(current)
        if lexical_owner not in ancestors:
            e.fail(None, f"Binding {target} is outside its lexical scope")
    owner, caller = e.package(target), e.package(site)
    if owner is None or owner == caller:
        return
    if caller and descendant(e, caller, owner):
        return
    if not any(fact.args[1] == owner for fact in e.db.all("Req_Import", caller)):
        e.fail(None, f"Package {caller} does not import exact package {owner}")
    if not e.db.has("Req_Public", target):
        e.fail(None, f"Private declaration {target} is not accessible from {caller}")
    if target in e.functions:
        class_owner = e.functions[target].args[1]
        if not e.db.has("Req_Public", class_owner):
            e.fail(None, f"Private class {class_owner} is not accessible from {caller}")


@register("Req_ExternalReference", concepts=("exact imports", "ancestor visibility", "binding resolution"),
          depends_on=("Req_Import", "Req_Public", "Req_Name"), services=("Database", "Engine.package"))
class ExternalReference:
    @staticmethod
    def resolve(e, f):
        node, package, spelling = f.args
        packages = {fact.args[0]: fact.args[1] for fact in e.db.all("Req_Package")}
        imports = {fact.args[1] for fact in e.db.all("Req_Import", package)}
        available = {package, *imports, *(p for p in packages if descendant(e, package, p))}
        candidates = set()
        for candidate, name in e.names.items():
            owner = e.contexts.get(candidate)
            if owner not in available:
                continue
            qualified = packages[owner] + "." + name
            if spelling not in (name, qualified):
                continue
            if owner != package and not descendant(e, package, owner) and not e.db.has("Req_Public", candidate):
                continue
            candidates.add(candidate)
        if len(candidates) != 1:
            e.fail(f, f"{'Ambiguous' if candidates else 'Unresolved'} imported binding {spelling}")
        e.resolved[node] = candidates.pop()

    @staticmethod
    def validate(e, f):
        ExternalReference.resolve(e, f)


def descendant(e, child, parent):
    child_name, parent_name = e.package_name(child), e.package_name(parent)
    return bool(child_name and parent_name and child_name.startswith(parent_name + "."))


def check_public_signature(e, declaration, fact):
    """Validate visible dependencies before transparent alias conversion erases them."""
    roots = []
    definition = e.definition(declaration)
    if definition.predicate in ("Req_HasType", "Req_TypeAlias"):
        roots.append(definition.args[1])
    if declaration in e.functions:
        roots.extend(row.args[3] for row in e.db.all("Req_Parameter", declaration))
        result = e.db.one("Req_Result", declaration)
        if result:
            roots.append(result.args[1])
    seen = set()
    def visit(node):
        node = e.resolve(node)
        if node in seen:
            return
        seen.add(node)
        definition = e.definition(node)
        if definition.predicate in ("Req_TypeAlias", "Req_IsClass") and not e.db.has("Req_Public", node):
            e.fail(fact, f"Public signature exposes private declaration {node}")
        if definition.predicate in ("Req_TypeAlias", "Req_FunctionType", "Req_LayoutType", "Req_TypeOnly"):
            for value in definition.args[1:]:
                visit(value)
        elif definition.predicate == "Req_Member":
            from .records import member
            kind, target, _ = member(e, definition)
            if kind == "alias":
                visit(target)
    for root in roots:
        visit(root)
