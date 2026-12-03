"""Registered runtime programs extracted from the independent X executor.

All execution paths use this registry; these are not display-only wrappers.
"""
import math
import json
from .rt_registry import runtime_rule
from .rt_state import Cell, Instance, Frame, Returned
from .x_syntax import XError
from .x_values import View, Call
from .x_type_terms import Universe, TypeVariable, Pi, TypeValue, FunctionValue

@runtime_rule('Req_Budget_RT')
def Req_Budget_RT(self):
    self.steps += 1
    if self.steps > 20000 or self.depth > 64:
        raise XError('Runtime limit exceeded (20000 visits / 64 calls)', stage='limit')

@runtime_rule('Req_ValueBounds_RT')
def Req_ValueBounds_RT(self, value):
    if type(value) is int and value.bit_length() > 4096:
        raise XError('Integer exceeds 4096 bits', stage='limit')
    if type(value) is float and (not math.isfinite(value)):
        raise XError('Float result is not finite', stage='runtime')
    if isinstance(value, str) and len(value) > 32000:
        raise XError('String exceeds 32000 characters', stage='limit')
    return value

@runtime_rule('Req_Location_RT')
def Req_Location_RT(self, node, frame):
    if node in self.c.accesses:
        return self.dispatch('Req_AccessLocation_RT', self.c.accesses[node], frame)[0]
    if self.c.m.role(node) == 'reference':
        _, spelling = self.c.args(node)
        cell = frame.named(spelling) if '.' not in spelling else None
        if cell is not None:
            return cell
        targets = self.c.ref_targets.get(node, set()) & self.globals.keys()
        if len(targets) != 1:
            raise XError('Missing or ambiguous established global reference', stage='runtime')
        node = next(iter(targets))
    cell = frame.identity(node)
    if cell is not None:
        return cell
    if node not in self.globals:
        raise XError(f'No runtime binding for {node}', stage='runtime')
    return self.globals[node]

@runtime_rule('Req_AccessBase_RT')
def Req_AccessBase_RT(self, access, frame):
    if access.kind == 'this':
        if frame.receiver is None:
            raise XError('Missing checked instance receiver', stage='runtime')
        return frame.receiver
    if access.kind == 'expression':
        return self.dispatch('Req_Value_RT', access.base, frame)
    cell = frame.identity(access.base) or self.globals.get(access.base)
    if cell is None or not cell.initialized:
        raise XError('Uninitialized receiver binding', stage='runtime')
    return cell.value

@runtime_rule('Req_AccessLocation_RT')
def Req_AccessLocation_RT(self, access, frame):
    if not access.fields and access.kind == 'variable':
        cell = frame.identity(access.base) or self.globals.get(access.base)
        if cell is None:
            raise XError('Missing checked variable', stage='runtime')
        return (cell, None)
    value = self.dispatch('Req_AccessBase_RT', access, frame)
    for field in access.fields[:-1]:
        cell = value.fields[field]
        if not cell.initialized:
            raise XError('Uninitialized receiver field', stage='runtime')
        value = cell.value
    if not access.fields or not isinstance(value, Instance):
        raise XError('Missing checked field location', stage='runtime')
    return (value.fields[access.fields[-1]], value)

@runtime_rule('Req_AccessValue_RT')
def Req_AccessValue_RT(self, access, frame):
    if not access.fields:
        return self.dispatch('Req_AccessBase_RT', access, frame)
    cell, _ = self.dispatch('Req_AccessLocation_RT', access, frame)
    if not cell.initialized:
        raise XError('Uninitialized field read', stage='runtime')
    return cell.value

@runtime_rule('Req_NilObject_RT')
def Req_NilObject_RT(self, layout):
    if layout not in self.nil_objects:
        value = Instance(layout, {}, True)
        self.nil_objects[layout] = value
        value.fields.update({field: Cell(self.c.types[field], self.dispatch('Req_Default_RT', self.c.types[field], field=True), True) for field in self.c.class_fields[layout]})
    return self.nil_objects[layout]

@runtime_rule('Req_Default_RT')
def Req_Default_RT(self, kind, *, field=False):
    if isinstance(kind, View):
        if field:
            return self.dispatch('Req_NilObject_RT', kind.semantic)
        return Instance(kind.semantic, {name: Cell(self.c.types[name], self.dispatch('Req_Default_RT', self.c.types[name], field=True), True) for name in self.c.class_fields[kind.semantic]})
    return {'Int': 0, 'Float': 0.0, 'Bool': False, 'String': ''}[kind]

