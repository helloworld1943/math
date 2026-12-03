"""Runtime state and registry dispatch; execution semantics live in Req_xxx_RT programs."""

from .rt_state import Cell, Instance, Frame, Returned
from .rt_registry import RuntimeDispatch
from . import rt_programs
from .frozen_graph import FrozenGraph


class Runtime(RuntimeDispatch):
    def __init__(self, checker):
        if not isinstance(checker.m, FrozenGraph):
            raise ValueError("Runtime requires the frozen output of grammar/build")
        self.c = checker
        self.globals = {node: Cell(checker.types[node]) for node in checker.globals.values() if checker.m.role(node) == 'var'}
        self.output = []
        self.steps = 0
        self.depth = 0
        self.events = []
        self.nil_objects = {}
        self.setup_dispatch()

    aliases = {'tick': 'Req_Budget_RT', 'checked': 'Req_ValueBounds_RT', 'cell': 'Req_Location_RT', 'access_base': 'Req_AccessBase_RT', 'access_location': 'Req_AccessLocation_RT', 'access_value': 'Req_AccessValue_RT', 'nil_object': 'Req_NilObject_RT', 'default': 'Req_Default_RT', 'invoke': 'Req_Invoke_RT', 'evaluate': 'Req_Value_RT', 'initialize': 'Req_IsVar_RT', 'block': 'Req_Body_RT', 'statement': 'Req_Statement_RT', 'run': 'Req_CheckProgram_RT', 'class_name': 'Req_ClassName_RT', 'display': 'Req_Display_RT', 'is_proof': 'Req_IsProof_RT', 'type_name': 'Req_TypeName_RT', 'runtime_type': 'Req_RuntimeType_RT'}
