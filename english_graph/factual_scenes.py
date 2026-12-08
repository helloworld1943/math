"""Original short factual projections verified against indexed public source results."""

from .corpus import Clip, Scene, term


NASA_WEBB = "https://science.nasa.gov/missions/webb/nasas-webb-telescope-launches-to-see-first-galaxies-distant-worlds/"
NASA_WEBB_LAUNCH = "https://science.nasa.gov/mission/webb/launch/"
NASA_MARS = "https://www.jpl.nasa.gov/news/touchdown-nasas-mars-perseverance-rover-safely-lands-on-red-planet/"
NASA_JEZERO = "https://science.nasa.gov/resource/perseverances-landing-spot-in-jezero-crater/"
NASA_FLIGHT = "https://www.nasa.gov/news-release/nasas-ingenuity-mars-helicopter-succeeds-in-historic-first-flight/"
NASA_INGENUITY = "https://science.nasa.gov/mission/mars-2020-perseverance/ingenuity-mars-helicopter/"
NASA_ARTEMIS = "https://www.nasa.gov/mission/artemis-i/"
NASA_BENNU = "https://science.nasa.gov/mission/osiris-rex/"
NASA_BENNU_FAQ = "https://science.nasa.gov/mission/osiris-rex/osiris-rex-faq/"
NOAA_TURTLES = "https://www.noaa.gov/education/resource-collections/marine-life/sea-turtles"
NOAA_TURTLES_2 = "https://www.fisheries.noaa.gov/sea-turtles"
NOAA_DOLPHINS = "https://www.fisheries.noaa.gov/species/common-bottlenose-dolphin/resources"
NOAA_WHALES = "https://www.fisheries.noaa.gov/species/humpback-whale"
NOAA_WHALES_2 = "https://www.fisheries.noaa.gov/species/humpback-whale/science"
NPS_MAMMALS = "https://home.nps.gov/yell/learn/nature/mammals.htm"
NPS_WILDLIFE = "https://www.nps.gov/yell/learn/kidsyouth/wildlife.htm"
NPS_CANYON = "https://www.nps.gov/grca/learn/nature/geologicformations.htm"
NPS_GEOLOGY = "https://home.nps.gov/grca/learn/nature/grca-geology.htm"
NPS_MONARCHS = "https://www.nps.gov/grca/learn/nature/milkweed-and-monarchs.htm"
LOC_FACTS = "https://www.loc.gov/about/fascinating-facts"
LOC_BOOKS = "https://www.loc.gov/exhibits/jefferson/jefflib.html?loclr=blogklu"
SMITHSONIAN = "https://www.si.edu/"
SMITHSONIAN_MUSEUMS = "https://www.si.edu/Museums"
BRITISH_MUSEUM = "https://islamicworld.britishmuseum.org/collection-history/"
RAILWAY = "https://www.railwaymuseum.org.uk/what-was-on/mallard-75"
USDA = "https://fns-prod.azureedge.us/sites/default/files/resource-files/tn-fmhl-6-info-text-1.pdf"


def named(scene: Scene, label: str, kind: str, category: str | None = None) -> str:
    subject = scene.entity(label, kind)
    if category is not None:
        scene.fact("Is" + category, subject)
    name = scene.entity(label, "value", value=label)
    scene.fact("IsName", name)
    scene.fact("NameOf", name, subject)
    return subject


