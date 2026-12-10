"""Index commented News declarations and their aggregate lexical evidence."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from AI.merge.vocabulary import build_corpus, descriptions


ROOT = Path(__file__).parent
ALIASES = {
    "Reports": ("report", "reports", "reported", "reporting", "said", "according"),
    "Alleges": ("allege", "alleges", "alleged", "allegedly"),
    "Denies": ("deny", "denies", "denied", "denial"),
    "ForecastsIndicator": ("forecast", "forecasts", "forecasting", "expected"),
    "IsArtificialIntelligence": ("artificial", "intelligence", "ai"),
    "IsGrossDomesticProduct": ("gross", "domestic", "product", "gdp"),
    "IsPhysician": ("physician", "physicians", "doctor", "doctors"),
    "IsOlderAdult": ("elderly", "seniors", "older"),
    "IsAircraft": ("aircraft", "airplane", "airplanes", "plane", "planes"),
    "IsFootball": ("football", "soccer"),
    "IsHomicide": ("homicide", "homicides", "murder", "murders"),
    "IsCryptocurrency": ("cryptocurrency", "cryptocurrencies", "crypto", "bitcoin"),
    "IsCyberattack": ("cyberattack", "cyberattacks", "cyber", "attack"),
    "IsNetZero": ("net", "zero", "decarbonization", "decarbonisation"),
    "IsExtraTime": ("overtime", "extra", "time"),
    "IsLayoff": ("layoff", "layoffs", "redundancies"),
}


def terms(local: str, words: dict[str, int]) -> tuple[str, ...]:
    label = local[2:] if local.startswith("Is") else local
    components = tuple(part.casefold() for part in re.findall(r"[A-Z][a-z]*|[0-9]+", label))
    candidates = [*ALIASES.get(local, ()), *components]
    for component in components:
        candidates.extend((component + "s", component + "es"))
        if component.endswith("y"):
            candidates.append(component[:-1] + "ies")
        if component.endswith("s"):
            candidates.append(component[:-1])
        if component.endswith("ies"):
            candidates.append(component[:-3] + "y")
    return tuple(dict.fromkeys(term for term in candidates if term in words))


def build(output: Path = ROOT) -> dict:
    return build_corpus("news", ROOT, output, terms)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT)
    arguments = parser.parse_args()
    build(arguments.output)
