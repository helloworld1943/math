"""Deterministic, source-labeled illustrative English clips; not an English parser."""

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

from .catalog import BY_NAME, KINDS, SCENE_CLIPS, implication_rules
from .model import validate
from .meta_format import Application, Context, Ordinary, Reference, Statement


TOTAL_CLIPS = 1500
VARIABLES = re.compile(r"(Req_\w+)\(([^()]+)\)")
MODES = ("asserted", "attributed", "uncertain", "conditional")


@dataclass(frozen=True)
class Term:
    category: str
    noun: str
    kind: str
    mass: bool = False

    @property
    def indefinite(self) -> str:
        if self.mass:
            return self.noun
        return f"{'an' if self.noun[0] in 'aeiou' else 'a'} {self.noun}"


MASS_NOUNS = frozenset("""
    Bread Rice Pasta Soup Cheese Meat Beef Pork Milk Tea Coffee Juice Paper Sand
    Soil Snow Rain Wind WaterDrink FishMeat ChickenMeat Clothing Food Drink Money
""".split())


def term(category: str) -> Term:
    predicate = "Req_Is" + category
    spec = BY_NAME[predicate]
    if spec.inputs != ("entity",):
        raise ValueError(f"{predicate} is not a unary referent category")
    noun = {
        "FishMeat": "fish meat", "ChickenMeat": "chicken meat",
        "OrangeFruit": "orange", "WaterDrink": "water",
    }.get(category, re.sub(r"(?<!^)([A-Z])", r" \1", category).lower())
    preferred = {
        "Building": "place", "School": "place", "Hospital": "place", "River": "place",
        "Country": "place", "City": "place", "Flock": "concept", "Herd": "concept",
        "Crowd": "concept", "Team": "organization", "Rock": "object", "Stone": "object",
        "Sand": "object", "Soil": "object", "Snow": "object", "Cloud": "object",
        "Sun": "object", "Moon": "object", "Rain": "concept", "Wind": "concept",
    }.get(category)
    if preferred is None:
        preferred = "object" if spec.kinds[0] == KINDS else spec.kinds[0][0]
    if preferred not in spec.kinds[0]:
        raise ValueError(f"{predicate} does not permit the preferred referent kind {preferred}")
    return Term(category, noun, preferred, category in MASS_NOUNS)


@dataclass(frozen=True)
class Entity:
    symbol: str
    label: str
    kind: str
    anchor: str
    value: str | int | float | None = None


@dataclass(frozen=True)
class Fact:
    predicate: str
    arguments: tuple[str, ...]
    polarity: str = "positive"
    mode: str = "asserted"

    @property
    def atom(self) -> str:
        return f"{self.predicate}({', '.join(self.arguments)})"


@dataclass(frozen=True)
class Clip:
    tag: str
    domain: str
    pattern: str
    origin: str
    english: str
    entities: tuple[Entity, ...]
    facts: tuple[Fact, ...]
    rules: tuple[str, ...]
    sources: tuple[str, ...] = ()

    def meta_context(self) -> Context:
        from .catalog import LITERAL_REQUIREMENTS

        values = {entity.symbol: entity.value for entity in self.entities if entity.value is not None}
        statements: list[Statement] = [Ordinary(entity.symbol) for entity in self.entities]
        for index, fact in enumerate(self.facts):
            literal = None
            if (fact.predicate in LITERAL_REQUIREMENTS and fact.polarity == "positive"
                    and fact.mode == "asserted" and fact.arguments[0] in values):
                value = values[fact.arguments[0]]
                literal = value if isinstance(value, str) else json.dumps(value, allow_nan=False)
            application = Application(fact.predicate, fact.arguments, literal)
            if fact.polarity == "positive" and fact.mode == "asserted":
                statements.append(application)
                continue
            claim = f"claim{index + 1}"
            references = tuple(Reference(arg, f"global.scene.{arg}") for arg in dict.fromkeys(fact.arguments))
            statements.append(Context(claim, (*references, application)))
            if fact.polarity == "negative":
                statements.append(Application("Req_IsNegativeClaim", (claim,)))
            marker = {
                "attributed": "Req_IsAttributedClaim", "uncertain": "Req_IsUncertainClaim",
                "conditional": "Req_IsConditionalClaim",
            }.get(fact.mode)
            if marker is not None:
                statements.append(Application(marker, (claim,)))
        return Context("global", (
            Context("scene", tuple(statements),
                    ordered=self.tag == "the-apple-phrase" or self.pattern in ("word-use:0", "word-use:6", "word-use:7")),
            Application("Req_IsAssertedContext", ("scene",)),
        ))

    def render(self) -> str:
        from .world_format import render_world

        lines = [
            f"// '{self.tag}'",
            f"// origin: {self.origin}; domain: {self.domain}; pattern: {self.pattern}",
            f"// text: {self.english}",
            "// nodes: " + "; ".join(f"{entity.symbol} = {entity.label}" for entity in self.entities),
        ]
        lines.extend(f"// source: {url}" for url in self.sources)
        lines.append(render_world(self.meta_context()))
        return "\n".join(lines)

    def proposal(self) -> dict:
        evidence = {"start": 0, "end": len(self.english), "quote": self.english}
        entities = []
        for entity in self.entities:
            mention = re.search(re.escape(entity.anchor), self.english, re.IGNORECASE)
            if mention is None:
                raise ValueError(f"{self.tag}: absent entity anchor {entity.anchor!r}")
            row = {
                "id": entity.symbol, "label": entity.label, "kind": entity.kind,
                "mentions": [{"start": mention.start(), "end": mention.end(), "quote": mention.group()}],
            }
            if entity.value is not None:
                row["value"] = entity.value
            entities.append(row)
        return {"entities": entities, "requirements": [
            {"predicate": fact.predicate, "arguments": list(fact.arguments),
             "polarity": fact.polarity, "mode": fact.mode, "evidence": dict(evidence)}
            for fact in self.facts
        ]}

    def semantic_key(self) -> str:
        """Ignore IDs, display labels and literal spelling when rejecting synthetic duplicates."""
        symbols = {entity.symbol: index for index, entity in enumerate(self.entities)}
        payload = (
            tuple(entity.kind for entity in self.entities),
            sorted((fact.predicate, tuple(symbols[arg] for arg in fact.arguments), fact.polarity, fact.mode)
                   for fact in self.facts),
        )
        return hashlib.sha256(json.dumps(payload).encode()).hexdigest()

    def structure_key(self) -> str:
        symbols = {entity.symbol: index for index, entity in enumerate(self.entities)}
        kinds = {entity.symbol: entity.kind for entity in self.entities}
        payload = sorted(
            (fact.predicate if len(fact.arguments) != 1 or kinds[fact.arguments[0]] == "event"
             else f"category:{kinds[fact.arguments[0]]}",
             tuple(symbols[arg] for arg in fact.arguments), fact.polarity, fact.mode)
            for fact in self.facts
        )
        return hashlib.sha256(json.dumps(payload).encode()).hexdigest()


