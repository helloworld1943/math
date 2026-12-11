import unittest

from .converter import compile_rel, to_rel
from .semantic_graph import parse_rel
from .test_converter import COUNTER, MINIMAL


class DiagramTests(unittest.TestCase):
    def test_exact_minimal_expanded_physical_graph(self):
        graph = parse_rel(MINIMAL)
        diagram = graph.diagram()
        nodes = diagram["nodes"]
        self.assertEqual(len(nodes), graph.snapshot()["physicalNodes"])
        self.assertEqual(len(nodes), 5)  # root, class, field, two relations
        by_symbol = {node["symbol"]: node for node in nodes if "symbol" in node}
        root, owner, value = (by_symbol[path] for path in ("global", "global.Counter", "global.Counter.value"))
        self.assertEqual(root["outputs"], [])
        self.assertEqual(owner["outputs"], [root["id"]])
        self.assertEqual(value["outputs"], [owner["id"]])
        int_relation = next(node for node in nodes if node["label"] == "Core_Int")
        self.assertEqual(int_relation["outputs"], [owner["id"], value["id"]])
        self.assertEqual(int_relation["outputRoles"], ["owner", "view"])
        self.assertEqual(int_relation["arguments"][0]["path"], "global.Counter.value")
        self.assertEqual(diagram["edges"], sum(len(node["outputs"]) for node in nodes))

    def test_all_links_are_actual_earlier_distinct_slot_targets(self):
        graph = parse_rel(to_rel(COUNTER))
        diagram = graph.diagram()
        by_id = {node["id"]: node for node in diagram["nodes"]}
        for node in diagram["nodes"]:
            self.assertEqual(len(node["outputs"]), len(node["outputRoles"]))
            self.assertEqual(len(node["outputs"]), len(set(node["outputs"])))
            for target in node["outputs"]:
                self.assertLess(by_id[target]["position"], node["position"])
                self.assertNotEqual(by_id[target]["kind"], "relation")
            if node["kind"] == "relation":
                self.assertEqual(node["outputs"][0], node["context"])
                self.assertEqual(node["outputs"][1:], [arg["target"] for arg in node["arguments"]])

    def test_access_occurrences_sequence_members_and_literals_are_preserved(self):
        graph = parse_rel("""import Core; global{
node base;
inputs[
node first;
node middle <literal @Core_Integer("3")>;
node last;
<firstRead @Core_Reference>{
 global.inputs.first @Core_Reference.expression;
 global.base @Core_Reference.declaration;
}
<lastRead @Core_Reference>{
 global.inputs.last @Core_Reference.expression;
 global.base @Core_Reference.declaration;
}
]
}""")
        nodes = graph.diagram()["nodes"]
        members = {node["label"]: node for node in nodes if node.get("entityKind") == "node"}
        self.assertEqual([members[name]["memberIndex"] for name in ("first", "middle", "last")], [0, 1, 2])
        self.assertNotEqual(members["first"]["id"], members["last"]["id"])
        references = [node for node in nodes if node["label"] == "Core_Reference"]
        self.assertEqual(references[0]["arguments"][1]["target"], references[1]["arguments"][1]["target"])
        self.assertFalse(any(node.get("entityKind") == "ref" for node in nodes))
        relation = next(node for node in nodes if node["label"] == "Core_Integer")
        self.assertEqual(relation["payload"], "3")
        self.assertNotIn("memberIndex", relation)

    def test_compilation_and_checking_show_only_base_source_graph(self):
        result = compile_rel(COUNTER)
        diagram = result["diagram"]
        self.assertEqual(len(diagram["nodes"]), result["baseStats"]["physicalNodes"])
        self.assertFalse(any(node.get("derived") for node in diagram["nodes"]))
        self.assertNotIn("Core_ViewDescription", [node["label"] for node in diagram["nodes"]])
        self.assertGreater(result["stats"]["relations"], result["baseStats"]["relations"])

    def test_expanded_input_has_same_fingerprint_and_source_mutations_change_it(self):
        graph = parse_rel(MINIMAL)
        self.assertEqual(graph.diagram()["fingerprint"],
                         parse_rel(graph.render(annotated=False)).diagram()["fingerprint"])
        changed = MINIMAL.replace("Core_Int", "Core_Bool")
        self.assertNotEqual(graph.diagram()["fingerprint"], parse_rel(changed).diagram()["fingerprint"])
        before = (graph.entities.copy(), dict(graph.relations))
        graph.diagram()
        self.assertEqual((graph.entities, graph.relations), before)

    def test_literal_payload_is_data_not_markup(self):
        graph = parse_rel('import Core; global{node text <value @Core_Text("<svg onload=bad>")>;}')
        self.assertEqual(next(node for node in graph.diagram()["nodes"] if node["kind"] == "relation")["payload"],
                         "<svg onload=bad>")


if __name__ == "__main__":
    unittest.main()
