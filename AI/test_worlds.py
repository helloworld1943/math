import tempfile
import unittest
from pathlib import Path

from nod.language import LanguageError

from .worlds import DEFAULT_REGISTRY, Signature, WorldRegistry, split_name
from .nod_lan.semantic_graph import parse_rel


class WorldTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="rel-worlds-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.registry = WorldRegistry(self.root)

    def write(self, world, filename, content):
        path = self.root / world / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def parse(self, text):
        return parse_rel(text, registry=self.registry)

    def test_recursive_files_are_one_world_with_declaration_order_independent_rules(self):
        self.write("Math", "a_rules.rel", "<! Is_Number(x)<=Natural(x) !>")
        self.write("Math", "nested/z_types.rel", "Relation Natural(value);\nRelation Is_Number(value);")
        graph = self.parse("import Math;global{node n <description @Math_Natural>;}")
        graph.decorate()
        self.assertIn("Math_Is_Number", {rel.name for rel in graph.relations})
        self.assertEqual(split_name("Math_Is_Number"), ("Math", "Is_Number"))
        self.assertEqual(len(self.registry.world("Math").files), 2)

    def test_duplicate_declarations_fail_even_when_signatures_match(self):
        self.write("Core", "a.rel", "Relation Same(entity);")
        self.write("Core", "nested/b.rel", "Relation Same(entity);")
        with self.assertRaisesRegex(LanguageError, "Duplicate"):
            self.registry.bundle(("Core",))

    def test_world_names_and_case_collisions_are_not_ambiguous(self):
        for world in ("A_B", "_A", "A-B", "1A", "global"):
            self.write(world, "a.rel", "Relation A(entity);")
            with self.subTest(world=world), self.assertRaises(LanguageError):
                self.registry.worlds()
            (self.root / world / "a.rel").unlink()
            (self.root / world).rmdir()
        self.write("Core", "a.rel", "Relation A(entity);")
        self.write("core", "b.rel", "Relation B(entity);")
        # A case-insensitive filesystem cannot create distinct directories.
        if len(list(self.root.iterdir())) == 2:
            with self.assertRaisesRegex(LanguageError, "distinct"):
                self.registry.worlds()

    def test_only_exact_import_syntax_and_exact_world_exposes_source_names(self):
        self.write("Core", "a.rel", "Relation Name(val|entity);")
        for source in (
            "global{node n @Core_Name(\"x\");}",
            "import @Rel\\Core;global{}",
            "import Core/types;global{}",
            "import Core as C;global{}",
            "import Core_Types;global{}",
            "import Missing;global{}",
            "import core;global{}",
            "import Core;global{import Core;}",
            "import Core;global{node n @Name(\"x\");}",
        ):
            with self.subTest(source=source), self.assertRaises(LanguageError):
                self.parse(source)
        self.assertEqual(len(self.parse('import Core;import Core;global{node n <description @Core_Name("x")>;}').relations), 1)

    def test_dependency_rules_do_not_reexport_source_visibility(self):
        self.write("Base", "base.rel", "Relation A(entity);Relation B(entity);\n<! B(x)<=A(x) !>")
        self.write("Top", "top.rel", "import Base;\nRelation Seed(entity);\n<! Base_A(x)<=Seed(x) !>")
        graph = self.parse("import Top;global{node n <description @Top_Seed>;}")
        graph.decorate()
        self.assertTrue({"Base_A", "Base_B"} <= {rel.name for rel in graph.relations})
        with self.assertRaisesRegex(LanguageError, "unimported"):
            self.parse("import Top;global{node n <description @Base_A>;}")
        with self.assertRaisesRegex(LanguageError, "import"):
            self.parse("import Top;global{node n;<description @Base_A>{global.n @Base_A.entity;}}")
        self.parse("import Top;import Base;global{node n <description @Base_A>;}")

    def test_transitive_rule_dependencies_need_explicit_world_imports(self):
        self.write("Base", "a.rel", "Relation A(entity);")
        self.write("Middle", "a.rel", "import Base;Relation M(entity);")
        self.write("Top", "a.rel", "import Middle;Relation T(entity);<! Base_A(x)<=T(x) !>")
        with self.assertRaisesRegex(LanguageError, "without import"):
            self.registry.bundle(("Top",))

    def test_import_cycles_and_unknown_dependencies_fail(self):
        self.write("A", "a.rel", "import B;Relation T(entity);")
        self.write("B", "b.rel", "import A;Relation T(entity);")
        with self.assertRaisesRegex(LanguageError, "cycle"):
            self.registry.bundle(("A",))
        (self.root / "B/b.rel").write_text("import Missing;Relation T(entity);")
        with self.assertRaisesRegex(LanguageError, "Unknown"):
            self.registry.bundle(("A",))

    def test_definitions_and_rule_strings_preserve_comments_and_literal_payloads(self):
        self.write("Core", "a.rel", r'''
// ignored Relation Ghost(entity);
Relation Name(val|entity); /* Relation Ghost(entity); */
Relation Output(val|entity);
<! Output("Name(fake) !>"|x)<=Name(v|x) !>
''')
        graph = self.parse('import Core;global{node n <description @Core_Name("hello")>; }')
        graph.decorate()
        self.assertTrue(any(rel.name == "Core_Output" and rel.payload == "Name(fake) !>" for rel in graph.relations))

    def test_invalid_definitions_cannot_execute_code_or_use_zero_roles(self):
        for source in ("print('not declarative')", "Relation Zero();", "Relation Twice(x,x);",
                       "Relation Wrong(x|y);", "import @Core;Relation Good(x);"):
            path = self.write("Core", "a.rel", source)
            self.registry._cache.clear()
            with self.subTest(source=source), self.assertRaises(LanguageError):
                self.registry.bundle(("Core",))
            path.unlink()

    def test_symlinks_are_not_world_import_escape_hatches(self):
        self.write("Outside", "a.rel", "Relation X(entity);")
        (self.root / "Linked").symlink_to(self.root / "Outside", target_is_directory=True)
        with self.assertRaisesRegex(LanguageError, "symlink"):
            self.registry.worlds()
        (self.root / "Linked").unlink()
        (self.root / "Outside/b.rel").symlink_to(self.root / "Outside/a.rel")
        with self.assertRaisesRegex(LanguageError, "symlink"):
            self.registry.world("Outside")

    def test_registered_worlds_are_real_loadable_unique_definition_units(self):
        for name in ("Core", "Human", "JavaScript", "Cpp", "Example", "merge"):
            bundle = DEFAULT_REGISTRY.bundle((name,))
            self.assertTrue(bundle.public)
            self.assertTrue(all(split_name(key)[0] == name for key in bundle.public))
            self.assertEqual(len(bundle.public), len(DEFAULT_REGISTRY.world(name).signatures))