@lru_cache(maxsize=1)
def compiled_rules() -> tuple[tuple[str, tuple[str, ...], str, tuple[str, ...]], ...]:
    result = []
    for rule in implication_rules():
        atoms = VARIABLES.findall(rule)
        if len(atoms) != 2:
            raise ValueError("Clip deduction examples currently require a single-premise rule")
        (head, head_args), (body, body_args) = atoms
        result.append((head, tuple(head_args.split(", ")), body, tuple(body_args.split(", "))))
    return tuple(result)


def local_rules(facts: tuple[Fact, ...], limit: int = 2) -> tuple[str, ...]:
    known = {(fact.predicate, fact.arguments) for fact in facts
             if fact.polarity == "positive" and fact.mode == "asserted"}
    output = []
    for head, head_vars, body, body_vars in compiled_rules():
        for predicate, args in sorted(known):
            if predicate != body:
                continue
            bindings = dict(zip(body_vars, args, strict=True))
            conclusion = (head, tuple(bindings[var] for var in head_vars))
            if conclusion in known:
                continue
            output.append(f"{head}({', '.join(conclusion[1])}) <- {body}({', '.join(args)})")
            known.add(conclusion)
            if len(output) == limit:
                return tuple(output)
    return tuple(output)


class Scene:
    def __init__(self) -> None:
        self.entities: list[Entity] = []
        self.facts: list[Fact] = []

    def entity(self, label: str, kind: str, anchor: str | None = None,
               value: str | int | float | None = None) -> str:
        symbol = f"x{len(self.entities) + 1}"
        self.entities.append(Entity(symbol, label, kind, label if anchor is None else anchor, value))
        return symbol

    def noun(self, item: Term, *, mode: str = "asserted", anchor: str | None = None) -> str:
        symbol = self.entity(item.noun, item.kind, anchor)
        self.fact("Is" + item.category, symbol, mode=mode)
        return symbol

    def event(self, action: str, anchor: str, *, mode: str = "asserted") -> str:
        symbol = self.entity(action.lower() + " event", "event", anchor)
        self.fact("Is" + action, symbol, mode=mode)
        return symbol

    def fact(self, predicate: str, *args: str, polarity: str = "positive",
             mode: str = "asserted") -> None:
        fact = Fact("Req_" + predicate, tuple(args), polarity, mode)
        if fact in self.facts:
            raise ValueError(f"Duplicate scene fact: {fact.atom}")
        self.facts.append(fact)

    def finish(self, tag: str, domain: str, pattern: str, english: str, *,
               origin: str = "synthetic", sources: tuple[str, ...] = ()) -> Clip:
        facts = tuple(self.facts)
        clip = Clip(tag, domain, pattern, origin, english, tuple(self.entities), facts, local_rules(facts), sources)
        validate(clip.english, clip.proposal())
        return clip


def legacy_clips() -> tuple[Clip, ...]:
    clips = []
    for original in SCENE_CLIPS:
        tag, english = re.findall(r"^    // (.+)$", original, re.M)
        ids = re.findall(r"^    node (\w+);$", original, re.M)
        kinds = {symbol: set(KINDS) for symbol in ids}
        facts, rules = [], []
        for line in original.splitlines():
            if not line.startswith("    Req_"):
                continue
            for predicate, args in VARIABLES.findall(line):
                for symbol, allowed in zip(args.split(", "), BY_NAME[predicate].kinds, strict=True):
                    kinds[symbol].intersection_update(allowed)
            if " <- " in line:
                rules.append(line.strip().removesuffix(";"))
            else:
                predicate, args = VARIABLES.findall(line)[0]
                facts.append(Fact(predicate, tuple(args.split(", "))))
        entities = tuple(Entity(symbol, symbol, next(kind for kind in KINDS if kind in kinds[symbol]), english)
                         for symbol in ids)
        clips.append(Clip(tag.strip("'"), "starter", "starter", "synthetic", english, entities,
                          tuple(facts), tuple(rules)))
    return tuple(clips)


@dataclass(frozen=True)
class ActionPattern:
    key: str
    domain: str
    action: str
    verb: str
    actors: tuple[str, ...]
    objects: tuple[str, ...]
    places: tuple[str, ...]
    recipient: bool = False
    instrument: bool = False


def action_pattern(key: str, domain: str, action: str, verb: str, actors: str,
                   objects: str, places: str, *, recipient: bool = False,
                   instrument: bool = False) -> ActionPattern:
    return ActionPattern(key, domain, action, verb, tuple(actors.split()), tuple(objects.split()),
                         tuple(places.split()), recipient, instrument)