def factual_clips() -> tuple[Clip, ...]:
    output = []

    def finish(scene: Scene, key: str, domain: str, text: str, url: str) -> None:
        output.append(scene.finish(f"source-{key}", domain, key, text,
                                   origin="source-grounded", sources=(url,)))

    events = (
        ("webb-launch", "Launching", "launched", "Ariane 5", "2021-12-25", NASA_WEBB),
        ("webb-launch-site", "Launching", "launched", "Ariane 5", None, NASA_WEBB_LAUNCH),
        ("perseverance-landing", "Landing", "landed", "Perseverance", "2021-02-18", NASA_MARS),
        ("perseverance-jezero", "Landing", "landed", "Perseverance", None, NASA_JEZERO),
        ("ingenuity-flight", "Moving", "flew", "Ingenuity", "2021-04-19", NASA_FLIGHT),
        ("ingenuity-last-flight", "Moving", "flew", "Ingenuity", "2024-01-18", NASA_INGENUITY),
        ("artemis-launch", "Launching", "launched", "SLS", "2022-11-16", NASA_ARTEMIS),
        ("artemis-return", "Landing", "landed", "Orion", "2022-12-11", NASA_ARTEMIS),
        ("bennu-collection", "Collecting", "collected", "OSIRIS-REx", "2020-10-20", NASA_BENNU),
        ("bennu-return", "Landing", "landed", "OSIRIS-REx sample capsule", "2023-09-24", NASA_BENNU),
        ("bennu-cruise", "Traveling", "began traveling", "OSIRIS-REx", "2021-05-10", NASA_BENNU_FAQ),
        ("sample-transport", "Traveling", "traveled", "aircraft", "2023-09-25", NASA_BENNU_FAQ),
        ("mallard-run", "Moving", "moved", "Mallard", "1938-07-03", RAILWAY),
    )
    for key, action, verb, label, date, url in events:
        scene = Scene()
        event = scene.event(action, verb)
        if label == "aircraft":
            vehicle = scene.entity(label, "object")
            scene.fact("IsVehicle", vehicle)
        else:
            vehicle = named(scene, label, "object", "Vehicle")
        scene.fact("Agent", event, vehicle)
        text = f"{label} {verb}"
        if key == "webb-launch-site":
            place = named(scene, "French Guiana", "place")
            scene.fact("Source", event, place)
            text += " from French Guiana"
        elif key == "perseverance-jezero":
            place = named(scene, "Jezero Crater", "place")
            scene.fact("Destination", event, place)
            text += " at Jezero Crater"
        elif key == "bennu-collection":
            rock = scene.noun(term("Rock"))
            place = named(scene, "Bennu", "object")
            scene.fact("Theme", event, rock)
            scene.fact("Source", event, place)
            text += " rock from Bennu"
        elif key == "sample-transport":
            place = named(scene, "Houston", "place", "City")
            scene.fact("Destination", event, place)
            text += " to Houston"
        if date is not None:
            time = scene.entity(date, "value", value=date)
            scene.fact("IsDate", time)
            scene.fact("EventTime", event, time)
            text += f" on {date}"
        finish(scene, key, "science" if url != RAILWAY else "history", text + ".", url)

    locations = (
        ("sea-turtle-ocean", "Turtle", "Sea turtles", "Ocean", "the ocean", NOAA_TURTLES),
        ("turtle-nesting", "Turtle", "Adult female sea turtles", "Beach", "nesting beaches", NOAA_TURTLES_2),
        ("dolphin-sea", "Dolphin", "Bottlenose dolphins", "Sea", "the sea", NOAA_DOLPHINS),
        ("whale-ocean", "Whale", "Humpback whales", "Ocean", "the ocean", NOAA_WHALES),
        ("whale-coast", "Whale", "Humpback whales", "Coast", "the coast", NOAA_WHALES_2),
        ("yellowstone-bear", "Bear", "Bears", "Park", "Yellowstone National Park", NPS_MAMMALS),
        ("yellowstone-wolf", "Wolf", "Wolves", "Park", "Yellowstone National Park", NPS_WILDLIFE),
        ("yellowstone-deer", "Deer", "Deer", "Park", "Yellowstone National Park", NPS_MAMMALS),
        ("yellowstone-sheep", "Sheep", "Bighorn sheep", "Park", "Yellowstone National Park", NPS_MAMMALS),
        ("yellowstone-goat", "Goat", "Mountain goats", "Park", "Yellowstone National Park", NPS_MAMMALS),
        ("monarch-meadow", "Insect", "Monarch butterflies", "Meadow", "meadows", NPS_MONARCHS),
        ("monarch-field", "Insect", "Monarch butterflies", "Field", "grasslands", NPS_MONARCHS),
    )
    for key, category, label, place_category, place_label, url in locations:
        scene = Scene()
        animal = scene.entity(label, "animal")
        scene.fact("Is" + category, animal)
        place = scene.entity(place_label, "place")
        scene.fact("Is" + place_category, place)
        text = (f"{label} migrate to {place_label}." if key == "turtle-nesting"
                else f"{label} live in {place_label}.")
        if key == "turtle-nesting":
            event = scene.event("Traveling", "migrate")
            scene.fact("Agent", event, animal)
            scene.fact("Destination", event, place)
        else:
            scene.fact("LivesIn", animal, place)
        finish(scene, key, "nature", text, url)

    for key, category, label, parent, url in (
        ("turtle-reptile", "Turtle", "Sea turtles", "Reptile", NOAA_TURTLES),
        ("whale-mammal", "Whale", "Humpback whales", "Mammal", NOAA_WHALES),
        ("dolphin-mammal", "Dolphin", "Bottlenose dolphins", "Mammal", NOAA_DOLPHINS),
        ("monarch-insect", "Insect", "Monarch butterflies", "Animal", NPS_MONARCHS),
    ):
        scene = Scene()
        animal = scene.entity(label, "animal")
        scene.fact("Is" + category, animal)
        scene.fact("Is" + parent, animal)
        finish(scene, key, "nature", f"{label} are {parent.lower()}s.", url)

    for key, place_label, url in (
        ("canyon-rock", "Grand Canyon", NPS_CANYON),
        ("canyon-geology", "Grand Canyon region", NPS_GEOLOGY),
    ):
        scene = Scene()
        rock = scene.noun(term("Rock"))
        place = named(scene, place_label, "place")
        scene.fact("LocatedIn", rock, place)
        finish(scene, key, "nature", f"Rock is found in the {place_label}.", url)

    for key, subject_label, category, place_label, url in (
        ("smithsonian-dc", "Smithsonian museums", "Museum", "Washington, D.C.", SMITHSONIAN),
        ("smithsonian-ny", "Smithsonian museums", "Museum", "New York City", SMITHSONIAN_MUSEUMS),
    ):
        scene = Scene()
        museum = named(scene, subject_label, "place", category)
        city = named(scene, place_label, "place", "City")
        scene.fact("LocatedIn", museum, city)
        finish(scene, key, "culture", f"Some {subject_label} are in {place_label}.", url)

    for key, subject_label, category, object_label, url in (
        ("loc-books", "Library of Congress", "Library", "books", LOC_FACTS),
        ("jefferson-books", "Thomas Jefferson", "Person", "books", LOC_BOOKS),
        ("museum-collection", "British Museum", "Museum", "objects", BRITISH_MUSEUM),
        ("sloane-collection", "Hans Sloane", "Doctor", "objects", BRITISH_MUSEUM),
    ):
        scene = Scene()
        owner = named(scene, subject_label, "person" if category in ("Person", "Doctor") else "place", category)
        item = scene.entity(object_label, "object")
        if object_label == "books":
            scene.fact("IsBook", item)
        scene.fact("Has", owner, item)
        text = f"{subject_label} {'had' if key in ('sloane-collection', 'jefferson-books') else 'has'} {object_label}."
        finish(scene, key, "history", text, url)

    for category in ("Fruit", "Vegetable", "Milk", "Rice", "Cheese", "Bread"):
        scene = Scene()
        item = scene.noun(term(category))
        scene.fact("IsFood", item)
        finish(scene, f"food-{category.lower()}", "food", f"{term(category).noun.capitalize()} is food.", USDA)
    return tuple(output)
