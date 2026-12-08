"""Assistant-prepared interpretation of the user's supplied sports article."""

from .model import build


TEXT = """NEWARK, N.J. -- After staying behind in the Bay Area to attend the birth of his second child, San Francisco 49ers quarterback Brock Purdy arrived in New Jersey on Saturday night and will play Sunday against the New York Giants.

The Niners announced at around 7 p.m. that Purdy had rejoined the team in preparation for Sunday's game at MetLife Stadium. Along with that, the team removed his questionable designation, clearing the path for him to start on Sunday afternoon.

San Francisco initially excused Purdy from the team's flight from San Jose to Newark on Friday night because of "personal reasons." Sources told ESPN that Purdy was staying behind because his wife, Jenna, was expected to give birth to the couple's second child at "any time."

On Thursday, Purdy told ESPN that he and Jenna were hoping to have the child either before or after Sunday's game so he could be there for it. As it turned out, he had to stay behind with that in mind.

While the Niners confirmed that Purdy is in New Jersey and no longer questionable, they did not disclose any information about the birth of a child. Purdy boarded a private plane in San Jose and landed in New Jersey just after 6 p.m. ET on Saturday. He then headed to the team hotel in Jersey City.

Now that he's with the team, Purdy is set to start against the Giants after missing last week's game against the Seahawks because of a sprained ankle. Purdy returned to practice Wednesday and was a limited participant that day and Thursday before he was full go in Friday's session.

"I feel good," Purdy said Friday. "Obviously, I love just where I'm at physically and everything and healed up, so I feel good."

Niners coach Kyle Shanahan said Purdy was "good to go" on Friday afternoon before the team later added the questionable tag. Backup quarterback Mac Jones is still questionable because of a right ankle sprain, which meant there was at least a little time when it was uncertain who would play against the Giants on Sunday with third-stringer Kurtis Rourke even emerging as a possibility.

But Shanahan said the Niners were looking forward to welcoming Purdy back into the fold.

"It means a ton," Shanahan said. "Brock is a leader of this building. He's having a hell of a year. He's had a hell of a career here. So, guys love to see him healthy, love to see him out there confident. Doesn't faze them when Mac's out there. They believe in Mac a ton, but you always want your guy back."
"""
ORIGIN = "Assistant-prepared interpretation of your supplied article; not a configured-model API response"
NOTE = ("Article body preserved as plain text. Hyperlink targets, images and Editor's Picks recommendations "
        "are omitted. Only relevant catalog relations are used; no animals or country names are invented. "
        "Future plans, sources, quotations and uncertainty remain marked; the birth is not confirmed.")


def quote(text, occurrence=0):
    start = -1
    for _ in range(occurrence + 1):
        start = TEXT.index(text, start + 1)
    return {"start": start, "end": start + len(text), "quote": text}