ACTION_PATTERNS = (
    action_pattern("home-reading", "home", "Reading", "reads", "Person Adult Child", "Book Notebook", "House Apartment Garden"),
    action_pattern("home-writing", "home", "Writing", "writes in", "Person Adult Student", "Notebook Book", "House Apartment Office"),
    action_pattern("home-finding", "home", "Finding", "finds", "Person Child Adult", "Key Toy Book", "House Apartment Garden"),
    action_pattern("home-opening", "home", "Opening", "opens", "Person Adult Child", "Door Window Box", "House Apartment Office"),
    action_pattern("home-closing", "home", "Closing", "closes", "Person Adult Teenager", "Door Window Box", "House Apartment Office"),
    action_pattern("home-using", "home", "Using", "uses", "Person Adult Teenager", "Computer Phone Camera", "House Apartment Garden"),
    action_pattern("cooking", "food", "Cooking", "cooks", "Chef Baker Person", "Soup Rice Pasta Potato", "House Restaurant Cafe"),
    action_pattern("eating", "food", "Eating", "eats", "Person Child Student", "Apple Bread Rice Banana", "House Restaurant Cafe"),
    action_pattern("baking", "food", "Producing", "makes", "Baker Chef Person", "Bread Cake Cookie", "House Restaurant Cafe"),
    action_pattern("food-buying", "food", "Buying", "buys", "Person Adult Farmer", "Bread Apple Potato Milk", "Shop Market Cafe"),
    action_pattern("food-giving", "food", "Giving", "gives", "Teacher Farmer Person", "Apple Bread Banana", "School House Garden", recipient=True),
    action_pattern("school-reading", "education", "Reading", "reads", "Student Teacher Child", "Book Notebook", "School Library Garden"),
    action_pattern("school-writing", "education", "Writing", "writes in", "Student Teacher Teenager", "Notebook Book", "School Library House"),
    action_pattern("school-teaching", "education", "Teaching", "teaches", "Teacher Person Adult", "Student Child Teenager", "School Library House"),
    action_pattern("school-helping", "education", "Helping", "helps", "Teacher Student Adult", "Child Teenager Person", "School Library Garden"),
    action_pattern("school-using", "education", "Using", "uses", "Student Teacher Teenager", "Computer Pen Pencil", "School Library House"),
    action_pattern("repairing", "work", "Repairing", "repairs", "Mechanic Engineer Carpenter", "Vehicle Door Chair", "Factory Office House", instrument=True),
    action_pattern("building", "work", "Constructing", "builds", "Carpenter Engineer Person", "Table Chair Box", "Factory House Farm", instrument=True),
    action_pattern("work-using", "work", "Using", "uses", "Engineer Scientist Mechanic", "Computer Phone Tool", "Office Factory School"),
    action_pattern("work-collecting", "work", "Collecting", "collects", "Waiter Person Chef", "Plate Cup Bowl", "Restaurant Cafe House"),
    action_pattern("work-measuring", "work", "Measuring", "measures", "Engineer Carpenter Scientist", "Door Table Window", "Office Factory House"),
    action_pattern("travel-visiting", "travel", "Visiting", "visits", "Person Adult Student", "Museum Library Park", "City"),
    action_pattern("travel-finding", "travel", "Finding", "finds", "Person Student Driver", "Key Bag Book", "Station Airport Hotel"),
    action_pattern("travel-buying", "travel", "Buying", "buys", "Person Adult Student", "Book Bag Bottle", "Shop Market Station"),
    action_pattern("travel-observing", "travel", "Observing", "observes", "Person Student Artist", "Bridge River Mountain", "City Park Island"),
    action_pattern("science-observing", "science", "Observing", "observes", "Scientist Student Person", "Moon Sun Cloud", "Field Meadow Hill", instrument=True),
    action_pattern("science-measuring", "science", "Measuring", "measures", "Scientist Engineer Student", "Rock Stone Plant", "School Field Garden"),
    action_pattern("science-collecting", "science", "Collecting", "collects", "Scientist Student Person", "Rock Stone Soil", "Field Beach Mountain"),
    action_pattern("science-using", "science", "Using", "uses", "Scientist Engineer Student", "Computer Camera Tool", "Office School Library"),
    action_pattern("science-finding", "science", "Finding", "finds", "Scientist Student Person", "Rock Stone Plant", "Field Mountain Island"),
    action_pattern("animal-observing", "animals", "Observing", "observes", "Person Student Farmer", "Bird Sheep Fish Turtle", "Farm Zoo River"),
    action_pattern("animal-helping", "animals", "Helping", "helps", "Person Farmer Shepherd", "Dog Sheep Goat", "Farm Field House"),
    action_pattern("animal-finding", "animals", "Finding", "finds", "Person Farmer Shepherd", "Dog Sheep Cat", "Farm Garden Village"),
    action_pattern("nature-collecting", "nature", "Collecting", "collects", "Person Student Scientist", "Stone Rock Soil", "Beach Field Garden"),
    action_pattern("nature-observing", "nature", "Observing", "observes", "Person Artist Scientist", "Flower Tree Cloud", "Garden Park Meadow"),
    action_pattern("nature-measuring", "nature", "Measuring", "measures", "Scientist Engineer Student", "Rock Tree Plant", "Field Garden Forest"),
    action_pattern("sports-playing", "sports", "Playing", "plays with", "Athlete Child Student", "Ball Toy Rope", "Park Playground Stadium"),
    action_pattern("sports-using", "sports", "Using", "uses", "Athlete Child Student", "Ball Rope Toy", "Park Playground Stadium"),
    action_pattern("sports-finding", "sports", "Finding", "finds", "Athlete Child Person", "Ball Bag Bottle", "Park Playground Stadium"),
    action_pattern("arts-observing", "arts", "Observing", "observes", "Artist Writer Student", "Flower Tree Book", "Museum Garden Library"),
    action_pattern("arts-writing", "arts", "Writing", "writes in", "Writer Journalist Student", "Book Notebook", "Library Office Cafe"),
    action_pattern("arts-producing", "arts", "Producing", "makes", "Artist Carpenter Person", "Toy Chair Box", "School House Factory"),
    action_pattern("arts-reading", "arts", "Reading", "reads", "Actor Musician Artist", "Book Notebook", "Library House School"),
    action_pattern("commerce-buying", "commerce", "Buying", "buys", "Person Teacher Artist", "Book Chair Camera", "Shop Market City"),
    action_pattern("commerce-selling", "commerce", "Selling", "sells", "Person Farmer Carpenter", "Apple Chair Book", "Shop Market Village"),
    action_pattern("commerce-producing", "commerce", "Producing", "produces", "Carpenter Baker Farmer", "Chair Bread Cheese", "Factory Farm Village"),
    action_pattern("commerce-receiving", "commerce", "Receiving", "receives", "Person Student Teacher", "Book Bag Phone", "Office School House"),
    action_pattern("community-giving", "community", "Giving", "gives", "Teacher Person Adult", "Book Toy Apple", "Library School Park", recipient=True),
    action_pattern("community-helping", "community", "Helping", "helps", "Person Teacher Student", "Child Adult Teenager", "Library Park Village"),
    action_pattern("community-finding", "community", "Finding", "finds", "Person Child Student", "Book Key Toy", "Library Park School"),
    action_pattern("community-opening", "community", "Opening", "opens", "Person Teacher Adult", "Door Box Window", "Library School Village"),
)


