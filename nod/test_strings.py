import json
import unittest

from .language import LanguageError, MAX_STRING, export_program, parse, run_source, tokenize
from .runtime import World
from .type_terms import DataType


class NativeScalarViewTests(unittest.TestCase):
    def test_plain_and_type_only_native_annotations_are_identical(self):
        for name, value in (("Int", "123"), ("Bool", "true"), ("Float", "1.3"), ("String", '"text"')):
            with self.subTest(name=name):
                result = run_source("package main {" + (f"{name} plain={value};@@{name} explicit={value};") + "\n}")
                self.assertEqual(result["variables"]["plain"], result["variables"]["explicit"])
                self.assertEqual(result["variableViews"]["plain"], result["variableViews"]["explicit"])
                self.assertEqual(result["variableViews"]["plain"], {
                    "type": name, "semanticType": name, "layout": None, "typeOnly": True,
                })

    def test_normalization_and_aliases_canonicalize_scalar_erasure(self):
        world = World(parse('package main {Int n=1;\n}'), {})
        module, node = world.entry, world.entry.program.final
        for name in ("Int", "Bool", "Float", "String"):
            self.assertEqual(
                world.normalize_type(module, node, DataType(name, erased=True)),
                world.normalize_type(module, node, DataType(name)),
            )
        result = run_source('package main {class Types{public TypeAlias Text=@@String;}Types.Text text="ok";String plain=text;\n}')
        self.assertEqual(result["variableViews"]["text"], result["variableViews"]["plain"])

    def test_plain_and_erased_function_signatures_work_in_both_directions(self):
        result = run_source('package main {\n            class Functions {\n                TypeAlias Plain = String -> String;\n                TypeAlias Erased = @@String -> @@String;\n            }\n            static func Functions.plain(String s) String { return s+"!"; }\n            static func Functions.erased(@@String s) @@String { return s+"?"; }\n            static func Functions.applyPlain(Plain f,String s) String { return f(s); }\n            static func Functions.applyErased(Erased f,@@String s) @@String { return f(s); }\n            print(Functions.applyPlain(Functions.erased,"a"));\n            print(Functions.applyErased(Functions.plain,"b"));\n            @@Bool flag=true;\n            print(flag && !false);\n        \n}')
        self.assertEqual(result["output"], ["a?", "b!", "true"])
        functions = {fn["name"]: fn for fn in result["functions"]}
        self.assertEqual(functions["Functions.plain"]["parameters"], functions["Functions.erased"]["parameters"])
        self.assertEqual(functions["Functions.plain"]["returns"], functions["Functions.erased"]["returns"])

    def test_class_layout_views_are_not_erased_by_scalar_canonicalization(self):
        result = run_source('package main {class Box{Int n;}Box x=Box{n:2};@@Box erased=x;print(x.n);\n}')
        self.assertEqual(result["variableViews"]["x"]["layout"], "Box")
        self.assertIsNone(result["variableViews"]["erased"]["layout"])
        with self.assertRaisesRegex(LanguageError, "type-only @@"):
            run_source('package main {class Box{Int n;}Box x=Box{n:2};@@Box erased=x;print(erased.n);\n}')
        with self.assertRaises(LanguageError):
            run_source('package main {Int@Int x=1;\n}')


