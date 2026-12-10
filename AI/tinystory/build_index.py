"""Build a searchable vocabulary index and lexical evidence, not story-to-graph extraction."""

from __future__ import annotations

import re
from pathlib import Path

from AI.merge.vocabulary import build_corpus


ROOT = Path(__file__).parent
ALIASES = {
    "IsMother": ("mother", "mom", "mommy", "mama"),
    "IsFather": ("father", "dad", "daddy", "papa"),
    "IsGrandmother": ("grandmother", "grandma", "granny"),
    "IsGrandfather": ("grandfather", "grandpa"),
    "IsRabbit": ("rabbit", "rabbits", "bunny", "bunnies"),
    "IsCookie": ("cookie", "cookies", "biscuit", "biscuits"),
    "IsAutumn": ("autumn", "fall"),
    "IsTrousers": ("trousers", "pants"),
    "IsAirplane": ("airplane", "airplanes", "plane", "planes", "aeroplane"),
    "IsLadybug": ("ladybug", "ladybugs", "ladybird", "ladybirds"),
    "IsVet": ("vet", "vets", "veterinarian"),
    "IsFirefighter": ("firefighter", "firefighters", "fireman", "firemen"),
    "IsAfraid": ("afraid", "scared", "frightened", "fearful"),
    "IsBig": ("big", "bigger", "biggest", "large", "larger", "largest"),
    "IsSmall": ("small", "smaller", "smallest", "little"),
    "IsHuge": ("huge", "enormous"),
    "IsCute": ("cute", "adorable"),
    "IsHappy": ("happy", "glad"),
    "IsGray": ("gray", "grey"),
    "Goes": ("go", "goes", "went", "going"),
    "Comes": ("come", "comes", "came", "coming"),
    "Runs": ("run", "runs", "ran", "running"),
    "Sees": ("see", "sees", "saw", "seen", "seeing"),
    "Hears": ("hear", "hears", "heard", "hearing"),
    "Says": ("say", "says", "said", "saying"),
    "Tells": ("tell", "tells", "told", "telling"),
    "Thinks": ("think", "thinks", "thought", "thinking"),
    "KnowsFact": ("know", "knows", "knew", "known"),
    "Finds": ("find", "finds", "found", "finding"),
    "Loses": ("lose", "loses", "lost", "losing"),
    "Gives": ("give", "gives", "gave", "given", "giving", "receive", "received"),
    "Takes": ("take", "takes", "took", "taken", "taking"),
    "Lends": ("lend", "lends", "lent", "lending", "borrow", "borrowed"),
    "Buys": ("buy", "buys", "bought", "buying", "sell", "sold"),
    "Owns": ("own", "owns", "owned", "belong", "belongs"),
    "Before": ("before", "after"),
    "Makes": ("make", "makes", "made", "making", "create", "created"),
    "Eats": ("eat", "eats", "ate", "eaten", "eating"),
    "Drinks": ("drink", "drinks", "drank", "drunk", "drinking"),
    "Sleeps": ("sleep", "sleeps", "slept", "sleeping"),
    "Wakes": ("wake", "wakes", "woke", "woken", "waking"),
    "Falls": ("fall", "falls", "fell", "fallen", "falling"),
    "Flies": ("fly", "flies", "flew", "flown", "flying"),
    "Swims": ("swim", "swims", "swam", "swum", "swimming"),
    "Rides": ("ride", "rides", "rode", "ridden", "riding"),
    "Throws": ("throw", "throws", "threw", "thrown", "throwing"),
    "Catches": ("catch", "catches", "caught", "catching"),
    "Carries": ("carry", "carries", "carried", "carrying"),
    "Builds": ("build", "builds", "built", "building"),
    "Breaks": ("break", "breaks", "broke", "broken", "breaking"),
    "Writes": ("write", "writes", "wrote", "written", "writing"),
    "Reads": ("read", "reads", "reading"),
    "Sings": ("sing", "sings", "sang", "sung", "singing"),
    "FeelsTouch": ("feel", "feels", "felt", "feeling", "touch"),
    "Chooses": ("choose", "chooses", "chose", "chosen", "choosing"),
    "Forgets": ("forget", "forgets", "forgot", "forgotten"),
    "Leaves": ("leave", "leaves", "left", "leaving"),
    "HasResult": ("result", "outcome"),
    "SimilarTo": ("similar", "resembles", "alike"),
    "BiggerThan": ("bigger", "larger", "smaller"),
}
SENSES = {
    "IsChest": "storage chest, not a body part",
    "IsChestBodyPart": "chest as a body part, not a storage container",
    "IsBackBodyPart": "back as a body part, not a direction",
    "IsGlass": "drinking vessel, not the material glass",
    "IsPen": "writing instrument, not an animal enclosure",
    "IsPenEnclosure": "animal enclosure, not a writing instrument",
    "IsOrange": "orange fruit, not the color",
    "IsOrangeColored": "orange color, not the fruit",
    "IsLightweight": "low weight, not brightness",
    "IsSpringSeason": "spring season, not a coil or jumping action",
    "IsTagGame": "tag as a chasing game, not a label",
    "IsBoneFood": "bone considered as food or a chew item, not an anatomical part",
    "IsRoughWithOthers": "rough social behavior, not surface texture",
    "IsRoughTextured": "rough surface texture, not social behavior",
    "IsSweetTasting": "sweet taste, not a kind disposition",
    "IsFree": "unconfined state, not zero price",
    "IsFixed": "repaired state, not immobility",
    "KnowsFact": "knowledge of propositional content, not acquaintance with a person",
    "KnowsPerson": "acquaintance between people, not knowledge of a proposition",
    "Lesson": "narrative moral or lesson content",
    "IsLesson": "an instructional session or assigned learning activity",
    "State": "a scoped state description, not a political territory",
    "Holds": "event of holding an item",
    "HoldsState": "holding as a state over an interval",
}


def terms(local: str, words: dict[str, int]) -> tuple[str, ...]:
    if local in ALIASES:
        return ALIASES[local]
    label = local[2:] if local.startswith("Is") else local
    parts = [part.lower() for part in re.findall(r"[A-Z][a-z]*|[0-9]+", label)]
    candidates = []
    for part in parts:
        candidates.extend((part, part + "s", part + "es", part + "ed", part + "ing"))
        if part.endswith("s"):
            stem = part[:-1]
            candidates.extend((stem, stem + "ed", stem + "ing"))
            if stem.endswith("e"):
                candidates.append(stem[:-1] + "ing")
        if part.endswith("ies"):
            candidates.extend((part[:-3] + "y", part[:-3] + "ied", part[:-3] + "ying"))
        if part.endswith("y"):
            candidates.append(part[:-1] + "ies")
        if part.endswith("e"):
            candidates.append(part[:-1] + "ing")
    return tuple(dict.fromkeys(candidate for candidate in candidates if candidate in words))


def build() -> None:
    build_corpus("tinystory", ROOT, ROOT, terms)


if __name__ == "__main__":
    build()