def proposal():
    entities, facts = [], []

    def entity(symbol, label, kind, mention):
        entities.append({"id": symbol, "label": label, "kind": kind, "mentions": [quote(mention)]})

    def req(name, *args, evidence, mode="asserted", polarity="positive"):
        facts.append({"predicate": "Req_" + name, "arguments": list(args), "mode": mode,
                      "polarity": polarity, "evidence": quote(evidence)})

    for symbol, label, kind, mention in (
        ("purdy", "Brock Purdy", "person", "Brock Purdy"),
        ("jenna", "Jenna", "person", "Jenna"),
        ("shanahan", "Kyle Shanahan", "person", "Kyle Shanahan"),
        ("jones", "Mac Jones", "person", "Mac Jones"),
        ("rourke", "Kurtis Rourke", "person", "Kurtis Rourke"),
        ("niners", "San Francisco 49ers / Niners", "organization", "San Francisco 49ers"),
        ("giants", "New York Giants", "organization", "New York Giants"),
        ("seahawks", "Seahawks", "organization", "Seahawks"),
        ("espn", "ESPN", "organization", "ESPN"),
        ("sources", "Unnamed sources", "person", "Sources"),
        ("bay_area", "Bay Area", "place", "Bay Area"),
        ("new_jersey", "New Jersey", "place", "New Jersey"),
        ("san_jose", "San Jose", "place", "San Jose"),
        ("newark", "Newark", "place", "Newark"),
        ("jersey_city", "Jersey City", "place", "Jersey City"),
        ("stadium", "MetLife Stadium", "place", "MetLife Stadium"),
        ("hotel", "Team hotel", "place", "team hotel"),
        ("plane", "Private plane", "object", "private plane"),
        ("child", "Couple's second child", "person", "second child"),
        ("quarterback", "Quarterback role", "concept", "quarterback"),
        ("coach", "Coach role", "concept", "coach"),
        ("questionable", "Questionable designation", "concept", "questionable designation"),
        ("good", '"I feel good" claim', "concept", "I feel good"),
        ("good_to_go", '"Good to go" claim', "concept", "good to go"),
        ("personal", "Personal reasons", "concept", "personal reasons"),
        ("purdy_ankle", "Purdy's sprained ankle", "concept", "sprained ankle"),
        ("jones_ankle", "Jones's right ankle sprain", "concept", "right ankle sprain"),
        ("saturday_night", "Saturday night", "value", "Saturday night"),
        ("sunday", "Sunday", "value", "Sunday"),
        ("friday_night", "Friday night", "value", "Friday night"),
        ("thursday", "Thursday", "value", "Thursday"),
        ("wednesday", "Wednesday", "value", "Wednesday"),
        ("friday", "Friday", "value", "Friday"),
        ("seven_pm", "Around 7 p.m.", "value", "around 7 p.m."),
        ("six_pm", "Just after 6 p.m. ET", "value", "just after 6 p.m. ET"),
        ("second", "Second child (ordinal)", "value", "second"),
        ("arrival", "Purdy arrives in New Jersey", "event", "arrived"),
        ("stay", "Purdy stays behind", "event", "staying behind"),
        ("birth", "Expected birth (unconfirmed)", "event", "give birth"),
        ("game", "Sunday game against Giants", "event", "Sunday's game"),
        ("announcement", "Niners announce rejoining", "event", "announced"),
        ("rejoin", "Purdy rejoins the team", "event", "rejoined"),
        ("remove_tag", "Team removes questionable tag", "event", "removed"),
        ("flight", "Team flight San Jose to Newark", "event", "team's flight"),
        ("boarding", "Purdy boards private plane", "event", "boarded"),
        ("landing", "Purdy lands in New Jersey", "event", "landed"),
        ("hotel_trip", "Purdy heads to team hotel", "event", "headed"),
        ("practice", "Purdy returns to practice", "event", "returned to practice"),
        ("missed_game", "Missed game against Seahawks", "event", "missing last week's game"),
        ("purdy_speech", "Purdy talks to ESPN", "event", "Purdy told ESPN"),
        ("source_speech", "Sources tell ESPN", "event", "Sources told ESPN"),
        ("shanahan_speech", "Shanahan says good to go", "event", "Kyle Shanahan said"),
        ("arrived_word", "arrived (word)", "word", "arrived"),
        ("quarterback_word", "quarterback (word)", "word", "quarterback"),
        ("purdy_word", "Purdy (mention)", "word", "Brock Purdy"),
        ("he_word", "He (hotel-trip mention)", "word", "He then"),
    ):
        entity(symbol, label, kind, mention)

    for symbol in ("purdy", "jenna", "shanahan", "jones", "rourke"):
        req("IsPersonName", symbol, evidence=next(e["mentions"][0]["quote"] for e in entities if e["id"] == symbol))
    for symbol in ("niners", "giants", "seahawks", "espn"):
        req("IsOrganizationName", symbol, evidence=next(e["mentions"][0]["quote"] for e in entities if e["id"] == symbol))
    for symbol in ("san_jose", "newark", "jersey_city"):
        req("IsCityName", symbol, evidence=next(e["mentions"][0]["quote"] for e in entities if e["id"] == symbol))
    req("IsRegionName", "new_jersey", evidence="New Jersey")
    req("IsRegionName", "bay_area", evidence="Bay Area")
    req("IsBuilding", "stadium", evidence="MetLife Stadium")
    req("IsBuilding", "hotel", evidence="team hotel")
    req("IsVehicle", "plane", evidence="private plane")
    req("IsTime", "seven_pm", evidence="around 7 p.m.")
    req("IsTime", "six_pm", evidence="just after 6 p.m. ET")
    req("IsQuantity", "second", evidence="second child")
    req("IsVerb", "arrived_word", evidence="arrived")
    req("IsPastTense", "arrived_word", evidence="arrived")
    req("IsNoun", "quarterback_word", evidence="quarterback")
    req("IsProperNoun", "purdy_word", evidence="Brock Purdy")
    req("IsPronoun", "he_word", evidence="He then")
    req("RefersTo", "purdy_word", "purdy", evidence="Brock Purdy")
    req("RefersTo", "he_word", "purdy", evidence="He then headed to the team hotel in Jersey City.")
    req("SubjectOf", "purdy_word", "arrival", evidence="Brock Purdy arrived in New Jersey")
    req("InstanceOf", "purdy", "quarterback", evidence="San Francisco 49ers quarterback Brock Purdy")
    req("InstanceOf", "jones", "quarterback", evidence="Backup quarterback Mac Jones")
    req("InstanceOf", "shanahan", "coach", evidence="Niners coach Kyle Shanahan")
    req("MemberOf", "purdy", "niners", evidence="San Francisco 49ers quarterback Brock Purdy")
    req("WorksFor", "shanahan", "niners", evidence="Niners coach Kyle Shanahan")
    req("SpouseOf", "purdy", "jenna", evidence="his wife, Jenna", mode="attributed")
    req("HasAttribute", "child", "second", evidence="couple's second child", mode="attributed")
    for event, kind, evidence, mode in (
        ("arrival", "IsTraveling", "arrived in New Jersey on Saturday night", "asserted"),
        ("stay", "IsEvent", "staying behind in the Bay Area", "asserted"),
        ("birth", "IsEvent", "was expected to give birth", "uncertain"),
        ("game", "IsEvent", "will play Sunday against the New York Giants", "uncertain"),
        ("announcement", "IsSpeaking", "The Niners announced at around 7 p.m.", "asserted"),
        ("rejoin", "IsEvent", "Purdy had rejoined the team", "attributed"),
        ("remove_tag", "IsEvent", "the team removed his questionable designation", "asserted"),
        ("flight", "IsTraveling", "team's flight from San Jose to Newark on Friday night", "asserted"),
        ("boarding", "IsTraveling", "Purdy boarded a private plane in San Jose", "asserted"),
        ("landing", "IsTraveling", "landed in New Jersey just after 6 p.m. ET on Saturday", "asserted"),
        ("hotel_trip", "IsTraveling", "He then headed to the team hotel in Jersey City.", "asserted"),
        ("practice", "IsEvent", "Purdy returned to practice Wednesday", "asserted"),
        ("missed_game", "IsEvent", "missing last week's game against the Seahawks", "asserted"),
        ("purdy_speech", "IsSpeaking", "Purdy told ESPN", "asserted"),
        ("source_speech", "IsSpeaking", "Sources told ESPN", "asserted"),
        ("shanahan_speech", "IsSpeaking", "Kyle Shanahan said", "asserted"),
    ):
        req(kind, event, evidence=evidence, mode=mode)
    for event, evidence in (
        ("arrival", "Brock Purdy arrived in New Jersey on Saturday night"),
        ("stay", "After staying behind in the Bay Area to attend the birth of his second child, San Francisco 49ers quarterback Brock Purdy"),
        ("boarding", "Purdy boarded a private plane in San Jose"),
        ("landing", "Purdy boarded a private plane in San Jose and landed in New Jersey"),
        ("practice", "Purdy returned to practice Wednesday"),
        ("missed_game", "Purdy is set to start against the Giants after missing last week's game against the Seahawks"),
        ("purdy_speech", "Purdy told ESPN"),
    ):
        req("Agent", event, "purdy", evidence=evidence)
    req("Destination", "arrival", "new_jersey", evidence="arrived in New Jersey")
    req("EventTime", "arrival", "saturday_night", evidence="arrived in New Jersey on Saturday night")
    req("EventLocation", "stay", "bay_area", evidence="staying behind in the Bay Area")
    req("EventPurpose", "stay", "birth", evidence="to attend the birth of his second child", mode="uncertain")
    req("LocatedIn", "purdy", "new_jersey", evidence="Niners confirmed that Purdy is in New Jersey", mode="attributed")
    req("HasAttribute", "purdy", "questionable", evidence="no longer questionable", polarity="negative", mode="attributed")
    req("Agent", "announcement", "niners", evidence="The Niners announced")
    req("EventTime", "announcement", "seven_pm", evidence="The Niners announced at around 7 p.m.")
    req("EventTopic", "announcement", "rejoin", evidence="Purdy had rejoined the team", mode="attributed")
    req("Agent", "remove_tag", "niners", evidence="the team removed his questionable designation")
    req("Patient", "remove_tag", "questionable", evidence="removed his questionable designation")
    req("Agent", "rejoin", "purdy", evidence="Purdy had rejoined the team", mode="attributed")
    req("Destination", "rejoin", "niners", evidence="Purdy had rejoined the team", mode="attributed")
    req("EventLocation", "game", "stadium", evidence="Sunday's game at MetLife Stadium", mode="uncertain")
    req("EventTime", "game", "sunday", evidence="will play Sunday", mode="uncertain")
    req("Theme", "game", "giants", evidence="will play Sunday against the New York Giants", mode="uncertain")
    req("Source", "flight", "san_jose", evidence="team's flight from San Jose to Newark")
    req("Destination", "flight", "newark", evidence="team's flight from San Jose to Newark")
    req("EventTime", "flight", "friday_night", evidence="team's flight from San Jose to Newark on Friday night")
    req("EventCause", "stay", "personal", evidence='because of "personal reasons."', mode="attributed")
    req("Agent", "source_speech", "sources", evidence="Sources told ESPN")
    req("Recipient", "source_speech", "espn", evidence="Sources told ESPN")
    req("EventTopic", "source_speech", "birth", evidence="was expected to give birth", mode="attributed")
    req("Agent", "birth", "jenna", evidence="his wife, Jenna, was expected to give birth", mode="uncertain")
    req("Theme", "birth", "child", evidence="give birth to the couple's second child", mode="uncertain")
    req("Recipient", "purdy_speech", "espn", evidence="Purdy told ESPN")
    req("EventTime", "purdy_speech", "thursday", evidence="On Thursday, Purdy told ESPN")
    req("Theme", "boarding", "plane", evidence="Purdy boarded a private plane")
    req("Source", "boarding", "san_jose", evidence="boarded a private plane in San Jose")
    req("Destination", "landing", "new_jersey", evidence="landed in New Jersey")
    req("EventTime", "landing", "six_pm", evidence="landed in New Jersey just after 6 p.m. ET")
    req("Destination", "hotel_trip", "hotel", evidence="headed to the team hotel")
    req("Agent", "hotel_trip", "purdy", evidence="He then headed to the team hotel in Jersey City.")
    req("LocatedIn", "hotel", "jersey_city", evidence="team hotel in Jersey City")
    req("Before", "landing", "hotel_trip", evidence="He then headed to the team hotel in Jersey City.")
    req("Theme", "missed_game", "seahawks", evidence="missing last week's game against the Seahawks")
    req("EventCause", "missed_game", "purdy_ankle", evidence="because of a sprained ankle")
    req("EventTime", "practice", "wednesday", evidence="Purdy returned to practice Wednesday")
    req("Says", "purdy", "good", evidence='"I feel good," Purdy said Friday.', mode="attributed")
    req("Agent", "shanahan_speech", "shanahan", evidence="Kyle Shanahan said")
    req("Says", "shanahan", "good_to_go", evidence='Kyle Shanahan said Purdy was "good to go"', mode="attributed")
    req("HasAttribute", "jones", "questionable", evidence="Mac Jones is still questionable", mode="uncertain")
    req("HasAttribute", "jones", "jones_ankle", evidence="because of a right ankle sprain")
    return {"entities": entities, "requirements": facts}


def example():
    result = build(TEXT, proposal(), origin=ORIGIN)
    result["sourceNote"] = NOTE
    result["focus"] = "arrival"
    return result
