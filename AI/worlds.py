"""Registered relation worlds: deterministic declarative loading, never code execution."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from nod.language import LanguageError


ROOT = Path(__file__).with_name("Rel")
WORLD = re.compile(r"[A-Za-z][A-Za-z0-9]*")
LOCAL = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
QUALIFIED = re.compile(r"([A-Za-z][A-Za-z0-9]*)_([A-Za-z_][A-Za-z0-9_]*)")
SKIP = re.compile(r"(?:\s+|//[^\n]*|/\*[\s\S]*?\*/)*")


def fail(message: str) -> LanguageError:
    return LanguageError("world", message)


def world_name(name: str) -> str:
    if not WORLD.fullmatch(name) or name in {"Relation", "import", "global", "Req", "Rel"}:
        raise fail(f"Invalid world name {name!r}: use letters/digits, start with a letter, and no '_'")
    return name


def split_name(name: str) -> tuple[str, str]:
    match = QUALIFIED.fullmatch(name)
    if match is None:
        raise fail(f"Use a world-qualified relation such as Core_Call, not {name!r}")
    world, relation = match.groups()
    world_name(world)
    return world, relation


@dataclass(frozen=True)
class Signature:
    name: str
    roles: tuple[str, ...]
    payload: bool = False

    def __post_init__(self) -> None:
        split_name(self.name)
        if (not self.roles or len(set(self.roles)) != len(self.roles)
                or any(not LOCAL.fullmatch(role) or role == "val" for role in self.roles)):
            raise fail(f"Invalid fixed Relation signature {self.name}")


@dataclass(frozen=True)
class World:
    name: str
    signatures: Mapping[str, Signature]
    imports: tuple[str, ...]
    rules: tuple[str, ...]
    files: tuple[Path, ...]


@dataclass(frozen=True)
class Bundle:
    imports: tuple[str, ...]
    signatures: Mapping[str, Signature]
    public: frozenset[str]
    rules: tuple[str, ...]


def rule_end(text: str, position: int) -> int:
    """Find !> outside quoted payloads/comments."""
    cursor = position + 2
    while cursor < len(text):
        if text.startswith("!>", cursor):
            return cursor + 2
        if text[cursor] == '"':
            match = re.match(r'"(?:[^"\\]|\\.)*"', text[cursor:])
            if match is None:
                raise fail("Unterminated rule payload")
            cursor += match.end()
        elif text.startswith("//", cursor):
            end = text.find("\n", cursor)
            cursor = len(text) if end < 0 else end + 1
        elif text.startswith("/*", cursor):
            end = text.find("*/", cursor + 2)
            if end < 0:
                raise fail("Unterminated rule comment")
            cursor = end + 2
        else:
            cursor += 1
    raise fail("Unterminated <! ... !> rule")


def read_file(path: Path, world: str) -> tuple[list[Signature], list[str], list[str]]:
    text = path.read_text(encoding="utf-8")
    if len(text) > 8_000_000:
        raise fail(f"World file too large: {path.name}")
    definitions, imports, rules = [], [], []
    cursor = 0
    while cursor < len(text):
        match = SKIP.match(text, cursor)
        if match is not None:
            cursor = match.end()
        if cursor == len(text):
            break
        if text.startswith("<!", cursor):
            end = rule_end(text, cursor)
            rules.append(text[cursor:end])
            cursor = end
            continue
        imported = re.match(r"import\s+([A-Za-z][A-Za-z0-9]*)\s*;", text[cursor:])
        if imported is not None:
            imports.append(world_name(imported[1]))
            cursor += imported.end()
            continue
        definition = re.match(r"Relation\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^()]*)\)\s*;?", text[cursor:])
        if definition is None:
            line = text.count("\n", 0, cursor) + 1
            raise fail(f"{world}/{path.name}:{line}: expected Relation, import World; or <! rule !>")
        local, parameters = definition.groups()
        parameters = re.sub(r"\s+", "", parameters)
        payload = parameters.startswith("val|")
        if payload:
            parameters = parameters[4:]
        if "|" in parameters:
            raise fail(f"{world}_{local}: only the optional val| prefix is allowed")
        definitions.append(Signature(world + "_" + local, tuple(parameters.split(",")) if parameters else (), payload))
        cursor += definition.end()
    return definitions, imports, rules


class WorldRegistry:
    def __init__(self, root: Path = ROOT) -> None:
        self.root = Path(root)
        self._cache: dict[str, tuple[tuple, World]] = {}

    def worlds(self) -> dict[str, Path]:
        if not self.root.is_dir():
            raise fail(f"Missing registered Rel directory: {self.root}")
        result, folded = {}, {}
        for path in sorted(self.root.iterdir()):
            if path.name.startswith(".") or not path.is_dir():
                continue
            name = world_name(path.name)
            if path.is_symlink():
                raise fail(f"World directories cannot be symlinks: {name}")
            if name.casefold() in folded:
                raise fail(f"World names must be distinct across filesystems: {folded[name.casefold()]} and {name}")
            folded[name.casefold()] = name
            result[name] = path
        return result

    def world(self, name: str) -> World:
        world_name(name)
        directory = self.worlds().get(name)
        if directory is None:
            raise fail(f"Unknown registered world {name!r}")
        files = []
        for path in directory.rglob("*"):
            if path.is_symlink():
                raise fail(f"World contents cannot contain symlinks: {name}/{path.relative_to(directory)}")
            if path.is_file() and path.suffix == ".rel":
                files.append(path)
        files.sort(key=lambda path: path.relative_to(directory).as_posix())
        key = tuple((path.relative_to(directory).as_posix(), path.stat().st_mtime_ns, path.stat().st_size) for path in files)
        previous = self._cache.get(name)
        if previous is not None and previous[0] == key:
            return previous[1]
        definitions, imports, rules = {}, [], []
        locations = {}
        for path in files:
            declared, dependencies, clauses = read_file(path, name)
            for signature in declared:
                if signature.name in definitions:
                    raise fail(f"Duplicate Relation {signature.name} in {locations[signature.name]} and {path.name}")
                definitions[signature.name] = signature
                locations[signature.name] = path.name
            imports.extend(dependencies)
            rules.extend(clauses)
        if not definitions:
            raise fail(f"World {name} has no Relation definitions")
        # Local rule names resolve after ALL files' declarations were collected.
        local_names = {split_name(qualified)[1]: qualified for qualified in definitions}
        qualified_rules = []
        for rule in rules:
            qualified_rules.append(re.sub(
                r'("(?:[^"\\]|\\.)*"|//[^\n]*|/\*[\s\S]*?\*/)|\b([A-Za-z_]\w*)(?=\s*\(|\.)',
                lambda match: match[0] if match[1] else local_names.get(match[2], match[2]),
                rule,
            ))
        result = World(name, definitions, tuple(dict.fromkeys(imports)), tuple(qualified_rules), tuple(files))
        self._cache[name] = key, result
        return result

    def bundle(self, imports: tuple[str, ...]) -> Bundle:
        direct = tuple(dict.fromkeys(world_name(name) for name in imports))
        loaded: dict[str, World] = {}
        active = []
        def visit(name: str) -> None:
            if name in active:
                raise fail("World import cycle: " + " -> ".join([*active, name]))
            if name in loaded:
                return
            active.append(name)
            world = self.world(name)
            for dependency in world.imports:
                visit(dependency)
            active.pop()
            # A world's rules can use its own names and its explicit dependencies,
            # but not a dependency's dependency without its own import.
            allowed = {world.name, *world.imports}
            for rule in world.rules:
                cleaned = re.sub(r'"(?:[^"\\]|\\.)*"|//[^\n]*|/\*[\s\S]*?\*/', "", rule)
                for prefix in re.findall(r"\b([A-Za-z][A-Za-z0-9]*)_[A-Za-z_]\w*(?=\s*\(|\.)", cleaned):
                    if prefix not in allowed:
                        raise fail(f"World {name} rule uses {prefix} without import {prefix};")
            loaded[name] = world
        for name in direct:
            visit(name)
        definitions = {key: value for world in loaded.values() for key, value in world.signatures.items()}
        public = frozenset(key for name in direct for key in loaded[name].signatures)
        rules = tuple(rule for world in loaded.values() for rule in world.rules)
        return Bundle(direct, definitions, public, rules)


DEFAULT_REGISTRY = WorldRegistry()
