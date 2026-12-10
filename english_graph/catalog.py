"""Declarative relation vocabulary; semantic classifications remain AI proposals."""

from dataclasses import asdict, dataclass


KINDS = ("word", "person", "animal", "place", "organization", "object", "event", "concept", "value")
LITERAL_REQUIREMENTS = {
    "Req_IsNumber": "Finite JSON number (not Boolean); X display accepts canonical signed numerals.",
    "Req_IsName": "Nonblank name text of at most 120 characters.",
    "Req_IsCountry": "Nonblank country-name text of at most 120 characters; registry validity is not checked.",
    "Req_IsCity": "Nonblank city-name text of at most 120 characters; registry validity is not checked.",
    "Req_IsDate": "Valid calendar date in YYYY-MM-DD format, years 0001-9999.",
    "Req_IsTime": "Clock time in HH:MM format, 00:00-23:59; no implicit timezone.",
}


@dataclass(frozen=True)
class Requirement:
    name: str
    group: str
    inputs: tuple[str, ...]
    kinds: tuple[tuple[str, ...], ...]
    meaning: str


# Each line is a distinct documented relation, not an executable semantic test.
UNARY = {
    "Word grammar": """
IsNoun|A word used as a noun.
IsVerb|A word used as a verb.
IsAdjective|A word used as an adjective.
IsAdverb|A word used as an adverb.
IsPronoun|A word used as a pronoun.
IsDeterminer|A word used as a determiner.
IsPreposition|A word used as a preposition.
IsConjunction|A word used as a conjunction.
IsInterjection|A word used as an interjection.
IsProperNoun|A word used as a proper noun.
IsCommonNoun|A word used as a common noun.
IsSingular|A word has singular grammatical number in this use.
IsPlural|A word has plural grammatical number in this use.
IsPastTense|A verb word is used in the past tense.
IsPresentTense|A verb word is used in the present tense.
""",
    "Names and values": """
IsPersonName|A mention names a person.
IsCountryName|A mention names a country.
IsCityName|A mention names a city.
IsRegionName|A mention names a geographic region.
IsOrganizationName|A mention names an organization.
IsCompanyName|A mention names a company.
IsLanguageName|A mention names a language.
IsDate|A mention expresses a calendar date.
IsTime|A mention expresses a time of day.
IsNumber|A mention expresses a number.
IsQuantity|A mention expresses a measured quantity.
IsMoney|A mention expresses a monetary amount.
IsPercentage|A mention expresses a percentage.
IsEmailAddress|A mention expresses an email address.
IsWebAddress|A mention expresses a web address.
""",
    "Animals": """
IsAnimal|An entity is described as an animal.
IsMammal|An entity is described as a mammal.
IsBird|An entity is described as a bird.
IsFish|An entity is described as a fish.
IsReptile|An entity is described as a reptile.
IsAmphibian|An entity is described as an amphibian.
IsInsect|An entity is described as an insect.
IsDog|An entity is described as a dog.
IsCat|An entity is described as a cat.
IsHorse|An entity is described as a horse.
IsCow|An entity is described as a cow.
IsSheep|An entity is described as a sheep.
IsWildAnimal|An entity is described as a wild animal.
IsDomesticAnimal|An entity is described as a domestic animal.
IsPet|An entity is described as a pet.
""",
    "Objects and places": """
IsFood|An entity is described as food.
IsDrink|An entity is described as a drink.
IsFruit|An entity is described as fruit in the culinary food sense, not merely a botanical fruit.
IsVegetable|An entity is described as a vegetable in the culinary food sense.
IsPlant|An entity is described as a plant.
IsTree|An entity is described as a tree.
IsFlower|An entity is described as a flower.
IsVehicle|An entity is described as a vehicle.
IsBook|An entity is described as a book.
IsTool|An entity is described as a tool.
IsClothing|An entity is described as clothing.
IsBuilding|An entity is described as a building.
IsSchool|An entity is described as a school.
IsHospital|An entity is described as a hospital.
IsRiver|An entity is described as a river.
""",
    "Event classes": """
IsEvent|An entity describes an event.
IsGiving|An event describes giving.
IsReceiving|An event describes receiving.
IsReading|An event describes reading.
IsWriting|An event describes writing.
IsSpeaking|An event describes speaking.
IsThinking|An event describes thinking.
IsKnowing|An event describes knowing.
IsMoving|An event describes movement.
IsTraveling|An event describes travel.
IsBuying|An event describes buying.
IsSelling|An event describes selling.
IsEating|An event describes eating.
IsWorking|An event describes working.
IsLiving|An event describes residing somewhere.
""",
}

