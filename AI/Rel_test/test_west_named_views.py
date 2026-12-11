import re
import unittest
from collections import defaultdict
from pathlib import Path

from AI.merge.vocabulary import ALLOWED_PAYLOADS

from .angle_view_graph import parse_angle_view_graph


SOURCE = Path(__file__).resolve().parents[2] / "2west/chapters_01_10.u+"


class SharedChapterIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text()
        cls.graph = parse_angle_view_graph(cls.source)
        cls.names = defaultdict(set)
        for application in cls.graph.applications.values():
            if application.relation.endswith(
                ("PersonName", "CountryName", "CityName", "PlaceName", "OrganizationName")
            ):
                cls.names[application.relation, application.payload].update(application.bindings.values())

    def person(self, name):
        targets = self.names["merge_PersonName", name]
        self.assertEqual(len(targets), 1, name)
        return next(iter(targets))

    def test_only_numbered_identifiers_and_current_unified_group_syntax(self):
        self.assertEqual(self.graph.imports, ("merge",))
        self.assertNotIn("//", self.source)
        self.assertNotIn("/*", self.source)
        self.assertNotIn("ref(", self.source)
        self.assertNotRegex(self.source, r"\bview\s+x\d+\s+@")
        self.assertNotRegex(self.source, r"(?m)^\s*node\s+x\d+\s+@merge_\w+(?:\(|\s|;)")
        self.assertIn("<", self.source)
        self.assertTrue(all(app.view is not None for app in self.graph.applications.values()))
        self.assertEqual(len(self.graph.entities), 4548)
        self.assertEqual(len(self.graph.applications), 9780)
        identifiers = [path.split(".")[-1] for path in self.graph.names if path != "global"]
        self.assertTrue(all(re.fullmatch(r"x[1-9][0-9]*", name) for name in identifiers))
        self.assertEqual(len(identifiers), len(set(identifiers)))
        for application in self.graph.applications.values():
            if application.payload is not None:
                self.assertIn(application.relation, ALLOWED_PAYLOADS)

    def test_ten_original_chapter_contexts_stay_in_order(self):
        expected = ["x2", "x356", "x750", "x1123", "x1472",
                    "x1947", "x2425", "x2953", "x3440", "x4145"]
        root = "global.x1"
        self.assertEqual(self.graph.entities[root].kind, "sequence")
        self.assertEqual(self.graph.members[root], [root + "." + name for name in expected])
        self.assertEqual([self.graph.entities[path].member_index for path in self.graph.members[root]],
                         list(range(10)))

    def test_compact_source_keeps_complete_application_and_identity_counts(self):
        self.assertLess(len(self.source.encode()), 550_000)
        self.assertLess(len(self.source.splitlines()), 9_100)
        self.assertEqual(len(self.graph.views), 5192)
        self.assertRegex(self.source, r"x\d+\s+<x\d+\s+@merge_")
        self.assertRegex(self.source, r"(?m)^\s*<x\d+\s+@merge_")
        self.assertEqual(len(self.graph.entities), 4548)
        self.assertEqual(len(self.graph.applications), 9780)
        self.assertRegex(
            self.source,
            r'node x8 @merge_HasDuration\.duration <x4992 @merge_IsDuration @merge_Time\("P129600Y"\)>;',
        )

    def test_aoguang_is_one_reused_identity_not_ten_declarations(self):
        identity = self.person("Aoguang")
        roles = defaultdict(set)
        for application in self.graph.applications.values():
            for role, target in application.bindings.items():
                if target == identity:
                    roles[application.relation].add(role)
        self.assertIn("visited", roles["merge_Visits"])
        self.assertIn("offerer", roles["merge_Offers"])
        self.assertIn("listener", roles["merge_Says"])
        self.assertIn("reporter", roles["merge_Reports"])
        self.assertGreater(sum(identity in app.bindings.values()
                               for app in self.graph.applications.values()), 20)
        fear = [app for app in self.graph.applications.values()
                if app.relation == "merge_IsAfraid" and identity in app.bindings.values()]
        self.assertEqual(len(fear), 3)
        self.assertTrue(all(app.owner != "global" and app.view is not None for app in fear))
        self.assertEqual(len({app.owner for app in fear}), 3)

    def test_main_characters_and_place_identities_are_shared(self):
        for name in ("Sun Wukong", "Subodhi", "Jade Emperor", "Guanyin", "Laozi",
                     "Nata", "Chen Guangrui", "Yin Wenjiao", "Xuanzang"):
            self.person(name)
        for first, second in (
            ("Hui'an", "Moksa"),
            ("Tathagata", "Sakyamuni"),
            ("Li Jing", "Li the Pagoda Bearer"),
            ("Sha Wujing", "Curtain-Raising General"),
            ("River Float", "Xuanzang"),
            ("Chen E", "Chen Guangrui"),
        ):
            self.assertEqual(self.person(first), self.person(second), (first, second))
        for name in ("Flower-Fruit Mountain", "Water-Curtain Cave",
                     "Garden of Immortal Peaches"):
            self.assertEqual(len(self.names["merge_PlaceName", name]), 1, name)
        for name in ("Aolai", "Great Tang"):
            self.assertEqual(self.names["merge_CountryName", name],
                             self.names["merge_PlaceName", name], name)
        wukong = self.person("Sun Wukong")
        owners = {
            app.owner.split(".")[2] for app in self.graph.applications.values()
            if wukong in app.bindings.values() and app.owner.startswith("global.x1.")
        }
        self.assertGreaterEqual(len(owners), 7)

    def test_shared_surnames_do_not_collapse_unrelated_people(self):
        self.assertEqual(len(self.names["merge_PersonName", "Li"]), 2)
        self.assertEqual(len(self.names["merge_PersonName", "Liu"]), 2)
        self.assertEqual(len(self.names["merge_PersonName", "Zhang"]), 5)
        self.assertNotEqual(self.person("Li Jing"), self.person("Li Biao"))
        self.assertNotEqual(self.person("Jade Emperor"), self.person("Taizong"))
        self.assertNotEqual(self.person("Aoguang"), self.person("Dragon King of the Jing River"))

    def test_designations_are_not_extra_people(self):
        wukong = self.person("Sun Wukong")
        naming = [app for app in self.graph.applications.values()
                  if app.relation == "merge_Names" and app.bindings.get("named") == wukong]
        self.assertTrue(naming)
        designation = naming[0].bindings["name"]
        self.assertNotEqual(designation, wukong)
        self.assertTrue(any(app.relation == "merge_IsWord" and designation in app.bindings.values()
                            for app in self.graph.applications.values()))
        self.assertFalse(any(app.relation == "merge_PersonName" and designation in app.bindings.values()
                             for app in self.graph.applications.values()))

    def test_forms_are_scoped_states_not_duplicate_staff_or_dragon_identities(self):
        changes = [app for app in self.graph.applications.values()
                   if app.relation == "merge_ChangesTo" and
                   app.bindings.get("change", "").endswith(".x942")]
        self.assertEqual(len(changes), 1)
        staff, state = changes[0].bindings["subject"], changes[0].bindings["value"]
        self.assertNotEqual(staff, state)
        self.assertTrue(self.graph.entities[state].context)
        needle = [app for app in self.graph.applications.values()
                  if app.relation == "merge_IsNeedle" and app.owner == state]
        self.assertEqual(len(needle), 1)
        self.assertEqual(needle[0].bindings["entity"], staff)
        dragon_change = [app for app in self.graph.applications.values()
                         if app.relation == "merge_ChangesFromTo" and
                         app.bindings.get("change", "").endswith(".x3662")]
        self.assertEqual(len(dragon_change), 1)
        application = dragon_change[0]
        subject = application.bindings["subject"]
        before, after = application.bindings["before"], application.bindings["after"]
        self.assertNotEqual(before, after)
        self.assertTrue(any(app.relation == "merge_IsFish" and app.owner == before
                            and subject in app.bindings.values()
                            for app in self.graph.applications.values()))
        self.assertTrue(any(app.relation == "merge_IsDragon" and app.owner == after
                            and subject in app.bindings.values()
                            for app in self.graph.applications.values()))

    def test_exact_diagram_contains_no_view_entities_or_invented_role_targets(self):
        graph = self.graph
        physical = graph.diagram()
        self.assertLess(len(graph.entities), 4982)
        self.assertEqual(len(physical["nodes"]), len(graph.entities) + len(graph.applications))
        self.assertFalse(set(graph.views) & set(graph.entities))
        for application in graph.applications.values():
            self.assertTrue(application.bindings)
            self.assertNotIn(application.owner, application.bindings.values())
            self.assertEqual(len(application.bindings), len(set(application.bindings.values())))
            self.assertTrue(all(path in graph.entities for path in application.bindings.values()))
        for node in physical["nodes"]:
            self.assertEqual(len(node["outputs"]), len(node["outputRoles"]))
            self.assertTrue(all(target < node["position"] for target in node["outputs"]))
        self.assertEqual(len(physical["nodes"]), 14328)
        self.assertEqual(physical["edges"], 27464)


if __name__ == "__main__":
    unittest.main()
