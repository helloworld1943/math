import unittest

from .catalog import BY_NAME, LITERAL_REQUIREMENTS, NOUN_CATEGORIES, common_noun_requirements
from .model import DemoError, answer, build


class NounTests(unittest.TestCase):
    def candidate(self, name, kind):
        return {"entities": [{"id": "x", "label": "Referent", "kind": kind,
                              "mentions": [{"start": 0, "end": 1, "quote": "x"}]}],
                "requirements": [{"predicate": name, "arguments": ["x"], "polarity": "positive",
                                  "mode": "asserted", "evidence": {"start": 0, "end": 1, "quote": "x"}}]}

    def test_every_new_category_accepts_its_roles_but_does_not_grant_literal_permission(self):
        names = []
        for kinds, text in NOUN_CATEGORIES.values():
            for line in text.strip().splitlines():
                name = "Req_" + line.split("|")[0]
                names.append(name)
                self.assertNotIn(name, LITERAL_REQUIREMENTS)
                for kind in kinds:
                    with self.subTest(name=name, kind=kind):
                        data = self.candidate(name, kind)
                        self.assertTrue(build("x", data)["structuralAccepted"])
                        self.assertEqual(answer("x", data, {"predicate": name, "arguments": ["x"]})["answer"], "yes")
                        data["entities"][0]["value"] = "description"
                        with self.assertRaisesRegex(DemoError, "whitelist"):
                            build("x", data)
        self.assertEqual(len(set(names)), 30)

    def test_word_nodes_are_not_animal_or_person_referents(self):
        for name in ("Req_IsBear", "Req_IsWolf", "Req_IsSheep", "Req_IsShepherd", "Req_IsLesson"):
            with self.subTest(name=name), self.assertRaisesRegex(DemoError, "does not permit"):
                build("x", self.candidate(name, "word"))

    def test_no_taxonomy_or_species_is_invented(self):
        for declared, absent, kind in (("Req_IsWolf", "Req_IsMammal", "animal"),
                                       ("Req_IsFlock", "Req_IsSheep", "animal")):
            data = self.candidate(declared, kind)
            self.assertEqual(answer("x", data, {"predicate": absent, "arguments": ["x"]})["answer"], "unknown")
            self.assertEqual(len(build("x", data)["proposal"]["requirements"]), 1)
        self.assertIn("Req_IsSheep", BY_NAME)

    def test_all_200_additions_have_valid_roles_and_no_literal_permission(self):
        rows = common_noun_requirements()
        self.assertEqual(len(rows), 200)
        for row in rows:
            self.assertEqual(BY_NAME[row.name], row)
            self.assertNotIn(row.name, LITERAL_REQUIREMENTS)
            for kind in row.kinds[0]:
                with self.subTest(name=row.name, kind=kind):
                    data = self.candidate(row.name, kind)
                    self.assertTrue(build("x", data)["structuralAccepted"])
                    data["entities"][0]["value"] = "hidden description"
                    with self.assertRaisesRegex(DemoError, "whitelist"):
                        build("x", data)
            with self.subTest(name=row.name), self.assertRaisesRegex(DemoError, "does not permit"):
                build("x", self.candidate(row.name, "word"))

    def test_ambiguous_food_and_animal_senses_are_separate(self):
        self.assertEqual(BY_NAME["Req_IsChicken"].kinds, (("animal",),))
        self.assertEqual(BY_NAME["Req_IsChickenMeat"].kinds, (("object",),))
        self.assertEqual(BY_NAME["Req_IsFish"].kinds, (("animal",),))
        self.assertEqual(BY_NAME["Req_IsFishMeat"].kinds, (("object",),))


if __name__ == "__main__":
    unittest.main()