BINARY = {
    "Event participants": """
Agent|event,agent|The second entity is the actor of the first event, not necessarily its grammatical subject.
Patient|event,patient|An event acts on this patient.
Theme|event,theme|An event involves this moved or described theme.
Recipient|event,recipient|An event has this recipient.
Beneficiary|event,beneficiary|An event benefits this entity.
Instrument|event,instrument|An event uses this instrument.
Source|event,source|An event starts from this source.
Destination|event,destination|An event has this destination.
EventLocation|event,place|An event occurs at this place.
EventTime|event,time|An event occurs at this time.
EventManner|event,manner|An event happens in this manner.
EventPurpose|event,purpose|An event has this stated purpose.
EventCause|event,cause|An event has this stated cause.
EventResult|event,result|An event has this stated result.
EventTopic|event,topic|An event concerns this topic.
""",
    "Spatial and descriptive": """
LocatedIn|entity,place|An entity is stated to be located in a place.
LivesIn|entity,place|An entity is stated to reside in a place.
PartOf|part,whole|The first entity is stated to be part of the second.
Contains|container,contained|The first entity contains the second.
Inside|entity,container|The first entity is inside the second.
Outside|entity,reference|The first entity is outside the second.
Near|entity,reference|The first entity is near the second.
Above|entity,reference|The first entity is above the second.
Below|entity,reference|The first entity is below the second.
LeftOf|entity,reference|The first entity is to the left of the second.
RightOf|entity,reference|The first entity is to the right of the second.
BetweenAnchor|entity,anchor|An entity described as between things has this anchor; one fact per anchor.
HasColor|entity,color|An entity has this stated color.
HasSize|entity,size|An entity has this stated size.
HasShape|entity,shape|An entity has this stated shape.
""",
    "Time and comparison": """
Before|earlier,later|The first event or time precedes the second.
After|later,earlier|The first event or time follows the second.
During|event,interval|An event occurs during this interval.
StartsAt|event,time|An event starts at this time.
EndsAt|event,time|An event ends at this time.
HasDuration|event,duration|An event has this stated duration.
Overlaps|first,second|Two events or intervals overlap in time.
SameTimeAs|first,second|Two events or times are stated to coincide.
EarlierThan|first,second|The first item is temporally earlier than the second.
LaterThan|first,second|The first item is temporally later than the second.
GreaterThan|first,second|The first stated quantity is greater than the second.
LessThan|first,second|The first stated quantity is less than the second.
EqualTo|first,second|The first entity or value is stated to equal the second.
DifferentFrom|first,second|The first entity or value is stated to differ from the second.
HasFrequency|event,frequency|An event has this stated repetition frequency.
""",
    "Social and possession": """
Owns|owner,owned|An entity is stated to own another.
Has|entity,associated|An entity is stated to have another; does not necessarily mean ownership.
ParentOf|parent,child|The first entity is stated to be a parent of the second.
ChildOf|child,parent|The first entity is stated to be a child of the second.
SiblingOf|first,second|Two entities are stated to be siblings.
SpouseOf|first,second|Two entities are stated to be spouses.
FriendOf|first,second|Two entities are stated to be friends.
WorksFor|worker,organization|An entity works for this organization.
MemberOf|member,group|An entity is a member of this group.
Leads|leader,group|An entity leads this group.
Teaches|teacher,learner|An entity teaches another.
Knows|knower,known|An entity is stated to know another.
Likes|entity,liked|An entity is stated to like another.
Dislikes|entity,disliked|An entity is stated to dislike another.
Helps|helper,helped|An entity is stated to help another.
""",
    "Language and discourse": """
RefersTo|mention,referent|A word mention is interpreted as referring to this entity.
SubjectOf|word,event|A word functions as the grammatical subject of this event.
ObjectOf|word,event|A word functions as the grammatical object of this event.
Modifies|modifier,modified|The first word modifies the second word.
Determines|determiner,noun|The first word is the determiner in a noun phrase headed by the second word.
HasAttribute|entity,attribute|An entity has this stated attribute.
InstanceOf|entity,concept|An entity is described as an instance of this concept.
SameEntityAs|first,second|Two mentions denote the same entity; do not merge without this evidence.
Says|speaker,content|A speaker is attributed this content; content is not automatically true.
Believes|believer,content|An entity is attributed this belief; content is not automatically true.
Asks|asker,content|An entity asks this question or requests this content.
Supports|evidence,claim|The first item is presented as supporting the second.
Contradicts|first,second|The text presents the first item as contradicting the second.
Causes|cause,effect|The text states a causal relationship, not mere co-occurrence.
ConditionFor|condition,consequence|The first item is a stated condition for the second.
""",
}


