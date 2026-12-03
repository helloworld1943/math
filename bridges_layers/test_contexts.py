import json
from pathlib import Path
import subprocess
import sys
import unittest

from node import Context, Entity, Node

from .composition import COMPOSITION, Composition
from .executor import execute
from .frozen_graph import build_graph, freeze
from .semantic_model import Model
from .semantic_x import translate
from .x_syntax import XError, parse_graph, scan


class ContextSyntaxTests(unittest.TestCase):
    def test_local_parent_and_arbitrary_ancestor_names_are_visible(self):
        parsed = parse_graph("""
node global;
context parent {
    node shared;
    context left { node secret; }
    context right {
        node local;
        context deep { Req_Example(local, shared, global, left, deep, right); }
    }
}
Req_Outside(parent);
""")
        row = next(row for row in parsed.records if row.name == "Req_Example")
        self.assertEqual([arg.name for arg in row.arguments],
                         ["local", "shared", "global", "left", "deep", "right"])
        self.assertEqual(row.context, "deep")
        self.assertEqual(parsed.containers["deep"], "right")

    def test_parent_sibling_and_root_cannot_access_internal_members(self):
        for text in (
            "context qt { node gg; } Req_Example(gg);",
            "context qt { node gg; } Req_Example(qt.gg);",
            "context p { context left { node secret; } Req_Example(secret); }",
            "context p { context left { node secret; } context right { Req_Example(secret); } }",
            "context p { context left { node secret; } context right { Req_Example(left.secret); } }",
        ):
            with self.subTest(text=text), self.assertRaises(XError):
                scan(text)

    def test_reused_local_names_have_distinct_internal_identities(self):
        parsed = parse_graph("""
context left { node x; Req_Example(x); }
context right { node x; Req_Example(x); }
""")
        rows = [row for row in parsed.records if row.name == "Req_Example"]
        self.assertEqual([row.arguments[0].name for row in rows], ["left.x", "right.x"])
        self.assertEqual(parsed.containers["left.x"], "left")
        self.assertEqual(parsed.containers["right.x"], "right")

    def test_nearest_declaration_shadows_ancestor(self):
        parsed = parse_graph("node x; context p { node x; context c { Req_Example(x); } }")
        self.assertEqual(parsed.records[-1].arguments[0].name, "p.x")

    def test_duplicate_local_declarations_and_malformed_contexts_fail(self):
        for text in ("context a { node x; node x; }", "node a; context a {}",
                     "context a {", "}", "context 1 {}", "context a;"):
            with self.subTest(text=text), self.assertRaises(XError):
                scan(text)

    def test_forward_references_remain_disallowed(self):
        for text in ("Req_Example(x); node x;",
                     "context a { Req_Example(b); } context b {}"):
            with self.subTest(text=text), self.assertRaises(XError):
                scan(text)

    def test_depth_limit_is_an_explicit_error(self):
        text = "".join(f"context c{i} {{" for i in range(102)) + "}" * 102
        with self.assertRaisesRegex(XError, "nesting limit"):
            scan(text)


