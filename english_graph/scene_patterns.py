"""Declarative decoration specifications, not registered JSON predicates or an interpreter."""

from dataclasses import dataclass

from .meta_format import Application, Context, Ordinary, Reference, render


CLAIM_MARKERS = {
    "Req_IsAssertedContext": "x is a context containing directly asserted facts and explicitly scoped claims.",
    "Req_IsNegativeClaim": "x quotes a single negative proposition; its content must not be asserted in its owner.",
    "Req_IsAttributedClaim": "x quotes attributed content, not an assertion that the content is true.",
    "Req_IsUncertainClaim": "x quotes uncertain content, not an assertion that the event happened.",
    "Req_IsConditionalClaim": "x quotes conditional content, not an assertion that its condition holds.",
}


@dataclass(frozen=True)
class ScenePattern:
    predicate: str
    description: str
    members: tuple[str, ...]
    premises: tuple[tuple[str, tuple[str, ...]], ...]

    def render(self) -> str:
        lines = [
            f"// {self.description}",
            "<!",
            "    g {",
            f"        {self.predicate}(c);",
            "    }",
            "    <=",
            "    g {",
            "        c {",
        ]
        lines.extend(f"            node {member};" for member in self.members)
        lines.extend(f"            {name}({', '.join(args)});" for name, args in self.premises)
        lines.extend(("        }", "        Req_IsAssertedContext(c);", "    }", "!>"))
        return "\n".join(lines)


SCENE_PATTERNS = (
    ScenePattern("Req_IsReadingScene",
                 "Recognize a context containing a person reading a book; the roles share one reading event.",
                 ("e", "a", "b"), (
                     ("Req_IsReading", ("e",)), ("Req_IsPerson", ("a",)),
                     ("Req_IsBook", ("b",)), ("Req_Agent", ("e", "a")), ("Req_Theme", ("e", "b")),
                 )),
    ScenePattern("Req_IsGivingScene",
                 "Recognize giving with a person as giver and a person as recipient; do not infer ownership.",
                 ("e", "a", "b", "r"), (
                     ("Req_IsGiving", ("e",)), ("Req_IsPerson", ("a",)), ("Req_IsPerson", ("r",)),
                     ("Req_Agent", ("e", "a")), ("Req_Theme", ("e", "b")), ("Req_Recipient", ("e", "r")),
                 )),
    ScenePattern("Req_IsEatingScene",
                 "Recognize a person eating food; the food is the patient of that same eating event.",
                 ("e", "a", "f"), (
                     ("Req_IsEating", ("e",)), ("Req_IsPerson", ("a",)), ("Req_IsFood", ("f",)),
                     ("Req_Agent", ("e", "a")), ("Req_Patient", ("e", "f")),
                 )),
    ScenePattern("Req_IsSchoolTravelScene",
                 "Recognize a person traveling to a school, without claiming that the person has arrived.",
                 ("e", "a", "s"), (
                     ("Req_IsTraveling", ("e",)), ("Req_IsPerson", ("a",)), ("Req_IsSchool", ("s",)),
                     ("Req_Agent", ("e", "a")), ("Req_Destination", ("e", "s")),
                 )),
    ScenePattern("Req_IsCameraObservationScene",
                 "Recognize observing a target with a camera; agent, target and instrument share one event.",
                 ("e", "a", "t", "i"), (
                     ("Req_IsObserving", ("e",)), ("Req_IsPerson", ("a",)), ("Req_IsCamera", ("i",)),
                     ("Req_Agent", ("e", "a")), ("Req_Theme", ("e", "t")), ("Req_Instrument", ("e", "i")),
                 )),
    ScenePattern("Req_IsNamedAnimalScene",
                 "Recognize an animal connected to a name; a name elsewhere in the context is insufficient.",
                 ("a", "n"), (
                     ("Req_IsAnimal", ("a",)), ("Req_NameOf", ("n", "a")),
                 )),
    ScenePattern("Req_IsTeacherHelpingChild",
                 "Recognize a teacher acting in a helping event whose patient is a child.",
                 ("e", "a", "b"), (
                     ("Req_IsHelping", ("e",)), ("Req_IsTeacher", ("a",)), ("Req_IsChild", ("b",)),
                     ("Req_Agent", ("e", "a")), ("Req_Patient", ("e", "b")),
                 )),
    ScenePattern("Req_IsDeterminerNounScene",
                 "Recognize a determiner-to-noun word link, not an assertion about the noun's referent.",
                 ("d", "n"), (
                     ("Req_Determines", ("d", "n")), ("Req_IsDeterminer", ("d",)),
                     ("Req_IsNoun", ("n",)),
                 )),
    ScenePattern("Req_IsReadingBeforeEatingScene",
                 "Recognize one person reading a book before eating food; Before is explicit, not adjacency or cause.",
                 ("e", "a", "b", "f", "t"), (
                     ("Req_IsReading", ("e",)), ("Req_IsEating", ("f",)), ("Req_IsPerson", ("a",)),
                     ("Req_IsBook", ("b",)), ("Req_IsFood", ("t",)),
                     ("Req_Agent", ("e", "a")), ("Req_Theme", ("e", "b")),
                     ("Req_Agent", ("f", "a")), ("Req_Patient", ("f", "t")), ("Req_Before", ("e", "f")),
                 )),
)