NOUN_CATEGORIES = {
    "More animals": (("animal",), """
IsBear|An entity is described as a bear.
IsWolf|An entity is described as a wolf.
IsFox|An entity is described as a fox.
IsLion|An entity is described as a lion.
IsRabbit|An entity is described as a rabbit.
IsDuck|An entity is described as a duck.
IsChicken|An entity is described as a chicken.
IsDeer|An entity is described as a deer.
"""),
    "People and roles": (("person",), """
IsPerson|An entity is described as a person.
IsChild|An entity is described as a child.
IsShepherd|An entity is described as a shepherd.
IsTeacher|An entity is described as a teacher.
IsDoctor|An entity is described as a doctor.
IsFarmer|An entity is described as a farmer.
"""),
    "More places": (("place",), """
IsHouse|An entity is described as a house.
IsVillage|An entity is described as a village.
IsForest|An entity is described as a forest.
IsHill|An entity is described as a hill.
IsFarm|An entity is described as a farm.
"""),
    "Groups": (("animal", "person", "organization", "concept"), """
IsFlock|An entity is described as a flock; its species is not inferred.
IsHerd|An entity is described as a herd; its species is not inferred.
IsCrowd|An entity is described as a crowd; individual members are not inferred.
IsTeam|An entity is described as a team; individual members are not inferred.
"""),
    "More objects": (("object",), """
IsChair|An entity is described as a chair.
IsTable|An entity is described as a table.
IsPhone|An entity is described as a phone.
IsComputer|An entity is described as a computer.
"""),
    "Noun concepts": (("concept",), """
IsWarning|An entity describes warning content, not proof that its claim is true.
IsLesson|An entity describes a lesson, without inventing its content.
IsPromise|An entity describes a promise, not proof that it was fulfilled.
"""),
}


