import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from .bridge import Bridge
from .function_system import Functions
from .graph import LanguageError, Store
from .language import run
from .number_system import Numbers
from .type_system import Types


class IndependentSystemsTests(unittest.TestCase):
    def test_numbers_without_types_or_functions(self):
        numbers = Numbers(Store())
        self.assertEqual(numbers.compute("*", 6, 7), 42)
        self.assertEqual(numbers.compute("//", -7, 3), -3)
        for value in (True, "3", 1 << 4096):
            with self.subTest(value=type(value)), self.assertRaises(LanguageError):
                numbers.literal(value)
        with self.assertRaisesRegex(LanguageError, "zero"):
            numbers.compute("//", 1, 0)
        with self.assertRaisesRegex(LanguageError, "Unknown"):
            numbers.compute("?", 1, 2)

    def test_types_without_numbers_or_functions(self):
        store = Store()
        types = Types(store)
        types.declare("Animal")
        types.declare("Plant")
        unknown = store.add("external", "opaque")
        types.assert_type(unknown, "Animal")
        types.require(unknown, "Animal")
        with self.assertRaisesRegex(LanguageError, "Type mismatch"):
            types.assert_type(unknown, "Plant")
        with self.assertRaisesRegex(LanguageError, "Unknown type"):
            types.require_type("Int")
        with self.assertRaisesRegex(LanguageError, "duplicate"):
            types.declare("Animal")

    def test_functions_pass_opaque_strings_without_types_or_arithmetic(self):
        functions = Functions(Store())
        parameter = functions.parameter("anything")
        identity = functions.define((parameter,), parameter)
        result = functions.apply(identity, ("hello",), lambda body, frame: frame[body])
        self.assertEqual(result, "hello")
        with self.assertRaisesRegex(LanguageError, "count"):
            functions.apply(identity, (), lambda body, frame: frame[body])
        with self.assertRaisesRegex(LanguageError, "Duplicate"):
            functions.define((parameter, parameter), parameter)

    def test_core_subsystems_import_with_other_two_blocked(self):
        for system in ("number_system", "type_system", "function_system"):
            peers = [f"bridges.{name}" for name in
                     ("number_system", "type_system", "function_system") if name != system]
            script = f"""
import importlib.abc
import sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if any(fullname == p or fullname.startswith(p + '.') for p in {peers!r}):
            raise ImportError('Peer subsystem imported: ' + fullname)
sys.meta_path.insert(0, Block())
__import__('bridges.{system}')
"""
            with self.subTest(system=system):
                result = subprocess.run([sys.executable, "-c", script], capture_output=True,
                                        text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_shared_graph_has_no_system_imports(self):
        path = Path(__file__).with_name("graph.py")
        imports = [node.module for node in ast.walk(ast.parse(path.read_text()))
                   if isinstance(node, ast.ImportFrom)]
        self.assertFalse(any(name and ("system" in name or "bridge" in name) for name in imports))

    def test_repeated_arguments_keep_one_physical_target(self):
        store = Store()
        numbers = Numbers(store)
        x = numbers.literal(3)
        z = numbers.operation("+", x, x)
        self.assertEqual(store.descriptions[z].arguments, (x, x))
        self.assertEqual(json.loads(z.value)["argumentSlots"], [0, 0])
        snapshot = store.snapshot()
        self.assertIn(z, snapshot.node_order)

    def test_cross_store_references_reject(self):
        first, second = Store(), Store()
        alien = first.add("external", "value")
        with self.assertRaisesRegex(LanguageError, "earlier nodes"):
            second.add("external", "reference", (alien,))


class BridgeTests(unittest.TestCase):
    def test_number_type_bridge_is_explicit(self):
        bridge = Bridge()
        untyped = bridge.numbers.literal(3)
        typed = bridge.literal(4)
        with self.assertRaisesRegex(LanguageError, "unclassified"):
            bridge.operation("+", untyped, typed)
        bridge.types.assert_type(untyped, "Int")
        self.assertEqual(bridge.evaluate(bridge.operation("+", untyped, typed)), 7)

    def test_function_type_bridge_checks_argument_and_body(self):
        bridge = Bridge()
        bridge.types.declare("Token")
        x = bridge.parameter("x", "Token")
        identity = bridge.define((x,), x, "Token")
        with self.assertRaisesRegex(LanguageError, "expected Token"):
            bridge.application(identity, (bridge.literal(1),))
        with self.assertRaisesRegex(LanguageError, "expected Int"):
            bridge.define((x,), x, "Int")
        with self.assertRaisesRegex(LanguageError, "expected Int"):
            bridge.operation("+", x, bridge.literal(1))

    def test_bridge_does_not_invent_runtime_for_opaque_values(self):
        bridge = Bridge()
        unknown = bridge.store.add("external", "value")
        with self.assertRaisesRegex(LanguageError, "No evaluation bridge"):
            bridge.evaluate(unknown)

    def test_evaluation_limit(self):
        bridge = Bridge()
        expression = bridge.literal(0)
        for _ in range(70):
            expression = bridge.operation("+", expression, bridge.literal(1))
        with self.assertRaisesRegex(LanguageError, "limit"):
            bridge.evaluate(expression)


class LanguageTests(unittest.TestCase):
    def test_example(self):
        result = run(Path(__file__).with_name("example.bridge").read_text())
        self.assertEqual(result.output, (26, 20, -3))
        self.assertEqual(result.variables, {"offset": 10, "result": 26})
        self.assertTrue(any("function/type" in item for item in result.bridge_trace))
        self.assertTrue(any("number/type" in item for item in result.bridge_trace))
        self.assertTrue(any("function/number" in item for item in result.bridge_trace))

    def test_same_parameter_spelling_has_distinct_identity(self):
        result = run("fn first(x:Int)->Int=x+1\nfn second(x:Int)->Int=first(x)*x\nprint second(4)")
        self.assertEqual(result.output, (20,))

    def test_immutable_globals_and_parameter_shadowing(self):
        result = run("let x=10\nfn f(x:Int)->Int=x+1\nprint f(2)\nprint x")
        self.assertEqual(result.output, (3, 10))

    def test_nominal_identity_needs_no_function_type_or_arithmetic(self):
        result = run("type Token\nfn identity(x:Token)->Token=x")
        self.assertEqual(result.output, ())

    def test_zero_parameter_function(self):
        self.assertEqual(run("fn answer()->Int=42\nprint answer()").output, (42,))

    def test_invalid_programs_are_explicit_errors(self):
        cases = [
            ("let x = true", "Unknown value"),
            ("let x = True", "Unsupported expression"),
            ("let x=1\nlet x=2", "Duplicate declaration"),
            ("fn f(x:Int,x:Int)->Int=x", "Duplicate parameter"),
            ("fn f(x:Missing)->Int=1", "Unknown type"),
            ("fn f(x:Int)->Int=x\nprint f()", "count"),
            ("type Token\nfn f(x:Token)->Token=x\nprint f(3)", "expected Token"),
            ("type Token\nfn f(x:Token)->Int=x+1", "expected Int"),
            ("fn f(x:Int)->Int=f(x)", "Unknown function"),
            ("print x\nlet x=1", "Unknown value"),
            ("print __import__('os')", "Unknown function"),
            ("print (1).__class__", "Unsupported expression"),
            ("print 2 ** 3", "Unsupported expression"),
            ("let x = (", "Invalid expression"),
            ("let x = 1\nx = 2", "Expected"),
            ("print 1 // 0", "division by zero"),
        ]
        for source, message in cases:
            with self.subTest(source=source), self.assertRaisesRegex(LanguageError, message):
                run(source)

    def test_resource_limits(self):
        with self.assertRaisesRegex(LanguageError, "32000"):
            run(" " * 32001)
        with self.assertRaisesRegex(LanguageError, "Expression limit"):
            run("print " + "+".join(["1"] * 110))
        with self.assertRaisesRegex(LanguageError, "4096 bits"):
            run("let x=" + "9" * 1300)

    def test_cli_and_failed_cli(self):
        with tempfile.TemporaryDirectory(prefix="bridges-systems-") as directory:
            path = Path(directory) / "input.bridge"
            for source, status in (("print 2+3", 0), ("print 1//0", 1)):
                path.write_text(source)
                result = subprocess.run([sys.executable, "-m", "bridges", str(path), "--trace"],
                                        capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, status, result.stderr)
                if status == 0:
                    self.assertEqual(json.loads(result.stdout)["output"], [5])
                else:
                    self.assertIn("division by zero", result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
