from dataclasses import FrozenInstanceError
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from node import Entity, Graph
from .composition import COMPOSITION, Composition
from .executor import execute
from .frozen_graph import FrozenGraph, build_graph, freeze
from .semantic_model import Model
from .semantic_x import translate
from .x_engine import Checker
from .x_runtime import Runtime

EXAMPLE = Path(__file__).with_name("direct_example.x").read_text()


class FrozenGraphTests(unittest.TestCase):
    def test_build_output_is_only_entities_facts_and_foundation(self):
        graph = build_graph(EXAMPLE)
        self.assertIsInstance(graph, FrozenGraph)
        self.assertEqual(len(graph.snapshot.node_order), 1 + len(graph.nodes) + len(graph.fact_nodes))
        for node in graph.nodes.values():
            self.assertIs(type(node), Entity)
            self.assertEqual(set(json.loads(node.value)), {"symbol"})
        for node in graph.fact_nodes.values():
            self.assertEqual(set(json.loads(node.value)), {"predicate", "arguments"})
        self.assertEqual(set(graph.snapshot.node_order), {
            graph.snapshot.root, *graph.nodes.values(), *graph.fact_nodes.values(),
        })

    def test_no_mutable_graph_handle_escapes(self):
        graph = build_graph(EXAMPLE)
        self.assertFalse(hasattr(graph, "graph"))
        for attribute in ("create_node", "edit_link", "delete_node"):
            self.assertFalse(hasattr(graph.snapshot, attribute))

    def test_all_program_indexes_and_nested_sequences_are_read_only(self):
        graph = build_graph(EXAMPLE)
        for name in ("definitions", "properties", "owners", "by_subject", "ordered_records",
                     "nodes", "fact_nodes", "roles", "structure_report"):
            with self.subTest(index=name), self.assertRaises(TypeError):
                getattr(graph, name)["new"] = "value"
        with self.assertRaises(FrozenInstanceError):
            graph.goal = "other"
        with self.assertRaises(AttributeError):
            graph.records.append(graph.records[0])
        first = next(iter(graph.properties.values()))
        with self.assertRaises(AttributeError):
            first.append(first[0])
        with self.assertRaises(FrozenInstanceError):
            graph.records[0].name = "Req_Anything"
        with self.assertRaises(FrozenInstanceError):
            next(iter(graph.nodes.values())).value = b"changed"

    def test_builder_retained_references_cannot_mutate_the_frozen_view(self):
        model = Model(EXAMPLE)
        graph = freeze(model)
        original = graph.describe()
        model.records.clear()
        model.properties.clear()
        model.ordered_records.clear()
        model.definitions.clear()
        self.assertTrue(graph.records)
        self.assertTrue(graph.properties)
        self.assertEqual(graph.describe(), original)
        self.assertEqual(Runtime(self.checked(graph)).run()["output"], ["15"])

    def checked(self, graph):
        checker = Checker(graph)
        checker.require("Req_CheckProgram", graph.goal)
        return checker

    def test_semantics_and_runtime_cannot_allocate_graph_nodes_or_edit_edges(self):
        graph = build_graph(EXAMPLE)
        before = self.structure(graph)
        with patch.object(Graph, "create_node", side_effect=AssertionError("Post-build allocation")), \
             patch.object(Graph, "edit_link", side_effect=AssertionError("Post-build edge mutation")):
            checker = self.checked(graph)
            self.assertIs(checker.m, graph)
            self.assertEqual(Runtime(checker).run()["output"], ["15"])
        self.assertEqual(self.structure(graph), before)

    def test_graph_reference_cannot_be_replaced_after_freezing(self):
        graph = build_graph(EXAMPLE)
        checker = Checker(graph)
        with self.assertRaisesRegex(ValueError, "cannot be replaced"):
            checker.m = Model(EXAMPLE, graph_checks=False)
        checker.m = graph
        self.assertIs(checker.m, graph)

    def test_runtime_requires_successful_freeze(self):
        checker = Checker(Model(EXAMPLE, graph_checks=False))
        with self.assertRaisesRegex(ValueError, "frozen output"):
            Runtime(checker)
        with self.assertRaisesRegex(ValueError, "successful grammar"):
            freeze(checker.m)

    def test_grammar_is_completed_and_frozen_before_any_semantic_rule(self):
        from .x_engine import RULES
        original = RULES["Req_DeclaredType"]
        seen = []

        def verify(checker, *args):
            self.assertIsInstance(checker.m, FrozenGraph)
            seen.append(checker.m.fingerprint)
            return original.function(checker, *args)

        from dataclasses import replace
        with patch.dict(RULES, {"Req_DeclaredType": replace(original, function=verify)}):
            result = execute(EXAMPLE)
        self.assertTrue(result["accepted"], result["error"])
        self.assertTrue(seen)
        self.assertEqual(set(seen), {result["programGraph"]["fingerprint"]})
        roots = [result["events"][index]["rule"] for index in result["roots"]]
        self.assertEqual(roots, ["Req_GraphWellFormed", "Req_CheckProgram"])

    def test_bad_grammar_never_reaches_freeze_or_semantics(self):
        text = EXAMPLE.replace("Req_DeclaredType(x, Int);", "")
        result = execute(text)
        self.assertFalse(result["programGraph"]["frozen"])
        self.assertFalse(result["compositionAccepted"])
        self.assertFalse(any(event["rule"] == "Req_CheckProgram" for event in result["events"]))

    def test_fingerprint_is_identical_for_grammar_semantics_and_runtime(self):
        reports = [
            execute(EXAMPLE, composition_only=True), execute(EXAMPLE, check_only=True), execute(EXAMPLE),
        ]
        self.assertTrue(all(report["programGraph"]["frozen"] for report in reports))
        self.assertEqual(len({report["programGraph"]["fingerprint"] for report in reports}), 1)
        self.assertEqual(len({report["programGraph"]["graphNodes"] for report in reports}), 1)
        self.assertEqual(reports[0]["events"][-1]["phase"], "grammar/build")
        self.assertTrue(any(event["phase"] == "independent X checking" for event in reports[1]["events"]))
        self.assertTrue(reports[2]["runtimeTrace"])

    def test_fingerprint_includes_actual_layer0_node_kinds(self):
        graph = build_graph(EXAMPLE)
        data = [
            (node.number, node.kind, node.value.hex() if node.value is not None else None,
             [graph.snapshot.get_output(node, slot).number
              for slot in range(graph.snapshot.get_output_count(node))])
            for node in graph.snapshot.node_order
        ]
        self.assertEqual(graph.fingerprint, hashlib.sha256(
            json.dumps(data, separators=(",", ":")).encode()).hexdigest())
        untyped = [(number, "node", value, outputs) for number, _, value, outputs in data]
        self.assertNotEqual(graph.fingerprint, hashlib.sha256(
            json.dumps(untyped, separators=(",", ":")).encode()).hexdigest())

    def test_static_computation_uses_a_fixed_graph_not_new_req_nodes(self):
        text = translate("package main {const Type T=Int;T x=5;print(x);}")["text"]
        graph = build_graph(text)
        before = self.structure(graph)
        with patch.object(Graph, "create_node", side_effect=AssertionError("Static graph allocation")):
            checker = self.checked(graph)
            self.assertTrue(any(event["rule"] == "Req_StaticValue" for event in checker.events))
            self.assertFalse(any(row.name == "Req_StaticValue" for row in graph.records))
            self.assertEqual(Runtime(checker).run()["output"], ["5"])
        self.assertEqual(before, self.structure(graph))

    def test_graph_remains_frozen_on_semantic_and_runtime_failure(self):
        semantic = execute(translate("package main {Int x=true;}")["text"])
        runtime = execute(translate("package main {print(1/0);}")["text"])
        for result in (semantic, runtime):
            self.assertFalse(result["accepted"])
            self.assertTrue(result["programGraph"]["frozen"])
            self.assertTrue(result["compositionAccepted"])
        self.assertEqual(semantic["runtimeTrace"], [])
        self.assertTrue(runtime["runtimeTrace"])

    def test_loops_and_recursive_calls_only_change_external_state(self):
        source = """package main {class F {}
static func F.factorial(Int n) Int {if(n<=1){return 1;}else{return n*F.factorial(n-1);}}
Int i=0;while(i<3){print(F.factorial(i));i=i+1;}}"""
        graph = build_graph(translate(source)["text"])
        checker = self.checked(graph)
        before = self.structure(graph)
        first, second = Runtime(checker), Runtime(checker)
        self.assertEqual(first.run()["output"], ["1", "1", "2"])
        self.assertEqual(second.run()["output"], ["1", "1", "2"])
        self.assertEqual(before, self.structure(graph))
        self.assertIs(first.c.m, second.c.m)

    def test_general_builder_works_with_an_unrelated_schema_and_req_vocabulary(self):
        schema = Composition("""
%ownership Req_Belongs 0 1
%entry Req_Start 0
%reach_skip Req_Belongs
%entity Req_Root root n n*
%entity Req_Leaf leaf n
%relation Req_Belongs n n
%relation Req_Start n
Req_Root: (node, Req_Leaf*)
Req_Leaf: (node)
Req_Belongs: (Req_Root, Req_Leaf)
Req_Start: (Req_Root)
%owned Req_Root 0 1* placement
%owner Req_Leaf : Req_Root
%placed Req_Leaf
""")
        graph = build_graph("""node r;node value;
Req_Leaf(value);Req_Root(r,value);Req_Belongs(r,value);Req_Start(r);""", schema=schema)
        self.assertEqual(graph.goal, "r")
        self.assertEqual(graph.owners["value"], "r")
        self.assertEqual(graph.role("value"), "leaf")
        self.assertFalse(any(row.name in ("Req_IsVar", "Req_CheckProgram", "Req_InContext") for row in graph.records))

    def test_schema_metadata_validation_is_explicit(self):
        for prefix in ("%entry Req_Missing 0\n", "%ownership Req_IsVar 0 9\n",
                       "%reach_skip Req_Missing\n"):
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                Composition(COMPOSITION.source + "\n" + prefix)

    def test_schema_cannot_embed_semantic_callbacks_or_python_actions(self):
        for action in (
            "%execute Req_Initialize python_callback",
            "Req_Hidden: { __import__('os') }",
            "%callback Req_IsVar Req_StaticValue",
        ):
            with self.subTest(action=action), self.assertRaises(ValueError):
                Composition(COMPOSITION.source + "\n" + action + "\n")

    def test_standalone_generic_builder_imports_no_semantic_or_runtime_code(self):
        script = """
import importlib.abc,json,sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        forbidden=('nod','bridges_layers.x_rules','bridges_layers.x_engine',
                   'bridges_layers.independent','bridges_layers.x_runtime','bridges_layers.rt_programs')
        if any(fullname==p or fullname.startswith(p+'.') for p in forbidden):
            raise ImportError('Unexpected grammar dependency: '+fullname)
sys.meta_path.insert(0,Block())
from bridges_layers.frozen_graph import build_graph
g=build_graph(sys.stdin.read())
assert g.structure_validated
print(json.dumps(g.describe()))
"""
        result = subprocess.run([sys.executable, "-S", "-c", script], input=EXAMPLE,
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["frozen"])

    @staticmethod
    def structure(graph):
        return tuple((node.number, node.value, tuple(
            graph.snapshot.get_output(node, slot).number
            for slot in range(graph.snapshot.get_output_count(node))))
            for node in graph.snapshot.node_order)


if __name__ == "__main__":
    unittest.main()