class ContextGraphTests(unittest.TestCase):
    def test_entities_and_contexts_use_actual_layer0_kinds(self):
        graph = build_graph(translate("package main {Int x=3;print(x);}")["text"])
        for symbol, node in graph.nodes.items():
            self.assertIs(type(node), Context if symbol in graph.contexts else Entity)
        self.assertTrue(all(type(node) is Node for node in graph.fact_nodes.values()))
        self.assertIs(type(graph.snapshot.root), Node)
        for item, actual in zip(graph.export()["nodes"], graph.snapshot.node_order):
            self.assertEqual(item["layer0Kind"], actual.kind)
            if item["kind"] == "entity":
                self.assertEqual(item["isContext"], isinstance(actual, Context))

    def test_opaque_membership_and_fact_membership_are_actual_frozen_links(self):
        text = translate("package main {Int x=3;print(x);}")["text"]
        graph = build_graph(text)
        package = graph.nodes["package_main"]
        self.assertIs(graph.snapshot.get_output(graph.nodes["x"], 0), package)
        row = next(row for row in graph.records if row.name == "Req_Initialize")
        node = graph.fact_nodes[row.id]
        slot = json.loads(node.value)["contextSlot"]
        self.assertIs(graph.snapshot.get_output(node, slot), package)
        self.assertEqual(len(graph.snapshot.node_order), 1 + len(graph.nodes) + len(graph.fact_nodes))
        exported = {item["id"]: item for item in graph.export()["nodes"]}
        self.assertEqual(exported[node.number]["context"], package.number)
        self.assertEqual(exported[graph.nodes["x"].number]["context"], package.number)
        self.assertTrue(exported[package.number]["isContext"])
        header = exported[package.number]["line"]
        self.assertEqual(text.splitlines()[header - 1].strip(), "context package_main {")

    def test_context_slot_deduplicates_an_existing_argument_link(self):
        graph = build_graph(translate("package main {Int x=3;}")["text"])
        row = next(row for row in graph.records if row.name == "Req_Item")
        payload = json.loads(graph.fact_nodes[row.id].value)
        self.assertEqual(payload["contextSlot"], payload["arguments"][0]["slot"])

    def test_context_is_an_entity_not_a_second_semantic_classification(self):
        graph = build_graph(translate("package main {class Box {Int n;}}")["text"])
        self.assertIn("Box", graph.contexts)
        self.assertEqual(graph.role("Box"), "class")
        self.assertEqual(sum(row.name == "Req_Context" and row.arguments[0].name == "Box"
                             for row in graph.records), 1)

    def test_untyped_graph_container_can_wrap_a_program(self):
        example = Path(__file__).with_name("direct_example.x").read_text()
        graph = build_graph("context envelope {\n" + example + "\n}")
        self.assertEqual(graph.role("envelope"), "context")
        self.assertIn("envelope", graph.contexts)
        result = execute("context envelope {\n" + example + "\n}")
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["15"])

    def test_freeze_copies_containers_and_membership(self):
        model = Model(translate("package main {Int x=3;}")["text"])
        graph = freeze(model)
        before = graph.fingerprint
        model.containers["x"] = None
        self.assertEqual(graph.containers["x"], "package_main")
        self.assertEqual(graph.fingerprint, before)
        with self.assertRaises(TypeError):
            graph.containers["x"] = None
        with self.assertRaises(AttributeError):
            graph.contexts.add("new")

    def test_contexts_are_identical_across_all_stages(self):
        text = translate("package main {Int x=3;print(x);}")["text"]
        grammar = execute(text, composition_only=True)
        executed = execute(text)
        self.assertEqual(grammar["grammarGraph"], executed["grammarGraph"])
        self.assertTrue(executed["runtimeTrace"])

    def test_declarative_context_relation_can_use_unrelated_vocabulary(self):
        schema = Composition("""
%context Req_Box
%ownership Req_Owns 0 1
%entry Req_Start 0
%entity Req_Root root n
%entity Req_Value value n
%relation Req_Box n
%relation Req_Owns n n
%relation Req_Start n
Req_Box: (node)
Req_Root: (node)
Req_Value: (node)
Req_Owns: (node, node)
Req_Start: (node)
""")
        graph = build_graph("""context outer {
node value;
Req_Value(value);
Req_Root(outer);
}
Req_Start(outer);
""", schema=schema)
        self.assertEqual(graph.containers["value"], "outer")
        self.assertTrue(any(row.name == "Req_Box" for row in graph.records))
        self.assertFalse(any(row.name == "Req_Context" for row in graph.records))

    def test_manual_context_fact_cannot_fake_a_container(self):
        example = Path(__file__).with_name("direct_example.x").read_text()
        with self.assertRaisesRegex(XError, "context declaration"):
            build_graph(example + "\nReq_Context(program);")

    def test_context_metadata_rejects_invalid_shapes(self):
        for suffix in ("%context Req_Missing", "%context Req_IsVar", "%context Req_Context extra"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                Composition(COMPOSITION.source.replace("%context Req_Context", suffix))

    def test_grouped_x_executes_without_nod_or_site_packages(self):
        text = translate("package main {Int x=3;print(x);}")["text"]
        script = """
import importlib.abc,json,sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if fullname=='nod' or fullname.startswith('nod.'):
            raise ImportError('Unexpected Nod dependency: '+fullname)
sys.meta_path.insert(0,Block())
from bridges_layers.executor import execute
r=execute(sys.stdin.read())
assert r['accepted'],r['error']
assert r['summary']['output']==['3']
print('Independent grouped X execution passed')
"""
        result = subprocess.run([sys.executable, "-S", "-c", script], input=text,
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)


class ContextTranslationTests(unittest.TestCase):
    def test_translator_groups_real_scopes_and_preserves_rows(self):
        translated = translate("""package main {class F {}
static func F.f(Int n) Int {if(n>0){return n;}else{return 0;}}
print(F.f(3));}""")
        graph = build_graph(translated["text"])
        for symbol in ("program", "unit_main", "package_main", "F", "function", "body", "if"):
            self.assertIn(symbol, graph.contexts)
        for row in translated["rows"]:
            self.assertEqual(translated["text"].splitlines()[row["line"] - 1].strip(), row["text"])
        package_header = next(row for row in translated["rows"]
                              if row["predicate"] == "Req_Context" and row["symbol"] == "package_main")
        self.assertEqual(package_header["file"], "main.nod")
        self.assertEqual(package_header["sourceLine"], 1)
        result = execute(translated["text"])
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["3"])

    def test_sibling_packages_use_explicit_semantic_names_not_private_graph_handles(self):
        translated = translate("package main {import lib;print(lib.n);}",
                               {"lib.nod": "package lib {public Int n=7;}"})
        result = execute(translated["text"])
        self.assertTrue(result["accepted"], result["error"])
        self.assertEqual(result["summary"]["output"], ["7"])


if __name__ == "__main__":
    unittest.main()