@runtime_rule('Req_Invoke_RT')
def Req_Invoke_RT(self, binding, values, receiver=None):
    function = binding.target
    self.depth += 1
    try:
        self.dispatch('Req_Budget_RT')
        if binding.kind == 'constructor':
            receiver = self.dispatch('Req_Constructor_RT', binding)
        call_frame = Frame(function, result=binding.result, receiver=receiver)
        for (parameter, type_name), value in zip(binding.inputs, values):
            call_frame.cells[parameter] = Cell(type_name, value, True)
            call_frame.names[self.c.name(parameter)] = parameter
        self.events.append(f"Call {self.c.one(function, 'Req_FunctionPath', True)[0]}")
        try:
            self.dispatch('Req_Body_RT', self.c.one(function, 'Req_Body', True)[0].name, call_frame)
        except Returned as returned:
            return returned.value
        if binding.kind == 'constructor':
            return receiver
        if binding.result != 'Void':
            raise XError('A checked value function returned no value', stage='runtime')
        return None
    finally:
        self.depth -= 1

@runtime_rule('Req_Constructor_RT')
def Req_Constructor_RT(self, binding):
    owner = self.c.function_owners[binding.target]
    return Instance(owner, {field: Cell(self.c.types[field]) for field in self.c.class_fields[owner]}, semantic=binding.result.semantic)

@runtime_rule('Req_IsVar_RT')
def Req_IsVar_RT(self, node, frame, global_=False):
    kind = self.c.types[node]
    initializer = self.c.one(node, 'Req_Initialize')
    if initializer:
        return self.dispatch('Req_Initialize_RT', node, frame, global_)
    return self.dispatch('Req_StoreInitial_RT', node, frame, self.dispatch('Req_Default_RT', kind), global_)

@runtime_rule('Req_Initialize_RT')
def Req_Initialize_RT(self, node, frame, global_=False):
    kind = self.c.types[node]
    initializer = self.c.one(node, 'Req_Initialize', True)[0].name
    value = self.dispatch('Req_Value_RT', initializer, frame, kind)
    return self.dispatch('Req_StoreInitial_RT', node, frame, value, global_)

@runtime_rule('Req_StoreInitial_RT')
def Req_StoreInitial_RT(self, node, frame, value, global_=False):
    kind = self.c.types[node]
    cell = self.globals[node] if global_ else Cell(kind)
    cell.value, cell.initialized = (value, True)
    if not global_:
        frame.cells[node], frame.names[self.c.name(node)] = (cell, node)

@runtime_rule('Req_Body_RT')
def Req_Body_RT(self, node, parent):
    frame = Frame(node, parent, parent.result)
    return self.dispatch('Req_Item_RT', node, frame)

@runtime_rule('Req_Item_RT')
def Req_Item_RT(self, node, frame, package=False):
    for statement in self.c.ordered(node):
        if not package or self.c.m.role(statement) not in ('var', 'alias', 'function', 'class', 'define', 'check'):
            self.dispatch('Req_Statement_RT', statement, frame)

@runtime_rule('Req_CheckProgram_RT')
def Req_CheckProgram_RT(self):
    for package in self.c.package_order:
        if package not in self.c.reachable:
            continue
        for variable in self.c.initialization_order:
            if self.c.package(variable) == package:
                self.dispatch('Req_IsVar_RT', variable, Frame(self.c.owner(variable)), global_=True)
        for fragment in self.c.packages[package]:
            self.dispatch('Req_Item_RT', fragment, Frame(fragment), package=True)
    return self.dispatch('Req_Serialize_RT')

