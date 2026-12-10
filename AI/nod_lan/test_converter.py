import unittest

from nod.language import LanguageError

from .converter import compile_rel, inspect_rel, source_set, to_rel
from .reductions import grammar_coverage
from .semantic_graph import parse_rel


MINIMAL = """import Core;

global {
    Counter @Core_Class {
        node value @Core_Int;
    }
}
"""
COUNTER = """package main {
class Counter {Int value;}
constructor func Counter(Int value) Counter {this.value=value;}
func Counter.add(Int amount) Int {this.value=this.value+amount;return this.value;}
Counter counter=Counter(3);Counter alias=counter;
print(alias.add(2));print(counter.value);print(counter==alias);
}"""


class ConversionTests(unittest.TestCase):
    def test_exact_minimal_annotation_output(self):
        self.assertEqual(to_rel("class Counter {Int value;}"), MINIMAL)
        self.assertEqual(to_rel("package main{class Counter{value:Int;}}"), MINIMAL)
        self.assertEqual(to_rel("class Counter{@@Int value;}"), MINIMAL)

    def test_counter_is_readable_annotated_rel_not_old_scaffolding(self):
        text = to_rel(COUNTER)
        for expected in (
            "Counter @Core_Class", "create_Counter @Core_Constructor",
            "add @Core_Method", "set_value @Core_Assign", "@Core_Assign.target",
            "@Core_Assign.value @Core_Add", "print_equal @Core_Equal @Core_Print",
            "ref(global.program.create_Counter.params.value)",
        ):
            self.assertIn(expected, text)
        for forbidden in ("Req_", "_g1", "TokenSequence", "Core_SetTarget", "Core_SetValue", "SlotIndex", "SourceText"):
            self.assertNotIn(forbidden, text)

    def test_compact_nested_expression_is_its_own_result(self):
        graph = parse_rel(to_rel("package main{print(1+2);}"))
        addition = next(rel for rel in graph.relations if rel.name == "Core_Add")
        self.assertEqual(len(addition.arguments), 3)
        self.assertEqual(graph.entities[addition.arguments[0]].kind, "context")
        self.assertTrue(any(rel.name == "Core_Print" and rel.arguments == addition.arguments[:1]
                            for rel in graph.relations))
        self.assertEqual(len(graph.entities) - 1, 4)  # main, addition, left, right

    def test_all_generated_multiargument_roles_are_direct_unique_members(self):
        graph = parse_rel(to_rel(COUNTER))
        for relation in graph.relations:
            self.assertEqual(len(set((relation.owner, *relation.arguments))), len(relation.arguments) + 1)
            if len(relation.arguments) > 1:
                context = relation.arguments[0]
                self.assertTrue(graph.entities[context].context)
                self.assertTrue(all(graph.entities[member].parent == context for member in relation.arguments[1:]))
        graph.snapshot()

    def test_owner_and_identical_result_share_one_ref_across_distinct_relations(self):
        graph = parse_rel(to_rel(COUNTER))
        constructor = next(rel for rel in graph.relations if rel.name == "Core_Constructor")
        returns = next(rel for rel in graph.relations
                       if rel.name == "Core_Returns" and rel.arguments[0] == constructor.arguments[0])
        self.assertEqual(constructor.arguments[1], returns.arguments[1])
        text = graph.render()
        self.assertIn("@Core_Constructor.owner @Core_Returns.type", text)
        self.assertEqual(len(parse_rel(text).entities), len(graph.entities))

    def test_primitive_returns_need_no_separate_type_carrier(self):
        source = "package main{class A{Int x;}func A.f() Int{return this.x;}}"
        text = to_rel(source)
        graph = parse_rel(text)
        self.assertIn('@Core_ReturnType("Int")', text)
        self.assertNotIn("Core_Returns", text)
        self.assertNotIn("node result", text)
        self.assertEqual(len(graph.entities) - 1, 8)
        self.assertEqual(len(graph.relations), 6)
        self.assertLess(len(text), 439)
        for name in ("Int", "Bool", "Float", "String", "Type", "Prop"):
            with self.subTest(name=name):
                text = to_rel(f"package main{{class F{{}}func F.get({name} x) {name}{{return x;}}}}")
                self.assertIn(f'@Core_ReturnType("{name}")', text)
                self.assertNotIn("node result", text)

    def test_expanded_uplus_and_u_represent_the_identical_graph(self):
        graph = parse_rel(to_rel(COUNTER))
        for other in (parse_rel(graph.render(annotated=False)), parse_rel(graph.explicit_u(), notation="u")):
            self.assertEqual(graph.entities, other.entities)
            self.assertEqual(graph.members, other.members)
            self.assertEqual(set(graph.relations), set(other.relations))

    def test_compile_reports_annotation_expansion_without_source_reconstruction(self):
        result = compile_rel(COUNTER)
        self.assertNotIn("source", result)
        self.assertNotIn("sources", result)
        self.assertIn("Core_Assign(", result["expanded"])
        self.assertIn("Core_Assign(global.program.add.body|", result["explicitU"])
        self.assertTrue(any(row["production"] == "class_decl" and row["meaning"] == "class"
                            for row in result["reductions"]))
        self.assertFalse(any(row["production"] in {"name", "path", "postfix", "atom"} for row in result["reductions"]))
        self.assertTrue(result["inferences"])

    def test_inspection_accepts_handwritten_annotations(self):
        result = inspect_rel("import Core; global{Counter@Core_Class{node value@Core_Int;}}")
        self.assertGreater(result["stats"]["relations"], result["baseStats"]["relations"])
        self.assertIn("Core_ViewDescription", result["decorated"])
        self.assertNotIn("source", result)

    def test_equivalent_parentheses_and_string_escapes_do_not_change_graph(self):
        self.assertEqual(to_rel("package main{print(1);}"), to_rel("package main{print(((1)));}"))
        self.assertEqual(to_rel(r'package main{print("\u0061");}'), to_rel('package main{print("a");}'))

    def test_graph_reserved_and_relation_prefixed_source_names_are_preserved(self):
        result = compile_rel("package main{class global{Int node;}class Core_Custom{Bool ref;}global g;print(g.node);}")
        self.assertIn('@Core_Label("global")', result["rel"])
        self.assertIn("Core_Custom", result["rel"])

    def test_no_inverse_api_survives_the_replacement(self):
        import AI.nod_lan.converter as converter
        import AI.nod_lan.reductions as reductions
        for name in ("from_req", "round_trip", "generate", "to_req"):
            self.assertFalse(hasattr(converter, name), name)
        self.assertFalse(hasattr(reductions, "emit"))

    def test_compiling_checks_types_not_just_structure(self):
        with self.assertRaises(LanguageError):
            compile_rel("package main{Int x=true;}")
        graph = to_rel("package main{Int x=true;}")
        self.assertIn("Core_Init", graph)  # raw lowering is distinct from checking

    def test_complete_source_grammar_dispatch_remains_explicit(self):
        self.assertEqual(grammar_coverage()["missing"], [])
        self.assertEqual(grammar_coverage()["productions"], 55)

    def test_source_set_input_and_filename_budgets(self):
        for filename in ("main.nod", "../x", "/x", "a//b", "a\\b", "a:b", "a/./b", "a\x00b", " x.nod"):
            with self.subTest(filename=filename), self.assertRaises(LanguageError):
                source_set("", {filename: ""})
        for source, sources in ((None, {}), ("", []), ("", {1: ""}), ("", {"x": 1})):
            with self.subTest(source=source, sources=sources), self.assertRaises(LanguageError):
                source_set(source, sources)
        with self.assertRaises(LanguageError):
            to_rel(" " * 32001)
        with self.assertRaises(LanguageError):
            to_rel("", {f"{index}.nod": "" for index in range(33)})
        with self.assertRaises(LanguageError):
            to_rel("package main{}", {"part.nod": "class MissingPackage{}"})


if __name__ == "__main__":
    unittest.main()
