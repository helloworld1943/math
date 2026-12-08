"""Hand-authored fixture for visualization; never presented as live AI output."""

TEXT = "Alice lives in France. Milo is a cat. Alice does not own Milo."


def evidence(quote):
    start = TEXT.index(quote)
    return {"start": start, "end": start + len(quote), "quote": quote}


PROPOSAL = {
    "entities": [
        {"id": "alice", "label": "Alice", "kind": "person", "mentions": [evidence("Alice")]},
        {"id": "france", "label": "France", "kind": "place", "mentions": [evidence("France")]},
        {"id": "milo", "label": "Milo", "kind": "animal", "mentions": [evidence("Milo")]},
        {"id": "cat_word", "label": "cat (word)", "kind": "word", "mentions": [evidence("cat")]},
    ],
    "requirements": [
        {"predicate": "Req_IsPersonName", "arguments": ["alice"], "polarity": "positive", "mode": "asserted",
         "evidence": evidence("Alice")},
        {"predicate": "Req_IsCountryName", "arguments": ["france"], "polarity": "positive", "mode": "asserted",
         "evidence": evidence("France")},
        {"predicate": "Req_LivesIn", "arguments": ["alice", "france"], "polarity": "positive", "mode": "asserted",
         "evidence": evidence("Alice lives in France.")},
        {"predicate": "Req_IsAnimal", "arguments": ["milo"], "polarity": "positive", "mode": "asserted",
         "evidence": evidence("Milo is a cat.")},
        {"predicate": "Req_IsCat", "arguments": ["milo"], "polarity": "positive", "mode": "asserted",
         "evidence": evidence("Milo is a cat.")},
        {"predicate": "Req_IsNoun", "arguments": ["cat_word"], "polarity": "positive", "mode": "asserted",
         "evidence": evidence("cat")},
        {"predicate": "Req_RefersTo", "arguments": ["cat_word", "milo"], "polarity": "positive", "mode": "asserted",
         "evidence": evidence("Milo is a cat.")},
        {"predicate": "Req_Owns", "arguments": ["alice", "milo"], "polarity": "negative", "mode": "asserted",
         "evidence": evidence("Alice does not own Milo.")},
    ],
}