@runtime_rule('Req_Serialize_RT')
def Req_Serialize_RT(self):
    variables, objects, identities = ({}, [], {})

    def encode(value):
        if isinstance(value, TypeValue):
            return {'typeValue': self.dispatch('Req_TypeName_RT', value.type)}
        if isinstance(value, FunctionValue):
            return {'function': self.c.one(value.target, 'Req_FunctionPath', True)[0]}
        if not isinstance(value, Instance):
            return value
        if id(value) not in identities:
            identities[id(value)] = len(identities) + 1
            semantic = value.semantic or value.layout
            name = self.dispatch('Req_ClassName_RT', semantic)
            prop = self.dispatch('Req_IsProof_RT', semantic)
            item = {'id': identities[id(value)], 'type': name, 'semanticType': name, 'layout': name, 'nil': value.nil, 'prop': prop, 'constFields': sorted((self.c.name(field) for field in value.fields if self.c.has(field, 'Req_Const'))), 'fields': {}}
            objects.append(item)
            item['layout'] = self.dispatch('Req_ClassName_RT', value.layout)
            item['fields'] = {} if prop else {self.c.name(field): encode(cell.value) for field, cell in value.fields.items()}
        return {'object': identities[id(value)], 'type': self.dispatch('Req_ClassName_RT', value.semantic or value.layout), 'nil': value.nil}
    for (package, name), node in self.c.globals.items():
        if node in self.globals and self.globals[node].initialized:
            variables[name if package == 'main' else package + '.' + name] = encode(self.globals[node].value)
    return {'output': self.output, 'variables': variables, 'steps': self.steps, 'runtimeEvents': self.events, 'initializationOrder': self.c.initialization_order, 'objects': objects}

@runtime_rule('Req_ClassName_RT')
def Req_ClassName_RT(self, node):
    package, name = (self.c.package(node), self.c.name(node))
    return name if package == 'main' else package + '.' + name

@runtime_rule('Req_Display_RT')
def Req_Display_RT(self, value, seen=None):
    if isinstance(value, TypeValue):
        return self.dispatch('Req_TypeName_RT', value.type)
    if isinstance(value, FunctionValue):
        return '<function>'
    if not isinstance(value, Instance):
        return 'void' if value is None else str(value).lower() if type(value) is bool else str(value)
    name = self.dispatch('Req_ClassName_RT', value.semantic or value.layout)
    if self.dispatch('Req_IsProof_RT', value.semantic or value.layout):
        return '<proof ' + name + '>'
    if value.nil:
        return name + '(nil)'
    seen = set() if seen is None else seen
    if id(value) in seen:
        return name + '{...}'
    seen.add(id(value))
    fields = ', '.join((self.c.name(field) + ': ' + (json.dumps(cell.value, ensure_ascii=False) if isinstance(cell.value, str) else self.dispatch('Req_Display_RT', cell.value, seen)) for field, cell in value.fields.items()))
    seen.remove(id(value))
    return name + '{' + fields + '}'

@runtime_rule('Req_IsProof_RT')
def Req_IsProof_RT(self, semantic):
    return self.c.definition_levels.get(semantic, self.c.class_levels.get(semantic)) == 0

@runtime_rule('Req_TypeName_RT')
def Req_TypeName_RT(self, kind):
    if isinstance(kind, View):
        return self.dispatch('Req_ClassName_RT', kind.semantic)
    if isinstance(kind, Pi):
        return '(' + self.dispatch('Req_TypeName_RT', kind.domain) + ' -> ' + self.dispatch('Req_TypeName_RT', kind.codomain) + ')'
    return str(kind)

@runtime_rule('Req_RuntimeType_RT')
def Req_RuntimeType_RT(self, kind, frame, bound=()):
    if isinstance(kind, TypeVariable):
        if kind.binder in bound:
            return kind
        cell = frame.identity(kind.binder)
        if cell is None or not isinstance(cell.value, TypeValue):
            raise XError('Missing dependent type argument', stage='runtime')
        return cell.value.type
    if isinstance(kind, Pi):
        return Pi(kind.binder, self.dispatch('Req_RuntimeType_RT', kind.domain, frame, bound), self.dispatch('Req_RuntimeType_RT', kind.codomain, frame, (kind.binder, *bound)), kind.level)
    return kind

@runtime_rule('Req_FunctionValue_RT')
def Req_FunctionValue_RT(self, node, frame, expected=''):
    return FunctionValue(self.c.value_references[node])

@runtime_rule('Req_TypeValue_RT')
def Req_TypeValue_RT(self, node, frame, expected=''):
    return TypeValue(self.dispatch('Req_RuntimeType_RT', self.c.type_expressions[node], frame))

@runtime_rule('Req_Reference_RT')
def Req_Reference_RT(self, node, frame, expected=''):
    return self.dispatch('Req_AccessValue_RT', self.c.accesses[node], frame)

