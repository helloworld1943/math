"""Deliberate standard-source provider; never resolves user-controlled paths."""

from pathlib import Path


SOURCES = {
    "sys.numbers": Path(__file__).parent / "lib" / "sys" / "numbers.nod",
    "sys.numbers.order": Path(__file__).parent / "lib" / "sys" / "numbers" / "order.nod",
}


def protected(package: str) -> bool:
    return any(package == name or package.startswith(name + ".") for name in SOURCES)


def source(package: str) -> str | None:
    path = SOURCES.get(package)
    return path.read_text(encoding="utf-8") if path is not None else None