CONJUNCTIVE_PATTERNS = (
    ("Req_IsPetMammal", "A mammal explicitly described as a pet; neither premise alone establishes both.",
     "<! Req_IsPetMammal(x)<=Req_IsMammal(x) && Req_IsPet(x) !>"),
    ("Req_IsStudentReader", "A student acting in a reading event; do not infer that every student reads.",
     "<! Req_IsStudentReader(y)<=Req_IsReading(x) && Req_Agent(x, y) && Req_IsStudent(y) !>"),
)


def app(name: str, *args: str) -> Application:
    return Application("Req_" + name, tuple(args))


@dataclass(frozen=True)
class StructuredPattern:
    predicate: str
    description: str
    body: Context

    def render(self) -> str:
        head = Context(self.body.name, (Application(self.predicate, ("c",)),), self.body.ordered)
        return "\n".join((
            "// " + self.description, "<!", render(head, 1),
            "    <=", render(self.body, 1), "!>",
        ))


STRUCTURED_PATTERNS = (
    StructuredPattern("Req_IsOrderedDeterminerNoun",
                      "Match a determiner before its linked noun in an ordered context; intervening members are allowed.",
                      Context("g", (
                          Context("c", (
                              Ordinary("d"), Ordinary("n"),
                              app("Determines", "d", "n"), app("IsDeterminer", "d"), app("IsNoun", "n"),
                          ), True),
                          app("IsAssertedContext", "c"),
                      ))),
    StructuredPattern("Req_IsOrderedAdjectiveNoun",
                      "Match an adjective before the noun it modifies; do not infer modification from order alone.",
                      Context("g", (
                          Context("c", (
                              Ordinary("a"), Ordinary("n"),
                              app("IsAdjective", "a"), app("IsNoun", "n"), app("Modifies", "a", "n"),
                          ), True),
                          app("IsAssertedContext", "c"),
                      ))),
    StructuredPattern("Req_IsReadingThenEatingScene",
                      "Combine already recognized child scenes with an explicit temporal Before link; sibling order is irrelevant.",
                      Context("g", (
                          Context("c", (
                              Context("reading", ()), Context("eating", ()),
                              app("IsAssertedContext", "reading"), app("IsAssertedContext", "eating"),
                              app("IsReadingScene", "reading"), app("IsEatingScene", "eating"),
                              app("Before", "reading", "eating"),
                          )),
                          app("IsAssertedContext", "c"),
                      ))),
    StructuredPattern("Req_IsOrderedReadingEatingDescription",
                      "Recognize ordered descriptions of reading then eating, not a claim about event times or adjacency.",
                      Context("g", (
                          Context("c", (
                              Context("reading", ()), Context("eating", ()),
                              app("IsAssertedContext", "reading"), app("IsAssertedContext", "eating"),
                              app("IsReadingScene", "reading"), app("IsEatingScene", "eating"),
                          ), True),
                          app("IsAssertedContext", "c"),
                      ))),
    StructuredPattern("Req_IsSharedActorRoutine",
                      "Match two linked events through distinct local references to one existing person; do not merge references.",
                      Context("g", (
                          Ordinary("p"), app("IsPerson", "p"),
                          Context("c", (
                              Context("reading", (
                                  Reference("actor", "g.p"), Ordinary("e"), Ordinary("book"),
                                  app("IsReading", "e"), app("IsBook", "book"),
                                  app("Agent", "e", "actor"), app("Theme", "e", "book"),
                              )),
                              Context("eating", (
                                  Reference("actor", "g.p"), Ordinary("e"), Ordinary("food"),
                                  app("IsEating", "e"), app("IsFood", "food"),
                                  app("Agent", "e", "actor"), app("Patient", "e", "food"),
                              )),
                              app("IsAssertedContext", "reading"), app("IsAssertedContext", "eating"),
                              app("Before", "reading", "eating"),
                          )),
                          app("IsAssertedContext", "c"),
                      ))),
    StructuredPattern("Req_IsReportedReadingScene",
                      "Recognize that a person reports reading content; do not promote the quoted reading to an asserted event.",
                      Context("g", (
                          Context("c", (
                              Ordinary("speaker"), app("IsPerson", "speaker"),
                              Context("report", (
                                  Ordinary("e"), Ordinary("reader"), Ordinary("book"),
                                  app("IsReading", "e"), app("IsPerson", "reader"), app("IsBook", "book"),
                                  app("Agent", "e", "reader"), app("Theme", "e", "book"),
                              )),
                              app("IsAttributedClaim", "report"), app("Says", "speaker", "report"),
                          )),
                          app("IsAssertedContext", "c"),
                      ))),
)


