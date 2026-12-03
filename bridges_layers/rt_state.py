"""Runtime frames, cells, instances and control signals only."""

from dataclasses import dataclass

@dataclass
class Cell:
    type: object
    value: object = None
    initialized: bool = False

@dataclass(eq=False)
class Instance:
    layout: str
    fields: dict[str, Cell]
    nil: bool = False
    semantic: str = ''

class Frame:

    def __init__(self, scope, parent=None, result='Void', receiver=None):
        self.scope, self.parent, self.result = (scope, parent, result)
        self.cells = {}
        self.names = {}
        self.receiver = parent.receiver if parent is not None else receiver

    def named(self, spelling):
        if spelling in self.names:
            return self.cells[self.names[spelling]]
        return self.parent.named(spelling) if self.parent else None

    def identity(self, symbol):
        if symbol in self.cells:
            return self.cells[symbol]
        return self.parent.identity(symbol) if self.parent else None

class Returned(Exception):

    def __init__(self, value):
        self.value = value