class AnnotationTests(unittest.TestCase):
    def test_at_payload_and_explicit_prefix_are_exactly_equivalent(self):
        for text in (
            'import Core;global{node n <description @Core_Integer("7") @Core_Print>;}',
            'import Core;global{node n;<description @Core_Integer("7") @Core_Print>{global.n @Core_Integer.expression @Core_Print.expression;}}',
        ):
            graph = parse_rel(text)
            self.assertEqual({(rel.name, rel.payload) for rel in graph.relations},
                             {("Core_Integer", "7"), ("Core_Print", None)})

    def test_context_payload_duplicate_headers_and_role_annotations(self):
        text = """import Example;
global{f <description @Example_Family3("source") @Example_Family3("source")>{
node dad @Example_Family3.father <person @Example_IsHuman>;
node mum @Example_Family3.mother;
node child @Example_Family3.child;
}}"""
        graph = parse_rel(text)
        family = next(rel for rel in graph.relations if rel.name == "Example_Family3")
        self.assertEqual(family.payload, "source")
        self.assertEqual(set(parse_rel(graph.render()).relations), set(graph.relations))
        self.assertEqual(set(parse_rel(graph.render(annotated=False)).relations), set(graph.relations))
        with self.assertRaisesRegex(LanguageError, "Conflicting"):
            parse_rel(text.replace('@Example_Family3("source")', '@Example_Family3("other")', 1))

    def test_annotation_payloads_are_strings_not_roles_or_code(self):
        for source in (
            "import Core;global{node n @Core_Integer(7);}",
            "import Core;global{node n @Core_Int(\"7\");}",
            'import Core;global{f @Core_Call{node n @Core_Call.callee("7");}}',
            "import Core;global{node n(Core_Int);}",
        ):
            with self.subTest(source=source), self.assertRaises(LanguageError):
                parse_rel(source)

    def test_unary_payload_absence_empty_and_distinct_values_are_not_reconciled(self):
        graph = parse_rel('''import Example;global{node n;
<a @Example_Number>{global.n @Example_Number.number;}
<b @Example_Number("")>{global.n @Example_Number.number;}
<c @Example_Number("3")>{global.n @Example_Number.number;}
}''')
        self.assertEqual({rel.payload for rel in graph.relations}, {None, "", "3"})
        self.assertEqual(set(parse_rel(graph.render()).relations), set(graph.relations))


if __name__ == "__main__":
    unittest.main()