def describe_scene_patterns() -> str:
    signatures = [
        (pattern.predicate, pattern.description) for pattern in SCENE_PATTERNS
    ] + [(name, description) for name, description, _ in CONJUNCTIVE_PATTERNS]
    signatures += [(pattern.predicate, pattern.description) for pattern in STRUCTURED_PATTERNS]
    lines = [
        "// Additional decoration classifiers: specification only, not registered in the JSON demo.",
        "// Scene classifiers apply to an existing context; role classifiers apply to an existing entity.",
    ]
    for name, description in signatures:
        lines.extend((f"// {description}", f"{name}(x)"))
    lines.extend((
        "",
        "// Ordinary recognizers require the explicit asserted-context marker in their parent pattern.",
        "// Context/member declarations on the right match existing structure; they never create it.",
        "// Empty child patterns constrain context kind, not emptiness; extra members/facts are allowed.",
        "// A scene conclusion belongs to g and targets its child c, not c itself as owner.",
        "// Repeated matches reuse the conclusion; no new entities, contexts, literals or proof nodes are made.",
        "// Full scene patterns below deliberately require unordered g owners; [] explicitly tests ordered children.",
    ))
    for _, description, text in CONJUNCTIVE_PATTERNS:
        lines.extend(("", f"// {description}", text))
    for pattern in SCENE_PATTERNS:
        lines.extend(("", pattern.render()))
    for pattern in STRUCTURED_PATTERNS:
        lines.extend(("", pattern.render()))
    for name in CLAIM_MARKERS:
        lines.extend((
            "",
            f"// {name} must describe an already-existing context; failure is a diagnostic, not a kind conversion.",
            f"<! CheckCtx(x)<={name}(x) !>",
        ))
    return "\n".join(lines) + "\n"