COMMON_NOUNS = {
    "Animal species": (("animal",), """
Tiger Elephant Giraffe Zebra Monkey Gorilla Chimpanzee Panda Koala Kangaroo
Mouse Rat Squirrel Hedgehog Bat Goat Pig Donkey Camel Buffalo
Goose Turkey Eagle Owl Parrot Penguin Shark Dolphin Whale Turtle
"""),
    "People and occupations": (("person",), """
Adult Baby Teenager Student Nurse Dentist Engineer Scientist Artist Musician
Writer Actor Driver Pilot Sailor Fisherman Baker Chef Waiter Carpenter
Plumber Electrician Mechanic Soldier PoliceOfficer Firefighter Judge Lawyer Athlete Journalist
"""),
    "Food and drinks": (("object",), """
Bread Rice Pasta Noodle Soup Salad Sandwich Pizza Cake Cookie
Cheese Egg Meat Beef Pork FishMeat ChickenMeat Potato Tomato Carrot
Apple Banana OrangeFruit Grape Lemon Milk WaterDrink Tea Coffee Juice
"""),
    "Everyday objects and tools": (("object",), """
Bed Sofa Desk Cup Plate Bowl Spoon Fork Knife Bottle
Box Bag Key Lock Door Window Lamp Clock Watch Camera
Pen Pencil Paper Notebook Toy Ball Rope Hammer Screwdriver Scissors
"""),
    "Places and buildings": (("place",), """
Apartment Office Shop Market Restaurant Cafe Library Museum Church Temple
Mosque Castle Palace Factory Warehouse Station Airport Port Bridge Road
Street Park Garden Playground Beach Zoo Stadium Hotel Bank PostOffice
"""),
    "Nature and geography": (("place", "object", "concept"), """
Mountain Valley Lake Ocean Sea Island Desert Field Meadow Cave
Cliff Coast Stream Waterfall Pond Rock Stone Sand Soil Snow
Rain Cloud Wind Sun Moon
"""),
    "Body parts": (("object",), """
Head Face Eye Ear Nose Mouth Tooth Tongue Neck Shoulder
Arm Elbow Wrist Hand Finger Chest Back Waist Leg Knee
Ankle Foot Toe Heart Lung
"""),
}


CLIP_ACTIONS = """
Observing|An event describes observing an entity.
Measuring|An event describes measuring an entity.
Finding|An event describes finding an entity.
Constructing|An event describes building an entity.
Repairing|An event describes repairing an entity.
Cooking|An event describes cooking food.
Teaching|An event describes teaching.
Helping|An event describes helping an entity.
Playing|An event describes playing.
Visiting|An event describes visiting a place.
Waiting|An event describes waiting.
Planning|An event describes planning an activity.
Using|An event describes using an entity.
Opening|An event describes opening an entity.
Closing|An event describes closing an entity.
Collecting|An event describes collecting an entity.
Launching|An event describes launching a vehicle.
Landing|An event describes a vehicle landing.
Winning|An event describes winning a competition or award.
Producing|An event describes producing an entity.
"""


def common_noun_requirements():
    rows = []
    for group, (kinds, words) in COMMON_NOUNS.items():
        for word in words.split():
            phrase = {
                "FishMeat": "fish as food", "ChickenMeat": "chicken as food",
                "OrangeFruit": "an orange fruit", "WaterDrink": "water as a drink", "Egg": "an egg as food",
            }.get(word)
            if phrase is None:
                label = "".join((" " + char.lower()) if char.isupper() else char for char in word).strip()
                article = "an" if label[0] in "aeiou" else "a"
                phrase = label if word in {
                    "Bread", "Rice", "Pasta", "Soup", "Cheese", "Meat", "Beef", "Pork",
                    "Milk", "Tea", "Coffee", "Juice", "Paper", "Sand", "Soil", "Snow", "Rain", "Wind",
                } else f"{article} {label}"
            rows.append(Requirement("Req_Is" + word, group, ("entity",), (kinds,),
                                    f"An entity is described as {phrase}."))
    if len(rows) != 200:
        raise ValueError("The common-noun batch must contain exactly 200 categories")
    return tuple(rows)