@runtime_rule('Req_Member_RT')
def Req_Member_RT(self, node, frame, expected=''):
    return self.dispatch('Req_AccessValue_RT', self.c.accesses[node], frame)

@runtime_rule('Req_ReadVar_RT')
def Req_ReadVar_RT(self, node, frame, expected=''):
    args = self.c.args(node)
    cell = self.dispatch('Req_Location_RT', node, frame)
    if not cell.initialized:
        raise XError(f'Uninitialized binding {node}', stage='runtime')
    return cell.value

@runtime_rule('Req_IntegerLiteral_RT')
def Req_IntegerLiteral_RT(self, node, frame, expected=''):
    args = self.c.args(node)
    return self.dispatch('Req_ValueBounds_RT', float(args[0]) if expected == 'Float' else args[0])

@runtime_rule('Req_FloatLiteral_RT')
def Req_FloatLiteral_RT(self, node, frame, expected=''):
    args = self.c.args(node)
    return self.dispatch('Req_ValueBounds_RT', float(args[0]))

@runtime_rule('Req_StringLiteral_RT')
def Req_StringLiteral_RT(self, node, frame, expected=''):
    args = self.c.args(node)
    return args[0]

@runtime_rule('Req_BooleanLiteral_RT')
def Req_BooleanLiteral_RT(self, node, frame, expected=''):
    args = self.c.args(node)
    return args[0] == 'true'

@runtime_rule('Req_Nil_RT')
def Req_Nil_RT(self, node, frame, expected=''):
    args = self.c.args(node)
    if not isinstance(expected, View):
        raise XError('Missing contextual nil type', stage='runtime')
    return self.dispatch('Req_NilObject_RT', expected.semantic)

@runtime_rule('Req_ClassValue_RT')
def Req_ClassValue_RT(self, node, frame, expected=''):
    args = self.c.args(node)
    owner = self.c.record_classes[node]
    supplied = {}
    for row in sorted(self.c.m.properties.get((node, 'Req_InitializerField'), ()), key=lambda row: row.arguments[1]):
        field, value = self.dispatch('Req_InitializerField_RT', node, row.arguments[1], frame)
        supplied[field] = value
    return Instance(owner, {field: Cell(self.c.types[field], supplied[field] if field in supplied else self.dispatch('Req_Default_RT', self.c.types[field], field=True), True) for field in self.c.class_fields[owner]})

@runtime_rule('Req_InitializerField_RT')
def Req_InitializerField_RT(self, node, index, frame):
    row = next((row for row in self.c.m.properties[node, 'Req_InitializerField'] if row.arguments[1] == index))
    _, _, name, expression = row.arguments
    owner = self.c.record_classes[node]
    field = next((field for field in self.c.class_fields[owner] if self.c.name(field) == name))
    return (field, self.dispatch('Req_Value_RT', expression.name, frame, self.c.types[field]))

@runtime_rule('Req_Annotation_RT')
def Req_Annotation_RT(self, node, frame, expected=''):
    args = self.c.args(node)
    return self.dispatch('Req_Value_RT', args[0].name, frame, self.c.annotation_types[node])

@runtime_rule('Req_Apply_RT')
def Req_Apply_RT(self, node, frame, expected=''):
    args = self.c.args(node)
    binding = self.c.call_targets[node]
    receiver = self.dispatch('Req_AccessValue_RT', binding.receiver, frame) if binding.receiver is not None else None
    values = [self.dispatch('Req_Value_RT', arg.name, frame, type_name) for arg, (_, type_name) in zip(args[1:], binding.inputs)]
    if binding.kind == 'typed-nil':
        return self.dispatch('Req_NilObject_RT', binding.target)
    if binding.kind == 'copy':
        return Instance(receiver.layout, {field: Cell(cell.type, cell.value, cell.initialized) for field, cell in receiver.fields.items()}, semantic=receiver.semantic)
    if binding.kind == 'conversion':
        try:
            value = int(values[0]) if binding.target == 'Int' else float(values[0])
        except (OverflowError, ValueError) as error:
            raise XError('Numeric conversion is not finite', stage='runtime') from error
        return self.dispatch('Req_ValueBounds_RT', value)
    if binding.kind == 'abstract-method':
        selector = self.c.one(binding.target, 'Req_FunctionPath', True)[0]
        target = self.c.method_index.get((receiver.layout, selector))
        if target is None:
            raise XError('Checked abstract implementation is missing at runtime', stage='runtime')
        inputs, result = self.c.signatures[target]
        binding = Call('method', target, inputs, result)
    if binding.kind == 'partial':
        return FunctionValue(binding.target, tuple(values))
    if binding.kind == 'value-call':
        if not isinstance(receiver, FunctionValue):
            raise XError('Checked function value disappeared', stage='runtime')
        actuals = (*receiver.bound, *values)
        inputs, output = self.c.signatures[receiver.target]
        if len(actuals) < len(inputs):
            return FunctionValue(receiver.target, actuals, receiver.receiver)
        if len(actuals) != len(inputs):
            raise XError('Runtime function argument count mismatch', stage='runtime')
        return self.dispatch('Req_Invoke_RT', Call('function', receiver.target, inputs, output), actuals, receiver.receiver)
    return self.dispatch('Req_Invoke_RT', binding, values, receiver)