class StringTests(unittest.TestCase):
    def reject(self, source, stage="type", message=None):
        with self.assertRaises(LanguageError) as caught:
            run_source(source)
        self.assertEqual(caught.exception.stage, stage)
        if message:
            self.assertIn(message, caught.exception.message)
        return caught.exception

    def test_literals_concatenation_and_value_equality(self):
        result = run_source('package main {\n            String a="hello";\n            @@String b=a+" world";\n            print(b);print(b=="hello world");print(a!=b);print("a"+"b"=="ab");\n        \n}')
        self.assertEqual(result["output"], ["hello world", "true", "true", "true"])
        self.assertEqual(result["variables"]["b"], "hello world")
        self.assertEqual(result["objects"], [])

    def test_json_escapes_unicode_and_raw_token_bytes(self):
        value = '"\\\n\t\r\b\f/' + chr(0) + chr(0x03BB) + chr(0x1F600)
        literal = json.dumps(value, ensure_ascii=True)
        result = run_source("package main {" + (f"String s={literal};print(s);") + "\n}")
        self.assertEqual(result["output"], [value])
        self.assertEqual(result["variables"]["s"], value)
        tokens = [node for node in result["nodes"] if node["kind"] == "STRING"]
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0]["text"], literal)
        self.assertEqual(tokens[0]["value"], list(literal.encode("utf-8")))
        raw = json.dumps(chr(0x03BB), ensure_ascii=False)
        self.assertEqual(run_source("package main {" + (f"print({raw});") + "\n}")["output"], [chr(0x03BB)])

    def test_comment_text_and_delimiters_inside_strings_are_data(self):
        source = 'package main {String s="// not a comment { ( ) }";print(s); // real comment\n}'
        result = run_source(source)
        self.assertEqual(result["output"], ["// not a comment { ( ) }"])
        self.assertEqual(run_source("package main {" + ('print("' + "(" * 81 + '");') + "\n}")["output"], ["(" * 81])
        self.assertEqual(run_source('package main {print("quote: \\"");\n}')["output"], ['quote: "'])

    def test_invalid_literals_are_explicit_tokenizer_errors(self):
        for literal in ('"unterminated', '"line\nbreak"', r'"\q"', r'"\uZZZZ"', r'"\uD800"', r'"\uDC00"'):
            with self.subTest(literal=literal):
                self.reject("package main {" + (f"String s={literal};") + "\n}", "tokenizer")
        error = self.reject('package main {Int n=1;\nString s="\\q";\n}', "tokenizer", "Invalid String literal")
        self.assertEqual((error.line, error.column), (2, 10))

    def test_tokenize_and_parse_both_validate_string_escapes(self):
        for build in (tokenize, parse):
            with self.assertRaisesRegex(LanguageError, "Invalid String literal"):
                build(r'print("\q");')
        source = 'package main {String s="a\\nb";\n}'
        lexical, syntax = tokenize(source), parse(source)
        self.assertEqual(
            [(node.value, lexical.description(node).kind) for node in lexical.tokens],
            [(node.value, syntax.description(node).kind) for node in syntax.tokens],
        )
        self.assertTrue(any(node["kind"] == "string" for node in export_program(syntax)["nodes"]))

    def test_defaults_const_and_class_fields_preserve_string_values(self):
        result = run_source('package main {\n            String empty;const @@String fixed;\n            class Text { String value; }\n            Text x;print(x);print(empty==fixed);\n            x.value="original";\n            Text copied=x.Copy();copied.value="changed";\n            print(x.value);print(copied.value);\n        \n}')
        self.assertEqual(result["output"], ['Text{value: ""}', "true", "original", "changed"])
        self.assertEqual(result["variables"]["empty"], "")
        self.assertEqual(result["variables"]["fixed"], "")
        self.reject('package main {const String s="a";s="b";\n}', message="const")

    def test_typed_nil_uses_empty_string_defaults(self):
        result = run_source('package main {\n            class Text { String value; }\n            Text shared=nil;Text alias=nil;\n            print(shared.value=="");shared.value="shared";print(alias.value);\n            Text fresh;print(fresh.value=="");\n        \n}')
        self.assertEqual(result["output"], ["true", "shared", "true"])

    def test_constructor_field_const_and_function_parameter_types(self):
        result = run_source('package main {\n            class Text { const @@String value; }\n            constructor func Text(String s) Text { this.value=s; }\n            class Functions {}\n            static func Functions.echo(@@String s) String { return s; }\n            Text text=Text("value");print(Functions.echo(text.value));\n        \n}')
        self.assertEqual(result["output"], ["value"])
        self.reject('package main {class Text{const String s;}constructor func Text(String s) Text{this.s=s;}Text t=Text("a");t.s="b";\n}', message="const")
        self.reject('package main {class Text{String s;}constructor func Text(Int s) Text{this.s=s;}\n}', message="Expected String")

    def test_string_is_a_native_type_but_not_a_proposition_or_numeric_type(self):
        result = run_source('package main {check String:Type;\n}')
        self.assertEqual(result["theory"]["reports"][0]["type"], "Sort(1)")
        for expression in ('"a"-"b"', '"a"*"b"', '"a"/"b"', '"a"<"b"', '!"a"', '"a"+1', '1+"a"', '"a"==1'):
            with self.subTest(expression=expression):
                self.reject("package main {" + (f"print({expression});") + "\n}")
        for source in ('package main {Int n="1";\n}', 'package main {Bool b="true";\n}', 'package main {Float f="1.3";\n}', 'package main {String s=1;\n}', 'package main {String s=nil;\n}', 'package main {if("x"){}\n}', 'package main {print(String(1));\n}'):
            self.reject(source)

    def test_string_metadata_and_const_defaults_normalize_consistently(self):
        source = 'package main {\n            class Tagged { const String text; }\n            constructor func Tagged(String text) Tagged@Prop { this.text=text; }\n            const String empty;\n            const Tagged@Prop Blank=Tagged(empty);\n            const Tagged@Prop P=Tagged("a"+"b");\n            const Tagged@Prop Q=Tagged("ab");\n            print(Blank.text);print(P==Q);print(P.text);print(P);\n        \n}'
        result = run_source(source)
        self.assertEqual(result["output"], ["", "true", "ab", 'Tagged(text=("a" + "b"))'])
        self.assertEqual(len(result["generatedPropositions"]), 2)

    def test_strings_can_be_stable_named_contract_arguments(self):
        result = run_source('package main {\n            class Functions:Sort(2) { TypeAlias Choose=((label:String)->Type); }\n            static func Choose Functions.choose { return String; }\n            const String label="text";\n            const Type selected=Functions.choose(label);\n            selected value="ok";\n            print(value);\n        \n}')
        self.assertEqual(result["output"], ["ok"])

    def test_string_size_limit_measures_actual_characters(self):
        source = 'package main {String s="x";Int i=0;while(i<15){s=s+s;i=i+1;}\n}'
        self.reject(source, "runtime", f"String exceeds {MAX_STRING} characters")
        prefix = 'package main {String s="x";Int i=0;while(i<14){s=s+s;i=i+1;}\n}'
        result = run_source(prefix)
        self.assertEqual(len(result["variables"]["s"]), 16384)
        exact = "package main {" + (f'String s="{125 * "x"}";Int i=0;while(i<8){{s=s+s;i=i+1;}}') + "\n}"
        result = run_source(exact)
        self.assertEqual(len(result["variables"]["s"]), MAX_STRING)
        self.reject(exact.removesuffix("\n}") + 's=s+"x";\n}', "runtime", f"String exceeds {MAX_STRING} characters")

    def test_static_string_limit_matches_runtime_limit(self):
        source = (
            'class Tagged{const String text;}'
            'constructor func Tagged(String text) Tagged@Prop{this.text=text;}'
            f'const String s0="{125 * "x"}";'
            + "".join(f"const String s{i}=s{i-1}+s{i-1};" for i in range(1, 9))
        )
        result = run_source("package main {" + (source + "const Tagged@Prop P=Tagged(s8);") + "\n}")
        self.assertEqual(len(result["variables"]["s8"]), MAX_STRING)
        self.reject(
            "package main {" + (source + 'const Tagged@Prop P=Tagged(s8+"x");') + "\n}",
            message=f"Type-level String exceeds {MAX_STRING} characters",
        )