def _requirements() -> tuple[Requirement, ...]:
    rows = []
    for group, text in UNARY.items():
        for line in text.strip().splitlines():
            name, meaning = line.split("|")
            kinds = ("word",) if group == "Word grammar" else ("animal",) if group == "Animals" else (
                ("event",) if group == "Event classes" else KINDS)
            rows.append(Requirement("Req_" + name, group, ("entity",), (kinds,), meaning))
    for group, text in BINARY.items():
        for line in text.strip().splitlines():
            name, inputs, meaning = line.split("|")
            kinds = (("event",), KINDS) if group == "Event participants" else (
                (("word",), KINDS) if name in ("RefersTo", "SubjectOf", "ObjectOf") else
                (("word",), ("word",)) if name in ("Modifies", "Determines") else (KINDS, KINDS))
            rows.append(Requirement("Req_" + name, group, tuple(inputs.split(",")), kinds, meaning))
    if len(rows) != 150 or len({row.name for row in rows}) != 150:
        raise ValueError("The English vocabulary must contain exactly 150 distinct requirements")
    for name, meaning in (
        ("Req_IsName", "An entity is designated as a name; permits name text, not arbitrary descriptions."),
        ("Req_IsCountry", "An entity is designated as a country; permits country-name text."),
        ("Req_IsCity", "An entity is designated as a city; permits city-name text."),
    ):
        rows.append(Requirement(name, "Literal designations", ("entity",), (KINDS,), meaning))
    for group, (kinds, text) in NOUN_CATEGORIES.items():
        for line in text.strip().splitlines():
            name, meaning = line.split("|")
            rows.append(Requirement("Req_" + name, group, ("entity",), (kinds,), meaning))
    rows.extend(common_noun_requirements())
    if len(rows) != 383 or len({row.name for row in rows}) != len(rows):
        raise ValueError("Expected 383 unique requirements after noun-category extension")
    for line in CLIP_ACTIONS.strip().splitlines():
        name, meaning = line.split("|")
        rows.append(Requirement("Req_Is" + name, "Reusable actions", ("entity",), (("event",),), meaning))
    rows.append(Requirement("Req_NameOf", "Naming", ("name", "referent"), (KINDS, KINDS),
                            "The first entity is a name used for the second entity."))
    if len(rows) != 404 or len({row.name for row in rows}) != len(rows):
        raise ValueError("Expected 404 unique requirements after reusable action and naming extension")
    return tuple(rows)


REQUIREMENTS = _requirements()
BY_NAME = {row.name: row for row in REQUIREMENTS}


def export():
    return [{**asdict(row), "permittedLiteral": LITERAL_REQUIREMENTS.get(row.name)} for row in REQUIREMENTS]


CLASSIFICATION_IMPLICATIONS = (
    ("Verb", "PastTense PresentTense"),
    ("Mammal", """
        Dog Cat Horse Cow Sheep Bear Wolf Fox Lion Rabbit Deer
        Tiger Elephant Giraffe Zebra Monkey Gorilla Chimpanzee Panda Koala Kangaroo
        Mouse Rat Squirrel Hedgehog Bat Goat Pig Donkey Camel Buffalo Dolphin Whale
    """),
    ("Bird", "Duck Chicken Goose Turkey Eagle Owl Parrot Penguin"),
    ("Fish", "Shark"),
    ("Reptile", "Turtle"),
    ("Animal", "Mammal Bird Fish Reptile Amphibian Insect WildAnimal DomesticAnimal Cat Dog Sheep"),
    ("Person", """
        Child Shepherd Teacher Doctor Farmer Adult Baby Teenager Student Nurse Dentist
        Engineer Scientist Artist Musician Writer Actor Driver Pilot Sailor Fisherman
        Baker Chef Waiter Carpenter Plumber Electrician Mechanic Soldier PoliceOfficer
        Firefighter Judge Lawyer Athlete Journalist
    """),
    ("Plant", "Tree"),
    ("Fruit", "Apple Banana OrangeFruit Grape Lemon"),
    ("Vegetable", "Potato Carrot"),
    ("Meat", "Beef Pork FishMeat ChickenMeat"),
    ("Food", """
        Fruit Vegetable Meat Bread Rice Pasta Noodle Soup Salad Sandwich Pizza Cake Cookie Cheese Egg
    """),
    ("Drink", "Milk WaterDrink Tea Coffee Juice"),
    ("Tool", "Hammer Screwdriver Scissors"),
    ("Building", "House Castle Warehouse"),
    ("Moving", "Traveling"),
    ("Event", "Giving Receiving Reading Writing Speaking Thinking Knowing Moving Buying Selling Eating Working Living"),
    ("Event", " ".join(line.split("|")[0] for line in CLIP_ACTIONS.strip().splitlines())),
    ("OrganizationName", "CompanyName"),
)