@runtime_rule('Req_Operation_RT')
def Req_Operation_RT(self, node, frame, expected=''):
    args = self.c.args(node)
    operator, *operands = args
    if len(operands) == 1:
        value = self.dispatch('Req_Value_RT', operands[0].name, frame, expected)
        return self.dispatch('Req_ValueBounds_RT', not value if operator == '!' else -value if operator == '-' else value)
    arithmetic = operator in ('+', '-', '*', '/', '%')
    checked_types = self.c.operation_types[node]
    left = self.dispatch('Req_Value_RT', operands[0].name, frame, checked_types[0] if isinstance(checked_types[0], View) else expected if arithmetic else '')
    if operator in ('&&', '&') and (not left):
        return False
    if operator in ('||', '|') and left:
        return True
    right = self.dispatch('Req_Value_RT', operands[1].name, frame, checked_types[1] if isinstance(checked_types[1], View) else 'Float' if type(left) is float else '')
    if operator in ('&&', '&', '||', '|'):
        return right
    if operator in ('==', '!=', '<', '>', '<=', '>='):
        return {'==': lambda: left == right, '!=': lambda: left != right, '<': lambda: left < right, '>': lambda: left > right, '<=': lambda: left <= right, '>=': lambda: left >= right}[operator]()
    if operator in ('/', '%') and right == 0:
        raise XError('Division by zero', stage='runtime')
    if operator == '+':
        value = left + right
    elif operator == '-':
        value = left - right
    elif operator == '*':
        value = left * right
    elif type(left) is int:
        quotient = abs(left) // abs(right) * (-1 if (left < 0) != (right < 0) else 1)
        value = quotient if operator == '/' else left - quotient * right
    else:
        value = left / right if operator == '/' else math.fmod(left, right)
    return self.dispatch('Req_ValueBounds_RT', value)

@runtime_rule('Req_Value_RT')
def Req_Value_RT(self, node, frame, expected=''):
    self.dispatch('Req_Budget_RT')
    kind, args = (self.c.m.role(node), self.c.args(node))
    if node in self.c.value_references:
        return self.dispatch('Req_FunctionValue_RT', node, frame, expected)
    if node in self.c.type_expressions:
        return self.dispatch('Req_TypeValue_RT', node, frame, expected)
    if kind == 'member' and node in self.c.accesses:
        return self.dispatch('Req_Member_RT', node, frame, expected)
    if kind == 'reference' and node in self.c.accesses:
        return self.dispatch('Req_Reference_RT', node, frame, expected)
    if kind == 'var':
        return self.dispatch('Req_ReadVar_RT', node, frame, expected)
    if kind == 'integer':
        return self.dispatch('Req_IntegerLiteral_RT', node, frame, expected)
    if kind == 'float':
        return self.dispatch('Req_FloatLiteral_RT', node, frame, expected)
    if kind == 'string':
        return self.dispatch('Req_StringLiteral_RT', node, frame, expected)
    if kind == 'boolean':
        return self.dispatch('Req_BooleanLiteral_RT', node, frame, expected)
    if kind == 'nil':
        return self.dispatch('Req_Nil_RT', node, frame, expected)
    if kind == 'record':
        return self.dispatch('Req_ClassValue_RT', node, frame, expected)
    if kind == 'annotation':
        return self.dispatch('Req_Annotation_RT', node, frame, expected)
    if kind == 'call':
        return self.dispatch('Req_Apply_RT', node, frame, expected)
    if kind == 'operation':
        return self.dispatch('Req_Operation_RT', node, frame, expected)
    raise XError(f'Unimplemented runtime expression {kind}', stage='unsupported')