def choose(words: tuple[str, ...], index: int, offset: int = 0) -> Term:
    return term(words[(index + offset) % len(words)])


def make_action(pattern: ActionPattern, index: int) -> Clip:
    scene = Scene()
    form = index % 12
    cycle = index // 12
    actor = choose(pattern.actors, cycle, form)
    item = choose(pattern.objects, cycle // 2, form)
    place = choose(pattern.places, cycle // 3, form)
    event = scene.event(pattern.action, pattern.verb)
    agent = scene.noun(actor)
    theme = scene.noun(item)
    scene.fact("Agent", event, agent)
    role = {
        "Helping": "Patient", "Teaching": "Recipient", "Visiting": "Destination",
        "Repairing": "Patient", "Cooking": "Patient", "Eating": "Patient",
        "Opening": "Patient", "Closing": "Patient", "Using": "Instrument", "Playing": "Instrument",
    }.get(pattern.action, "Theme")
    scene.fact(role, event, theme)
    sentence = f"{actor.indefinite.capitalize()} {pattern.verb} {item.indefinite}"
    if pattern.recipient:
        recipient = term(("Child", "Student", "Adult")[cycle % 3])
        receiver = scene.noun(recipient)
        scene.fact("Recipient", event, receiver)
        sentence += f" to {recipient.indefinite}"
    if form in (1, 4, 7, 10):
        location = scene.noun(place)
        scene.fact("EventLocation", event, location)
        sentence += f" at {place.indefinite}"
    if pattern.instrument and form in (2, 5, 8, 11):
        instrument = term("Camera" if pattern.action == "Observing" else ("Hammer" if cycle % 2 else "Tool"))
        tool = scene.noun(instrument)
        scene.fact("Instrument", event, tool)
        sentence += f" using {instrument.indefinite}"
    if form in (3, 4, 5):
        time = ("09:00", "12:30", "16:45")[cycle % 3]
        at = scene.entity(time, "value", value=time)
        scene.fact("IsTime", at)
        scene.fact("EventTime", event, at)
        sentence += f" at {time}"
    if form == 5:
        name = ("Lily", "Alex", "Lucy", "Jack")[cycle % 4]
        name_node = scene.entity(name, "value", value=name)
        scene.fact("IsName", name_node)
        scene.fact("NameOf", name_node, agent)
        sentence += f"; the {actor.noun} is named {name}"
    if form in (6, 7, 8):
        other = term(("Book", "Bag", "Toy")[cycle % 3])
        owned = scene.noun(other)
        scene.fact("Owns", agent, owned)
        sentence += f"; the {actor.noun} owns {other.indefinite}"
    if form in (9, 10, 11):
        container = term(("Bag", "Box", "House")[cycle % 3])
        box = scene.noun(container)
        scene.fact("Inside", theme, box)
        sentence += f"; the {item.noun} is inside {container.indefinite}"
    return scene.finish(f"synthetic-{pattern.key}-{index:04d}", pattern.domain,
                        f"{pattern.key}:{form}", sentence + ".")


STATE_DOMAINS = (
    ("home", "Book Key Toy Phone", "Bag Box House", "Inside"),
    ("home", "Chair Table Sofa Bed", "Door Window", "Near"),
    ("animals", "Sheep Goat Cow Horse", "Farm Field Hill", "LocatedIn"),
    ("animals", "Bird Duck Goose Penguin", "River Lake Pond", "Near"),
    ("nature", "Rock Stone Sand Soil", "Cave Beach Field", "LocatedIn"),
    ("nature", "Cloud Sun Moon", "Mountain Hill Forest", "Above"),
    ("food", "Apple Bread Cheese Banana", "Bag Box Bowl", "Inside"),
    ("education", "Book Notebook Pen Pencil", "School Library House", "LocatedIn"),
    ("work", "Computer Tool Phone Camera", "Office Factory School", "LocatedIn"),
    ("travel", "Person Adult Student Driver", "Station Airport Hotel", "LocatedIn"),
    ("sports", "Ball Rope Bag Bottle", "Stadium Park Playground", "LocatedIn"),
    ("arts", "Book Toy Paper Notebook", "Museum Library School", "LocatedIn"),
    ("commerce", "Bread Apple Chair Camera", "Shop Market Warehouse", "LocatedIn"),
    ("community", "Person Teacher Child Student", "Library Park Village", "LocatedIn"),
)


def make_state(spec: tuple[str, str, str, str], index: int) -> Clip:
    domain, nouns, places, predicate = spec
    subjects, objects = tuple(nouns.split()), tuple(places.split())
    subject = choose(subjects, index // 4)
    reference = choose(objects, index // (4 * len(subjects)))
    form = index % 4
    scene = Scene()
    first, second = scene.noun(subject), scene.noun(reference)
    location_text = {
        "Inside": "inside", "Near": "near", "Above": "above", "LocatedIn": "at",
    }[predicate]
    phrase = f"The {subject.noun}"
    if form == 1:
        phrase += f" is not {location_text} {reference.indefinite}"
        scene.fact(predicate, first, second, polarity="negative")
    elif form == 2:
        phrase += f" may be {location_text} {reference.indefinite}"
        scene.fact(predicate, first, second, mode="uncertain")
    else:
        phrase += f" is {location_text} {reference.indefinite}"
        scene.fact(predicate, first, second)
        if form == 3:
            neighbor = term(("Book", "Stone", "Toy")[index // 4 % 3])
            third = scene.noun(neighbor)
            scene.fact("Near", first, third)
            phrase += f" and near {neighbor.indefinite}"
    return scene.finish(f"synthetic-state-{domain}-{predicate.lower()}-{index:04d}",
                        domain, f"state:{predicate}:{form}", phrase + ".")


def make_report(index: int) -> Clip:
    scene = Scene()
    speaker = choose(("Teacher", "Scientist", "Journalist", "Person"), index // 8)
    actor = choose(("Student", "Child", "Artist", "Adult"), index // 2)
    action, verb = (("Reading", "reads") if index % 2 == 0 else ("Eating", "eats"))
    if action == "Reading":
        item = term("Book" if index // 4 % 2 else "Notebook")
    else:
        item = term("Apple" if index // 4 % 2 else "Bread")
    person = scene.noun(speaker)
    event = scene.event(action, verb, mode="attributed")
    agent = scene.noun(actor, mode="attributed")
    theme = scene.noun(item, mode="attributed")
    scene.fact("Agent", event, agent, mode="attributed")
    scene.fact("Theme" if action == "Reading" else "Patient", event, theme, mode="attributed")
    predicate = "Says" if index % 4 < 2 else "Believes"
    reporting = "says" if predicate == "Says" else "believes"
    scene.fact(predicate, person, event)
    text = f"{speaker.indefinite.capitalize()} {reporting} that {actor.indefinite} {verb} {item.indefinite}."
    return scene.finish(f"synthetic-report-{index:04d}", "communication", f"report:{predicate}:{action}", text)


def make_condition(index: int) -> Clip:
    scene = Scene()
    actor = choose(("Student", "Child", "Adult", "Teacher"), index // 4)
    item = choose(("Book", "Notebook"), index // 8)
    snack = choose(("Apple", "Banana", "Bread", "Rice"), index // 2)
    first = scene.event("Reading", "reads", mode="conditional")
    person = scene.noun(actor, mode="conditional")
    book = scene.noun(item, mode="conditional")
    scene.fact("Agent", first, person, mode="conditional")
    scene.fact("Theme", first, book, mode="conditional")
    second = scene.event("Eating", "eats", mode="conditional")
    food = scene.noun(snack, mode="conditional")
    scene.fact("Agent", second, person, mode="conditional")
    scene.fact("Patient", second, food, mode="conditional")
    scene.fact("ConditionFor", first, second)
    text = f"If {actor.indefinite} reads {item.indefinite}, the {actor.noun} eats {snack.indefinite}."
    return scene.finish(f"synthetic-condition-{index:04d}", "reasoning", "condition:reading-eating", text)


def make_language(index: int) -> Clip:
    scene = Scene()
    form = index % 10
    noun = choose(("Apple", "Sheep", "Book", "Teacher", "Bird", "School"), index // 10)
    if form == 0:
        first = scene.entity("the", "word")
        second = scene.entity(noun.noun, "word")
        scene.fact("Determines", first, second)
        text = f'The phrase "the {noun.noun}" contains a determiner attached to the word "{noun.noun}".'
    elif form == 1:
        word = scene.entity(noun.noun, "word")
        scene.fact("IsCommonNoun", word)
        text = f'The word "{noun.noun}" is used as a common noun.'
    elif form == 2:
        pronoun = scene.entity("it", "word")
        referent = scene.noun(noun)
        scene.fact("IsPronoun", pronoun)
        scene.fact("RefersTo", pronoun, referent)
        text = f'The pronoun "it" refers to {noun.indefinite}.'
    elif form == 3:
        name = ("Lily", "Alex", "Lucy", "Jack", "Paris", "Japan")[index // 10 % 6]
        word = scene.entity(name, "word")
        scene.fact("IsProperNoun", word)
        text = f'The word "{name}" is used as a proper noun.'
    elif form in (4, 5):
        pronoun = "she" if form == 4 else "him"
        word = scene.entity(pronoun, "word")
        scene.fact("IsPronoun", word)
        event = scene.event("Reading", "reading")
        scene.fact("SubjectOf" if form == 4 else "ObjectOf", word, event)
        text = f'The pronoun "{pronoun}" is the {"subject" if form == 4 else "object"} word for a reading event.'
    elif form == 6:
        modifier = scene.entity("young", "word")
        head = scene.entity("shepherd", "word")
        scene.fact("IsAdjective", modifier)
        scene.fact("IsCommonNoun", head)
        scene.fact("Modifies", modifier, head)
        text = 'In "young shepherd", the adjective "young" modifies the common noun "shepherd".'
    elif form == 7:
        modifier = scene.entity("quietly", "word")
        head = scene.entity("reads", "word")
        scene.fact("IsAdverb", modifier)
        scene.fact("IsVerb", head)
        scene.fact("Modifies", modifier, head)
        text = 'In "reads quietly", the adverb "quietly" modifies the verb "reads".'
    elif form == 8:
        word = scene.entity("read", "word")
        scene.fact("IsPastTense", word)
        text = 'The verb word "read" is used in the past tense.'
    else:
        word = scene.entity("reads", "word")
        scene.fact("IsPresentTense", word)
        text = 'The verb word "reads" is used in the present tense.'
    return scene.finish(f"synthetic-language-{index:04d}", "language", f"word-use:{form}", text)


def make_sequence(index: int) -> Clip:
    scene = Scene()
    actor = choose(("Student", "Teacher", "Child", "Adult"), index // 4)
    book = choose(("Book", "Notebook"), index // 8)
    food = choose(("Apple", "Bread", "Banana", "Rice"), index // 2)
    first = scene.event("Reading", "reads")
    agent = scene.noun(actor)
    theme = scene.noun(book)
    scene.fact("Agent", first, agent)
    scene.fact("Theme", first, theme)
    second = scene.event("Eating", "eats")
    meal = scene.noun(food)
    scene.fact("Agent", second, agent)
    scene.fact("Patient", second, meal)
    predicate = "Before" if index % 2 == 0 else "After"
    scene.fact(predicate, first, second)
    text = f"{actor.indefinite.capitalize()} reads {book.indefinite} {predicate.lower()} the {actor.noun} eats {food.indefinite}."
    return scene.finish(f"synthetic-sequence-{index:04d}", "reasoning", f"sequence:{predicate}", text)


def make_intransitive(index: int) -> Clip:
    scene = Scene()
    actions = (
        ("Traveling", "travels", "Person Adult Driver Pilot", "Station Airport School Port"),
        ("Waiting", "waits", "Person Adult Student Child", "Station Library School Airport"),
        ("Working", "works", "Engineer Scientist Teacher Farmer", "Office School Farm Factory"),
        ("Winning", "wins", "Athlete Student Person Child", "Stadium School Park Playground"),
        ("Landing", "lands", "Vehicle", "Airport Field Island"),
        ("Launching", "launches", "Vehicle", "Field Island Port"),
        ("Speaking", "speaks", "Teacher Journalist Scientist Person", "School Library Office Museum"),
    )
    action, verb, actors, places = actions[index % len(actions)]
    actor = choose(tuple(actors.split()), index // len(actions))
    place = choose(tuple(places.split()), index // (2 * len(actions)))
    event = scene.event(action, verb)
    agent = scene.noun(actor)
    location = scene.noun(place)
    scene.fact("Agent", event, agent)
    relation = "Destination" if action in ("Traveling", "Landing") else "EventLocation"
    scene.fact(relation, event, location)
    preposition = "to" if action == "Traveling" else "at"
    text = f"{actor.indefinite.capitalize()} {verb} {preposition} {place.indefinite}."
    domain = "travel" if action in ("Traveling", "Landing", "Launching", "Waiting") else "communication"
    return scene.finish(f"synthetic-intransitive-{index:04d}", domain, f"intransitive:{action}", text)


def make_catalog_scene(category: str) -> Clip:
    item = term(category)
    scene = Scene()
    subject = scene.noun(item)
    group = BY_NAME["Req_Is" + category].group
    if item.kind == "person":
        event = scene.event("Reading", "reads")
        book = scene.noun(term("Book"))
        scene.fact("Agent", event, subject)
        scene.fact("Theme", event, book)
        text = f"{item.indefinite.capitalize()} reads a book."
        domain, pattern = "education", "role-reading"
    elif item.kind == "animal":
        place = scene.noun(term("Forest"))
        scene.fact("Near", subject, place)
        text = f"{item.indefinite.capitalize()} is near a forest."
        domain, pattern = "animals", "animal-near-place"
    elif group == "Body parts":
        person = scene.noun(term("Person"))
        scene.fact("PartOf", subject, person)
        text = f"The {item.noun} is part of a person."
        domain, pattern = "body", "body-part"
    elif group == "Food and drinks":
        person = scene.noun(term("Person"))
        scene.fact("Has", person, subject)
        text = f"A person has {item.indefinite}."
        domain, pattern = "food", "having-food-or-drink"
    elif item.kind == "place":
        person = scene.noun(term("Person"))
        scene.fact("LocatedIn", person, subject)
        text = f"A person is at {item.indefinite}."
        domain, pattern = "travel", "person-at-place"
    elif item.kind == "concept":
        text = f"The text describes {item.indefinite}."
        domain, pattern = "communication", "mentioned-concept"
    else:
        box = scene.noun(term("House"))
        scene.fact("Inside", subject, box)
        text = f"{item.indefinite.capitalize()} is inside a house."
        domain, pattern = "home", "object-inside-house"
    return scene.finish(f"synthetic-catalog-{category.lower()}", domain, pattern, text)


def catalog_scenes() -> tuple[Clip, ...]:
    groups = {
        "Animals", "Objects and places", "More animals", "People and roles", "More places",
        "Groups", "More objects", "Noun concepts", "Animal species", "People and occupations",
        "Food and drinks", "Everyday objects and tools", "Places and buildings",
        "Nature and geography", "Body parts",
    }
    return tuple(make_catalog_scene(row.name.removeprefix("Req_Is")) for row in BY_NAME.values()
                 if row.group in groups)


def make_named_scene(index: int) -> Clip:
    scene = Scene()
    categories = ("Person", "Sheep", "Dog", "Cat", "School", "Library", "CompanyName")
    category = categories[index % len(categories)]
    item = term("Person" if category == "CompanyName" else category)
    if category == "CompanyName":
        referent = scene.entity("company", "organization")
        noun = "company"
    else:
        referent = scene.noun(item)
        noun = item.noun
    name = ("Lily", "Alex", "Lucy", "Jack", "Oak", "Maple")[index // len(categories) % 6]
    named = scene.entity(name, "value", value=name)
    scene.fact("IsName", named)
    scene.fact("NameOf", named, referent)
    if index % 2:
        place = scene.noun(term("City"))
        scene.fact("LocatedIn", referent, place)
        text = f"The {noun} named {name} is in a city."
    else:
        text = f"The {noun} is named {name}."
    return scene.finish(f"synthetic-naming-{index:04d}", "communication", "naming", text)


def make_numbers(index: int) -> Clip:
    scene = Scene()
    first_value, second_value = 3 + index % 5, 10 + index % 7
    first = scene.entity(str(first_value), "value", value=first_value)
    second = scene.entity(str(second_value), "value", value=second_value)
    scene.fact("IsNumber", first)
    scene.fact("IsNumber", second)
    relation = ("LessThan", "DifferentFrom", "GreaterThan", "EqualTo")[index % 4]
    if relation == "GreaterThan":
        first, second = second, first
        first_value, second_value = second_value, first_value
    elif relation == "EqualTo":
        scene.entities[-1] = Entity(second, str(first_value), "value", str(first_value), first_value)
        second_value = first_value
    scene.fact(relation, first, second)
    phrase = {"LessThan": "less than", "GreaterThan": "greater than",
              "EqualTo": "equal to", "DifferentFrom": "different from"}[relation]
    text = f"The number {first_value} is {phrase} the number {second_value}."
    return scene.finish(f"synthetic-numbers-{index:04d}", "reasoning", f"numbers:{relation}", text)


def make_date(index: int) -> Clip:
    scene = Scene()
    actor = choose(("Person", "Student", "Teacher", "Driver"), index // 4)
    place = choose(("School", "Museum", "Library", "Farm"), index // 8)
    event = scene.event("Visiting", "visits")
    person = scene.noun(actor)
    destination = scene.noun(place)
    date = f"2026-12-{1 + index % 28:02d}"
    time = scene.entity(date, "value", value=date)
    scene.fact("IsDate", time)
    scene.fact("Agent", event, person)
    scene.fact("Destination", event, destination)
    scene.fact("EventTime", event, time)
    text = f"{actor.indefinite.capitalize()} visits {place.indefinite} on {date}."
    return scene.finish(f"synthetic-date-{index:04d}", "travel", "dated-visit", text)


def make_social(index: int) -> Clip:
    scene = Scene()
    first = choose(("Teacher", "Student", "Person", "Adult"), index // 6)
    second = choose(("Child", "Teenager", "Artist", "Musician"), index // 12)
    relation, phrase = (
        ("ParentOf", "is a parent of"), ("ChildOf", "is a child of"),
        ("SiblingOf", "is a sibling of"), ("FriendOf", "is a friend of"),
        ("Likes", "likes"), ("Knows", "knows"),
    )[index % 6]
    if relation == "ChildOf":
        first, second = term("Child"), term("Adult")
    actor, other = scene.noun(first), scene.noun(second)
    scene.fact(relation, actor, other)
    text = f"{first.indefinite.capitalize()} {phrase} {second.indefinite}."
    return scene.finish(f"synthetic-social-{index:04d}", "family", f"social:{relation}", text)


def relation_scenes() -> tuple[Clip, ...]:
    descriptions = (
        ("Outside", "Dog", "House", "A dog is outside a house.", "home"),
        ("Below", "Book", "Table", "A book is below a table.", "home"),
        ("LeftOf", "Book", "Box", "A book is to the left of a box.", "home"),
        ("RightOf", "Book", "Box", "A book is to the right of a box.", "home"),
        ("Contains", "Bag", "Book", "A bag contains a book.", "home"),
        ("LivesIn", "Person", "House", "A person lives in a house.", "home"),
        ("SpouseOf", "Adult", "Person", "An adult is a spouse of a person.", "family"),
        ("WorksFor", "Person", "Team", "A person works for a team.", "work"),
        ("MemberOf", "Student", "Team", "A student is a member of a team.", "community"),
        ("Leads", "Person", "Team", "A person leads a team.", "community"),
        ("Teaches", "Teacher", "Child", "A teacher teaches a child.", "education"),
        ("Dislikes", "Person", "Bread", "A person dislikes bread.", "food"),
        ("Helps", "Nurse", "Child", "A nurse helps a child.", "community"),
        ("Supports", "Lesson", "Warning", "A lesson is presented as supporting a warning.", "reasoning"),
        ("Contradicts", "Warning", "Promise", "A warning is presented as contradicting a promise.", "reasoning"),
        ("SameEntityAs", "Person", "Teacher", "A person and a teacher are described as the same entity.", "language"),
    )
    output = []
    for relation, first_category, second_category, text, domain in descriptions:
        scene = Scene()
        first = scene.noun(term(first_category))
        second = scene.noun(term(second_category))
        scene.fact(relation, first, second)
        output.append(scene.finish(f"synthetic-relation-{relation.lower()}", domain, f"relation:{relation}", text))
    attributes = (
        ("HasColor", "color"), ("HasSize", "size"), ("HasShape", "shape"),
        ("HasAttribute", "attribute"),
    )
    for relation, attribute in attributes:
        scene = Scene()
        book = scene.noun(term("Book"))
        value = scene.entity(attribute, "concept")
        scene.fact(relation, book, value)
        output.append(scene.finish(f"synthetic-property-{relation.lower()}", "home", f"property:{relation}",
                                   f"A book has a stated {attribute}."))
    scene = Scene()
    book, box, bag = scene.noun(term("Book")), scene.noun(term("Box")), scene.noun(term("Bag"))
    scene.fact("BetweenAnchor", book, box)
    scene.fact("BetweenAnchor", book, bag)
    output.append(scene.finish("synthetic-between-two-anchors", "home", "between",
                               "A book is between a box and a bag."))
    for relation, noun in (("HasDuration", "duration"), ("HasFrequency", "frequency"),
                           ("During", "interval"), ("EventManner", "manner"),
                           ("EventPurpose", "purpose"), ("EventCause", "cause"),
                           ("EventResult", "result"), ("EventTopic", "topic")):
        scene = Scene()
        event = scene.event("Reading", "reading")
        reference = scene.entity(noun, "concept")
        scene.fact(relation, event, reference)
        text = (f"A reading event occurs during an interval." if relation == "During"
                else f"A reading event has a stated {noun}.")
        output.append(scene.finish(f"synthetic-event-property-{relation.lower()}", "communication",
                                   f"event-property:{relation}", text))
    for relation, phrase in (("StartsAt", "starts at"), ("EndsAt", "ends at")):
        scene = Scene()
        event = scene.event("Reading", "reading")
        time = scene.entity("09:00", "value", value="09:00")
        scene.fact("IsTime", time)
        scene.fact(relation, event, time)
        output.append(scene.finish(f"synthetic-clock-{relation.lower()}", "education", f"clock:{relation}",
                                   f"A reading event {phrase} 09:00."))
    for relation, phrase in (("Overlaps", "overlaps"), ("SameTimeAs", "happens at the same time as"),
                             ("Causes", "is stated to cause")):
        scene = Scene()
        reading, eating = scene.event("Reading", "reading"), scene.event("Eating", "eating")
        scene.fact(relation, reading, eating)
        output.append(scene.finish(f"synthetic-events-{relation.lower()}", "reasoning", f"events:{relation}",
                                   f"A reading event {phrase} an eating event."))
    for relation, phrase in (("EarlierThan", "earlier than"), ("LaterThan", "later than")):
        scene = Scene()
        values = ("2026-12-01", "2026-12-02") if relation == "EarlierThan" else ("2026-12-02", "2026-12-01")
        first, second = (scene.entity(value, "value", value=value) for value in values)
        scene.fact("IsDate", first)
        scene.fact("IsDate", second)
        scene.fact(relation, first, second)
        output.append(scene.finish(f"synthetic-dates-{relation.lower()}", "reasoning", f"dates:{relation}",
                                   f"The date {values[0]} is {phrase} the date {values[1]}."))
    scene = Scene()
    event, child = scene.event("Giving", "giving"), scene.noun(term("Child"))
    scene.fact("Beneficiary", event, child)
    output.append(scene.finish("synthetic-giving-beneficiary", "community", "beneficiary",
                               "A giving event benefits a child."))
    scene = Scene()
    event, farm = scene.event("Traveling", "traveling"), scene.noun(term("Farm"))
    scene.fact("Source", event, farm)
    output.append(scene.finish("synthetic-travel-source", "travel", "source",
                               "A traveling event starts from a farm."))
    scene = Scene()
    teacher = scene.noun(term("Teacher"))
    question = scene.entity("question", "concept")
    scene.fact("Asks", teacher, question)
    output.append(scene.finish("synthetic-asking-a-question", "communication", "question",
                               "A teacher asks a question."))
    scene = Scene()
    apple, concept = scene.noun(term("Apple")), scene.entity("concept", "concept")
    scene.fact("InstanceOf", apple, concept)
    output.append(scene.finish("synthetic-instance-of-concept", "reasoning", "instance",
                               "An apple is described as an instance of a concept."))
    return tuple(output)


def word_category_scenes() -> tuple[Clip, ...]:
    categories = {
        "Preposition": ("in", 'The word "in" is used as a preposition.'),
        "Conjunction": ("and", 'The word "and" is used as a conjunction.'),
        "Interjection": ("oh", 'The word "oh" is used as an interjection.'),
        "Singular": ("book", 'The word "book" is used in the singular.'),
        "Plural": ("books", 'The word "books" is used in the plural.'),
        "PersonName": ("Lily", 'The mention "Lily" names a person.'),
        "CountryName": ("Japan", 'The mention "Japan" names a country.'),
        "CityName": ("Paris", 'The mention "Paris" names a city.'),
        "RegionName": ("Brittany", 'The mention "Brittany" names a geographic region.'),
        "OrganizationName": ("UNESCO", 'The mention "UNESCO" names an organization.'),
        "CompanyName": ("ExampleCo", 'The mention "ExampleCo" names a company.'),
        "LanguageName": ("English", 'The mention "English" names a language.'),
        "EmailAddress": ("reader@example.org", 'The mention "reader@example.org" expresses an email address.'),
        "WebAddress": ("https://example.org", 'The mention "https://example.org" expresses a web address.'),
        "Quantity": ("quantity", "The text describes a measured quantity."),
        "Money": ("money", "The text describes money."),
        "Percentage": ("percentage", "The text describes a percentage."),
    }
    output = []
    for category, (anchor, text) in categories.items():
        scene = Scene()
        word = scene.entity(anchor, "word")
        scene.fact("Is" + category, word)
        output.append(scene.finish(f"synthetic-word-category-{category.lower()}", "language",
                                   f"word-category:{category}", text))
    for category, name in (("Country", "Japan"), ("City", "Paris")):
        scene = Scene()
        referent = scene.entity(name, "place", value=name)
        scene.fact("Is" + category, referent)
        output.append(scene.finish(f"synthetic-literal-{category.lower()}", "travel",
                                   f"literal:{category}", f"{name} is a {category.lower()}."))
    return tuple(output)


def event_category_scenes() -> tuple[Clip, ...]:
    output = []
    for row in BY_NAME.values():
        if row.group not in ("Event classes", "Reusable actions"):
            continue
        action = row.name.removeprefix("Req_Is")
        scene = Scene()
        scene.event(action, action.lower())
        output.append(scene.finish(f"synthetic-event-category-{action.lower()}", "communication",
                                   f"event-category:{action}", f"The text describes a {action.lower()} event."))
    return tuple(output)


def generate_synthetic() -> tuple[Clip, ...]:
    output = list(catalog_scenes() + relation_scenes() + word_category_scenes() + event_category_scenes())
    for index in range(96):
        output.extend(make_action(pattern, index) for pattern in ACTION_PATTERNS)
        output.extend(make_state(spec, index) for spec in STATE_DOMAINS)
        output.extend((make_report(index), make_condition(index), make_language(index),
                       make_sequence(index), make_intransitive(index), make_named_scene(index),
                       make_numbers(index), make_date(index), make_social(index)))
    return tuple(output)


def corpus_metrics(clips: tuple[Clip, ...]) -> dict:
    return {
        "clips": len(clips),
        "origins": dict(sorted(Counter(clip.origin for clip in clips).items())),
        "domains": dict(sorted(Counter(clip.domain for clip in clips).items())),
        "source_urls": len({url for clip in clips if clip.origin == "source-grounded" for url in clip.sources}),
        "unique_english": len({clip.english for clip in clips}),
        "unique_graphs_ignoring_names_and_values": len({clip.semantic_key() for clip in clips}),
        "structural_families": len({clip.structure_key() for clip in clips}),
        "used_predicates": len({fact.predicate for clip in clips for fact in clip.facts}),
        "fact_modes": dict(sorted(Counter(fact.mode for clip in clips for fact in clip.facts).items())),
        "fact_polarities": dict(sorted(Counter(fact.polarity for clip in clips for fact in clip.facts).items())),
    }


@lru_cache(maxsize=1)
def build_corpus() -> tuple[Clip, ...]:
    from .factual_scenes import factual_clips

    output = list(legacy_clips() + factual_clips())
    seen_text = {clip.english for clip in output}
    seen_graph = {clip.semantic_key() for clip in output}
    for clip in generate_synthetic():
        if clip.english in seen_text or clip.semantic_key() in seen_graph:
            continue
        output.append(clip)
        seen_text.add(clip.english)
        seen_graph.add(clip.semantic_key())
        if len(output) == TOTAL_CLIPS:
            break
    if len(output) != TOTAL_CLIPS:
        raise ValueError(f"Corpus has {len(output)} clips, expected {TOTAL_CLIPS}")
    if len({clip.tag for clip in output}) != TOTAL_CLIPS:
        raise ValueError("Corpus clip tags must be unique")
    return tuple(output)


def main() -> None:
    import argparse
    from .catalog import describe

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate AI/nature_lan/grammar-rules.text")
    args = parser.parse_args()
    clips = build_corpus()
    for clip in clips:
        validate(clip.english, clip.proposal())
    if args.write:
        path = Path(__file__).resolve().parent.parent / "AI/nature_lan/grammar-rules.text"
        path.write_text(describe(), encoding="utf-8")
    print(json.dumps(corpus_metrics(clips), indent=2))


if __name__ == "__main__":
    main()