SCENE_CLIPS = (
    """[
    node x1;
    node x2;
    Req_IsSheep(x1);
    Req_IsFarm(x2);
    Req_LocatedIn(x1, x2);
    Req_IsMammal(x1) <- Req_IsSheep(x1);
    Req_IsAnimal(x1) <- Req_IsMammal(x1);

    // 'sheep-on-the-farm'
    // A sheep is on the farm: x1 is the sheep and x2 is the farm.
]""",
    """[
    node x1;
    Req_IsApple(x1);
    Req_IsFruit(x1) <- Req_IsApple(x1);
    Req_IsFood(x1) <- Req_IsFruit(x1);

    // 'apple-snack'
    // An apple: x1 is the apple, not the word.
]""",
    """[
    node x1;
    node x2;
    Req_Determines(x1, x2);
    Req_IsDeterminer(x1) <- Req_Determines(x1, x2);
    Req_IsNoun(x2) <- Req_Determines(x1, x2);

    // 'the-apple-phrase'
    // In "the apple", x1 is the word "the" and x2 is the word "apple".
]""",
    """[
    node x1;
    node x2;
    node x3;
    Req_IsReading(x1);
    Req_Agent(x1, x2);
    Req_IsStudent(x2);
    Req_Theme(x1, x3);
    Req_IsBook(x3);
    Req_IsEvent(x1) <- Req_IsReading(x1);
    Req_IsPerson(x2) <- Req_IsStudent(x2);

    // 'student-reading'
    // A student reads a book: x1 is the event, x2 the student, x3 the book.
]""",
    """[
    node x1;
    node x2;
    node x3;
    node x4;
    Req_IsGiving(x1);
    Req_Agent(x1, x2);
    Req_IsPerson(x2);
    Req_Theme(x1, x3);
    Req_IsApple(x3);
    Req_Recipient(x1, x4);
    Req_IsChild(x4);
    Req_IsEvent(x1) <- Req_IsGiving(x1);
    Req_IsPerson(x4) <- Req_IsChild(x4);

    // 'giving-an-apple'
    // A person gives an apple to a child: x1 event, x2 giver, x3 apple, x4 child.
]""",
    """[
    node x1;
    node x2;
    node x3;
    Req_IsTraveling(x1);
    Req_Agent(x1, x2);
    Req_IsPerson(x2);
    Req_Destination(x1, x3);
    Req_IsSchool(x3);
    Req_IsMoving(x1) <- Req_IsTraveling(x1);
    Req_IsEvent(x1) <- Req_IsMoving(x1);

    // 'traveling-to-school'
    // A person travels to a school: x1 is the journey, x2 the person, x3 the school.
]""",
    """[
    node x1;
    node x2;
    Req_IsPerson(x1);
    Req_Owns(x1, x2);
    Req_IsDog(x2);
    Req_Has(x1, x2) <- Req_Owns(x1, x2);
    Req_IsMammal(x2) <- Req_IsDog(x2);

    // 'owning-a-dog'
    // A person owns a dog: x1 is the owner and x2 the dog; pet status is not inferred.
]""",
    """[
    node x1;
    node x2;
    Req_IsBook(x1);
    Req_IsBag(x2);
    Req_Inside(x1, x2);
    Req_Contains(x2, x1) <- Req_Inside(x1, x2);

    // 'book-in-a-bag'
    // A book is inside a bag: x1 is the book and x2 the bag.
]""",
    """[
    node x1;
    node x2;
    Req_IsReading(x1);
    Req_IsEating(x2);
    Req_Before(x1, x2);
    Req_After(x2, x1) <- Req_Before(x1, x2);
    Req_IsEvent(x1) <- Req_IsReading(x1);
    Req_IsEvent(x2) <- Req_IsEating(x2);

    // 'reading-before-eating'
    // A reading event precedes an eating event; no causal link is implied.
]""",
    """[
    node x1;
    node x2;
    Req_IsPerson(x1);
    Req_IsChild(x2);
    Req_ParentOf(x1, x2);
    Req_ChildOf(x2, x1) <- Req_ParentOf(x1, x2);
    Req_IsPerson(x2) <- Req_IsChild(x2);

    // 'parent-and-child'
    // x1 is a person who is a parent of the child x2.
]""",
)


