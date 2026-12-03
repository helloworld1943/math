"""Immutable X universe/function terms and capture-safe binder substitution."""

from dataclasses import dataclass

from .x_values import View


@dataclass(frozen=True)
class Universe:
    level: int | None

    def __str__(self):
        return "SortU" if self.level is None else f"Sort({self.level})"


@dataclass(frozen=True)
class TypeVariable:
    binder: str
    level: int | None


@dataclass(frozen=True)
class Symbol:
    binder: str
    type: object


@dataclass(frozen=True)
class TypeValue:
    type: object


@dataclass(frozen=True)
class Pi:
    binder: str
    domain: object
    codomain: object
    level: int


@dataclass(frozen=True)
class FunctionValue:
    target: str
    bound: tuple = ()
    receiver: object = None


def substitute(term, values):
    if isinstance(term, TypeVariable) and term.binder in values:
        value = values[term.binder]
        return value.type if isinstance(value, TypeValue) else term
    if isinstance(term, Symbol) and term.binder in values:
        return values[term.binder]
    if isinstance(term, Pi):
        remaining = {key: value for key, value in values.items() if key != term.binder}
        return Pi(term.binder, substitute(term.domain, values),
                  substitute(term.codomain, remaining), term.level)
    if isinstance(term, TypeValue):
        return TypeValue(substitute(term.type, values))
    return term


def alpha_key(term, binders=()):
    if isinstance(term, TypeVariable):
        return ("bound", binders.index(term.binder), term.level) if term.binder in binders else (
            "free", term.binder, term.level)
    if isinstance(term, Pi):
        return ("Pi", alpha_key(term.domain, binders), alpha_key(term.codomain, (term.binder, *binders)))
    if isinstance(term, Universe):
        return ("Sort", term.level)
    if isinstance(term, View):
        return ("View", term.semantic, term.layout)
    return term


def depends_on(term, parameters):
    if isinstance(term, TypeVariable):
        return term.binder in parameters
    if isinstance(term, Pi):
        return depends_on(term.domain, parameters) or depends_on(term.codomain, parameters - {term.binder})
    return False