@runtime_rule('Req_Assign_RT')
def Req_Assign_RT(self, node, frame):
    args = self.c.args(node)
    value = self.dispatch('Req_Value_RT', args[1].name, frame, self.c.assignment_types[node])
    if args[0].name in self.c.accesses:
        cell, owner = self.dispatch('Req_AccessLocation_RT', self.c.accesses[args[0].name], frame)
    else:
        cell, owner = (self.dispatch('Req_Location_RT', args[0].name, frame), None)
    cell.value, cell.initialized = (value, True)

@runtime_rule('Req_Print_RT')
def Req_Print_RT(self, node, frame):
    args = self.c.args(node)
    value = self.dispatch('Req_Value_RT', args[0].name, frame)
    self.output.append(self.dispatch('Req_Display_RT', value))

@runtime_rule('Req_Evaluate_RT')
def Req_Evaluate_RT(self, node, frame):
    args = self.c.args(node)
    self.dispatch('Req_Value_RT', args[0].name, frame)

@runtime_rule('Req_Return_RT')
def Req_Return_RT(self, node, frame):
    args = self.c.args(node)
    raise Returned(self.dispatch('Req_Value_RT', args[0].name, frame, frame.result))

@runtime_rule('Req_Require_RT')
def Req_Require_RT(self, node, frame):
    args = self.c.args(node)
    if not self.dispatch('Req_Value_RT', args[0].name, frame):
        raise XError('Runtime requirement failed', stage='runtime')

@runtime_rule('Req_If_RT')
def Req_If_RT(self, node, frame):
    args = self.c.args(node)
    take = 1 if self.dispatch('Req_Value_RT', args[0].name, frame) else 2
    if take < len(args):
        self.dispatch('Req_Body_RT', args[take].name, frame)

@runtime_rule('Req_While_RT')
def Req_While_RT(self, node, frame):
    args = self.c.args(node)
    while self.dispatch('Req_Value_RT', args[0].name, frame):
        self.dispatch('Req_Budget_RT')
        self.dispatch('Req_Body_RT', args[1].name, frame)

@runtime_rule('Req_Match_RT')
def Req_Match_RT(self, node, frame):
    args = self.c.args(node)
    subject = self.dispatch('Req_Value_RT', args[0].name, frame)
    for case in args[1:]:
        if self.c.case_layouts[case.name] == subject.layout:
            self.dispatch('Req_Case_RT', case.name, subject, frame)
            break
    else:
        raise XError('No checked match alternative', stage='runtime')

@runtime_rule('Req_Case_RT')
def Req_Case_RT(self, node, subject, frame):
    _, binder, body = self.c.args(node)
    refined = Frame(node, frame, frame.result)
    refined.cells[binder.name] = Cell(self.c.types[binder.name], subject, True)
    refined.names[self.c.name(binder.name)] = binder.name
    self.dispatch('Req_Body_RT', body.name, refined)

@runtime_rule('Req_Statement_RT')
def Req_Statement_RT(self, node, frame):
    self.dispatch('Req_Budget_RT')
    kind, args = (self.c.m.role(node), self.c.args(node))
    if kind == 'var':
        return self.dispatch('Req_IsVar_RT', node, frame)
    elif kind in ('alias', 'class', 'function', 'define', 'check'):
        return
    elif kind == 'assign':
        return self.dispatch('Req_Assign_RT', node, frame)
    elif kind == 'print':
        return self.dispatch('Req_Print_RT', node, frame)
    elif kind == 'evaluate':
        return self.dispatch('Req_Evaluate_RT', node, frame)
    elif kind == 'return':
        return self.dispatch('Req_Return_RT', node, frame)
    elif kind == 'require':
        return self.dispatch('Req_Require_RT', node, frame)
    elif kind == 'if':
        return self.dispatch('Req_If_RT', node, frame)
    elif kind == 'while':
        return self.dispatch('Req_While_RT', node, frame)
    elif kind == 'match':
        return self.dispatch('Req_Match_RT', node, frame)
    else:
        raise XError(f'Unimplemented runtime statement {kind}', stage='unsupported')