def implication_rules() -> tuple[str, ...]:
    return (
        "Req_IsDeterminer(x) <- Req_Determines(x, y)",
        *(
            f"Req_Is{category}(x) <- Req_Is{specific}(x)"
            for category, specifics in CLASSIFICATION_IMPLICATIONS
            for specific in specifics.split()
        ),
        *(
            f"Req_IsEvent(e) <- {row.name}(e, x)"
            for row in REQUIREMENTS if row.group == "Event participants"
        ),
        "Req_Contains(y, x) <- Req_Inside(x, y)",
        "Req_Below(y, x) <- Req_Above(x, y)",
        "Req_RightOf(y, x) <- Req_LeftOf(x, y)",
        "Req_After(b, a) <- Req_Before(a, b)",
        "Req_EarlierThan(a, b) <- Req_Before(a, b)",
        "Req_LaterThan(a, b) <- Req_After(a, b)",
        "Req_LessThan(y, x) <- Req_GreaterThan(x, y)",
        "Req_ChildOf(y, x) <- Req_ParentOf(x, y)",
        "Req_Has(x, y) <- Req_Owns(x, y)",
        "Req_IsNoun(x) <- Req_IsProperNoun(x)",
        "Req_IsNoun(x) <- Req_IsCommonNoun(x)",
        "Req_IsNoun(x) <- Req_Determines(d, x)",
    )


EXAMPLES_MARKER = "// Examples: 1,500 independent u+ inputs; no compiler decorations."


def context_rule_patterns() -> tuple[str, ...]:
    from .corpus import compiled_rules

    patterns = []
    for head, head_args, body, body_args in compiled_rules():
        variables = dict(zip(body_args, ("x", "y")[:len(body_args)], strict=True))
        conclusion = f"{head}({', '.join(variables[arg] for arg in head_args)})"
        premise = f"{body}({', '.join(variables[arg] for arg in body_args)})"
        patterns.append(f"<! {conclusion}<={premise} !>")
    return tuple(patterns)


