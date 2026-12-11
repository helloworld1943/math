import re
import unittest

from nod.language import LanguageError

from .converter import compile_rel, inspect_rel, source_set, to_rel
from .reductions import grammar_coverage
from .semantic_graph import parse_rel


MINIMAL = """import Core;

global {
  Counter <v1 @Core_Class> {
    node value <v1 @Core_Int>;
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
    def test_exact_minimal_angle_output(self):
        for source in ("class Counter {Int value;}", "package main{class Counter{value:Int;}}",
                       "class Counter{@@Int value;}"):
            self.assertEqual(to_rel(source), MINIMAL)

    def test_compiler_uses_only_angle_groups_and_shared_declarations(self):
        text = to_rel(COUNTER)
        for required in ("Counter <", "@Core_Class", "@Core_Constructor", "@Core_Method",
                         "@Core_Assign.target", "@Core_Add", "@Core_Reference.declaration"):
            self.assertIn(required, text)
        self.assertNotRegex(text, r"\bref\(|\bview\s+\w+\s+@|Req_")
        graph = parse_rel(text)
        self.assertTrue(all(entity.kind in {"node", "context", "sequence"}
                            for entity in graph.entities.values()))
        assignment = next(rel for rel in graph.relations if rel.name == "Core_Assign")
        self.assertEqual(assignment.arguments[1], "global.program.Counter.value")
        self.assertNotIn(assignment.arguments[0] + ".target", graph.entities)
        self.assertEqual(sum(path == "global.program.Counter.value" for path in graph.entities), 1)

    def test_counter_compaction_has_measurable_structural_and_text_savings(self):
        text = to_rel(COUNTER)
        graph = parse_rel(text)
        self.assertLess(len(text.encode()), 3400)
        self.assertLess(len(text.splitlines()), 95)
        self.assertEqual(len(graph.entities) - 1, 26)
        self.assertEqual(len(graph.relations), 31)
        self.assertLessEqual(len(graph.groups), 27)
        self.assertEqual(graph.entities["global.program.alias"].kind, "node")
        effects = [rel for rel in graph.relations if rel.name == "Core_Print"]
        call = next(rel for rel in graph.relations if rel.name == "Core_Call"
                    and rel.arguments[0] == "global.program.print_add")
        self.assertTrue(any(effect.group == call.group for effect in effects))
        self.assertNotIn("global.program.alias.counter", graph.entities)
        self.assertTrue(any(rel.name == "Core_Init" and rel.arguments ==
                            ("global.program.alias", "global.program.counter") for rel in graph.relations))

    def test_generated_short_group_names_do_not_change_source_binding_names(self):
        result = compile_rel("package main{Int v1=3;Int v2=v1;print(v2);}")
        self.assertIn("global.program.v1", result["rel"])
        graph = parse_rel(result["rel"])
        second = next((rel.arguments[0] for rel in graph.relations
                       if rel.name == "Core_Label" and rel.payload == "v2"), "global.program.v2")
        self.assertTrue(any(rel.name == "Core_Init" and rel.arguments ==
                            (second, "global.program.v1") for rel in graph.relations))

    def test_simple_assignment_needs_only_statement_and_shared_binding_roles(self):
        source = "package main{Int a=1;Int b=2;a=b;print(a);}"
        graph = parse_rel(to_rel(source))
        assignment = next(rel for rel in graph.relations if rel.name == "Core_Assign")
        self.assertEqual(graph.entities[assignment.arguments[0]].kind, "node")
        self.assertEqual(assignment.arguments[1:], ("global.program.a", "global.program.b"))
        self.assertEqual(assignment.owner, "global.program")
        self.assertFalse(any(path.startswith(assignment.arguments[0] + ".") for path in graph.entities))
        self.assertFalse(any(rel.name == "Core_Reference" and rel.owner == assignment.arguments[0]
                             for rel in graph.relations))

    def test_repeated_operand_roles_keep_distinct_evaluation_occurrence_when_required(self):
        graph = parse_rel(to_rel("package main{Int x=3;print(x+x);}"))
        addition = next(rel for rel in graph.relations if rel.name == "Core_Add")
        self.assertEqual(addition.arguments[1], "global.program.x")
        self.assertNotEqual(addition.arguments[1], addition.arguments[2])
        read = next(rel for rel in graph.relations if rel.name == "Core_Reference"
                    and rel.arguments[0] == addition.arguments[2])
        self.assertEqual(read.arguments[1], "global.program.x")

    def test_operation_occurrence_is_still_its_result(self):
        graph = parse_rel(to_rel("package main{print(1+2);}"))
        addition = next(rel for rel in graph.relations if rel.name == "Core_Add")
        self.assertEqual(addition.roles, ("expression", "left", "right"))
        self.assertTrue(graph.entities[addition.arguments[0]].context)
        self.assertTrue(any(rel.name == "Core_Print" and rel.arguments == addition.arguments[:1]
                            for rel in graph.relations))
        self.assertEqual(len(graph.entities) - 1, 4)

    def test_compiler_emits_complete_roles_with_unique_physical_targets(self):
        graph = parse_rel(to_rel(COUNTER))
        for relation in graph.relations:
            self.assertEqual(relation.roles, graph.schema[relation.name].roles)
            self.assertTrue(relation.group)
            self.assertEqual(len(set((relation.owner, *relation.arguments))), len(relation.arguments) + 1)
        graph.snapshot()

    def test_constructor_owner_and_return_type_select_shared_class_directly(self):
        graph = parse_rel(to_rel(COUNTER))
        constructor = next(rel for rel in graph.relations if rel.name == "Core_Constructor")
        returns = next(rel for rel in graph.relations if rel.name == "Core_Returns"
                       and rel.arguments[0] == constructor.arguments[0])
        self.assertEqual(constructor.arguments[1], returns.arguments[1])
        self.assertEqual(returns.arguments[1], "global.program.Counter")
        self.assertNotIn("global.program.create_Counter.owner", graph.entities)

    def test_primitive_returns_need_no_separate_type_carrier(self):
        graph = parse_rel(to_rel("package main{class A{Int x;}func A.f() Int{return this.x;}}"))
        self.assertEqual(len(graph.entities) - 1, 7)
        self.assertTrue(any(rel.name == "Core_ReturnType" and rel.payload == "Int" for rel in graph.relations))
        self.assertFalse(any(rel.name == "Core_Returns" for rel in graph.relations))
        for name in ("Int", "Bool", "Float", "String", "Type", "Prop"):
            with self.subTest(name=name):
                text = to_rel(f"package main{{class F{{}}func F.get({name} x) {name}{{return x;}}}}")
                self.assertIn(f'@Core_ReturnType("{name}")', text)
                self.assertNotIn("node result", text)

    def test_compact_expanded_and_explicit_u_have_identical_normalized_graph(self):
        graph = parse_rel(to_rel(COUNTER))
        for text, notation in ((graph.render(), "u+"), (graph.render(annotated=False), "u+"),
                               (graph.explicit_u(), "u")):
            with self.subTest(notation=notation):
                other = parse_rel(text, notation=notation)
                self.assertEqual(graph.entities, other.entities)
                self.assertEqual(graph.members, other.members)
                self.assertEqual(set(graph.relations), set(other.relations))

    def test_compile_reports_groups_without_source_reconstruction(self):
        result = compile_rel(COUNTER)
        self.assertNotIn("source", result)
        self.assertNotIn("sources", result)
        self.assertIn("@Core_Assign", result["expanded"])
        self.assertIn("Core_Assign(global.program.add.body,", result["explicitU"])
        self.assertIn("target=global.", result["explicitU"])
        self.assertTrue(result["inferences"])
        self.assertTrue(any(row["production"] == "class_decl" and row["meaning"] == "class"
                            for row in result["reductions"]))

    def test_handwritten_current_groups_are_accepted(self):
        result = inspect_rel("import Core; global{Counter <classView @Core_Class>{node value <typeView @Core_Int>;}}")
        self.assertGreater(result["stats"]["relations"], result["baseStats"]["relations"])
        self.assertIn("Core_ViewDescription", result["decorated"])

    def test_equivalent_parentheses_and_string_escapes_do_not_change_graph(self):
        self.assertEqual(to_rel("package main{print(1);}"), to_rel("package main{print(((1)));}"))
        self.assertEqual(to_rel(r'package main{print("\u0061");}'), to_rel('package main{print("a");}'))

    def test_source_names_reserved_by_graph_syntax_are_preserved_by_labels(self):
        result = compile_rel("package main{class global{Int node;}class Core_Custom{Bool ref;}global g;print(g.node);}")
        self.assertIn('@Core_Label("global")', result["rel"])
        self.assertIn("Core_Custom", result["rel"])

    def test_no_inverse_api_survives(self):
        import AI.nod_lan.converter as converter
        import AI.nod_lan.reductions as reductions
        for name in ("from_req", "round_trip", "generate", "to_req"):
            self.assertFalse(hasattr(converter, name), name)
        self.assertFalse(hasattr(reductions, "emit"))

    def test_compiling_checks_types_not_just_structure(self):
        with self.assertRaises(LanguageError):
            compile_rel("package main{Int x=true;}")
        self.assertIn("Core_Init", to_rel("package main{Int x=true;}"))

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