def describe_basic_rules() -> str:
    derived_names = dict.fromkeys(rule.split("(", 1)[0] for rule in implication_rules())

    def signature(row: Requirement) -> str:
        args = list(("x", "y")[:len(row.inputs)])
        if row.name in LITERAL_REQUIREMENTS:
            args.append("{v}")
        roles = "; ".join(f"{var}: {role}" for var, role in zip(("x", "y"), row.inputs))
        comment = f"// {row.meaning} Roles: {roles}."
        if row.name in LITERAL_REQUIREMENTS:
            literal_rule = LITERAL_REQUIREMENTS[row.name]
            if row.name == "Req_IsNumber":
                literal_rule = "A quoted finite JSON numeral, decoded as a number, never Boolean."
            comment += " Optional quoted v: " + literal_rule
        return f"{comment}\n{row.name}({', '.join(args)})"

    def commented_patterns() -> tuple[str, ...]:
        from .corpus import compiled_rules

        result = []
        for pattern, (head, head_args, body, body_args) in zip(
            context_rule_patterns(), compiled_rules(), strict=True
        ):
            variables = dict(zip(body_args, ("x", "y")[:len(body_args)], strict=True))
            premise = BY_NAME[body]
            conclusion = BY_NAME[head]
            if len(body_args) == len(head_args) == 1:
                explanation = f"{premise.meaning} Therefore: {conclusion.meaning}"
            else:
                selected = ", ".join(
                    f"{variables[arg]} ({premise.inputs[body_args.index(arg)]})" for arg in head_args
                )
                explanation = (
                    f"{premise.meaning} On the same bound nodes {selected}: {conclusion.meaning}"
                )
            result.extend((f"// {explanation}", pattern))
        return tuple(result)

    return "\n".join((
        "// Predicate signatures: x/y are node parameters; {v} is an optional literal.",
        "// Legacy internal JSON-profile notation, not the current imported-world u+ format.",
        *(signature(row) for row in REQUIREMENTS if row.name not in derived_names),
        "",
        *(signature(BY_NAME[name]) for name in derived_names),
        "",
        "// Simple decoration patterns (compact u+).",
        "// <! B(x)<=A(x) !> uses one implicit existing owner of either context kind.",
        "// Right-side applications bind existing local arguments x/y; no entity is created.",
        "// Context g and the node arguments must be pairwise distinct.",
        "// Premises match without statement-order constraints; unrelated facts may be present.",
        "// The natural-language input adapter selects asserted scopes; quoted claim scopes are not candidates.",
        "// Claim bodies are quoted propositions, not ordinary asserted facts to decorate or promote.",
        "// Add each conclusion once in g; repeat until no new application is added.",
        "\n".join(commented_patterns()),
        "",
    ))


SCENE_PATTERNS_MARKER = "// Connected multi-premise and structural decoration patterns."


def describe_rules() -> str:
    from .scene_patterns import CLAIM_MARKERS, describe_scene_patterns

    markers = "\n".join(f"// {description}\n{name}(x)" for name, description in CLAIM_MARKERS.items())
    return "\n".join((
        describe_basic_rules(),
        "// Claim-envelope vocabulary: natural-language conventions, not new meta-language syntax.",
        markers,
        "// A negative claim denies its one local proposition; it does not negate every child classification.",
        "// Attributed/uncertain/conditional markers record interpretation, not verified truth.",
        "// Multiple claim markers retain both polarity and mode; there is no rule copying claim content outward.",
        "// Claim argument references preserve identity but do not inherit their targets' classifications.",
        "// Reading a claim interprets its local references as proposition arguments, not newly asserted referent facts.",
        "// Example payloads correspond to legacy JSON entity values; the JSON API itself is unchanged.",
        SCENE_PATTERNS_MARKER,
        describe_scene_patterns(),
    ))


def describe() -> str:
    from .corpus import build_corpus
    from AI.worlds import DEFAULT_REGISTRY

    world = DEFAULT_REGISTRY.world("Human")
    return "\n".join((
        "// Human world: import Human; exposes Human_* relations.",
        "// Canonical Relation definitions live in AI/Rel/Human/*.rel, including subfolders.",
        "// This catalogue is a readable concatenation, not another independently loaded world file.",
        "// English JSON admission still uses its existing Req_ API; u+ exports use an explicit adapter.",
        *(f"// World file: {path.name}\n{path.read_text().rstrip()}" for path in world.files),
        "// Rich legacy scene recognizers remain internal JSON-profile specifications, not migrated executable world rules.",
        EXAMPLES_MARKER,
        "",
        "\n\n".join(clip.render() for clip in build_corpus()),
        "",
    ))
