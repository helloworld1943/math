import unittest
from pathlib import Path

from .language import LanguageError, parse, run_source


TRUTH = """
public class Functions{public TypeAlias Unary =Int->Int;}

class Truth : Prop {}
constructor func Truth.intro() Truth {}
"""

ANY = TRUTH + """
class AnyInput : Sort(2) {
    const A : Type;
    TypeAlias B = A -> Prop;
    const b : B;
    TypeAlias H = ((x : A) -> b(x));
    const h : H;
}
class Any : Prop {
    const A : SortU;
    TypeAlias B = A -> Prop;
    const b : B;
    TypeAlias H = ((x : A) -> b(x));
    const h : H;
}
constructor func Any.intro(input:AnyInput) Any {
    this.A = input.A;
    this.b = input.b;
    this.h = input.h;
}
static func Functions.predicate(x:Int) Prop { return Truth; }
static func Functions.evidence(x:Int) Truth { return Truth.intro(); }
"""

BOX = """
public class Functions{public TypeAlias Unary =Int->Int;}

class BoxInput : Sort(2) { const A:Type; value:A; }
class Box : Sort(2) { const A:Type; value:A; }
constructor func Box.make(input:BoxInput) Box { this.A=input.A; this.value=input.value; }
"""


class DependentClassTests(unittest.TestCase):
    def test_pi_is_not_a_native_keyword(self):
        self.assertEqual(self.output('package main {Int Pi=3;print(Pi);\n}'), ["3"])
        program = parse('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nstatic func Functions.f(x:Int, callback:Functions.Unary) Int{return callback(x);}\n}')
        self.assertFalse(any(info.kind == "pi_term" for info in program.descriptions.values()))
        self.reject('package main {check Pi(x:Int)=>Int;\n}', stage="syntax")

    def output(self, source):
        return run_source(source)["output"]

    def reject(self, source, text=None, stage="type", packages=None):
        with self.assertRaises(LanguageError) as caught:
            run_source(source, packages)
        self.assertEqual(caught.exception.stage, stage)
        if text is not None:
            self.assertIn(text, caught.exception.message)

    def test_colon_fields_parameters_and_const_metadata(self):
        program = parse('package main {\n            class Box : Sort(2) { const A:Sort(1); value:A; }\n            constructor func Box.make(A:Sort(1), value:A) Box {\n                this.A=A;this.value=value;\n            }\n        \n}')
        class_spec = program.items()[0]
        children = program.description(class_spec).children
        self.assertEqual(program.description(children[1]).kind, "class_sort_level")
        bindings = [program.binding(node) for node in children[2:]]
        self.assertEqual([(name, const) for _, name, const, _ in bindings], [("A", True), ("value", False)])
        self.assertEqual(program.description(program.items()[1]).kind, "constructor")

    def test_named_unnamed_and_colon_parameters(self):
        self.assertEqual(self.output('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\n\n            static func Functions.inc(x:Int) Int { return x+1; }\n            static func Functions.apply(x:Int, f:Functions.Unary) Int { return f(x); }\n            static func Functions.ignore(Int, f:Functions.Unary){ print(f(2)); }\n            print(Functions.apply(3,Functions.inc));Functions.ignore(100,Functions.inc);\n            static func Functions.identity(Int x) Int { return x; } print(Functions.identity(9));\n        \n}'), ["4", "3", "9"])
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nstatic func Functions.f(x:Int,x:Bool){}\n}', "Duplicate")
        self.reject('package main {class X{const Type:Sort(1);}\n}', "Reserved field")
        self.reject('package main {class X{Int Copy;}\n}', "Reserved field")
        self.reject('package main {print((fun(Type:Type)=>Type)(Int));\n}', stage="tokenizer")

    def test_first_class_function_variables_fields_and_named_implementations(self):
        self.assertEqual(self.output('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\n\n            static func Functions.inc(x:Int) Int{return x+1;}\n            const Int->Int f=Functions.inc;\n            class Holder{const callback:Functions.Unary;}\n            const Holder h=Holder{callback:f};\n            print(h.callback(5));\n            static func Functions.apply(x:Int,f:Functions.Unary) Int{return f(x);}\n            static func Functions.double(Int x) Int{return x*2;}\n            print(Functions.apply(3,Functions.double));\n            print(Functions.inc(4));\n        \n}'), ["6", "6", "5"])
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nstatic func Functions.use(f:Bool->Bool) Int{return f(3);}\n}', "simple names")
        self.reject('package main {Int->Int f;\n}', "initializer")

    def test_arrow_is_right_associative_and_can_return_function_values(self):
        self.assertEqual(self.output('package main {\n            class Operations{TypeAlias Add =((x:Int)->(y:Int)->Int);}\n            static func Add Operations.add{return x+y;}\n            const Int->Int->Int f=Operations.add;\n            print(f(3)(4));print(f(5,6));\n        \n}'), ["7", "11"])
        self.assertEqual(self.output('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\n\n            static func Functions.add(x:Int,y:Int) Int{return x+y;}\n            const Int->Int->Int f=Functions.add;\n            const Int->Int g=f(3);print(g(4));print(f(5,6));\n        \n}'), ["7", "11"])
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nstatic func Functions.f() Int{return 1;}Int x=Functions.f;\n}', "Expected Int")

    def test_function_interfaces_package_dependencies_in_classes(self):
        self.assertEqual(self.output('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\n\n            class Box:Sort(2){const A:Type;value:A;}\n            static func Functions.identity(Box input) Box{return input;}\n            const Box numbers=Box{A:Int,value:5};\n            const Box flags=Box{A:Bool,value:true};\n            const Box output=Functions.identity(numbers);print(output.value);\n            const Box boolOutput=Functions.identity(flags);print(boolOutput.value);\n        \n}'), ["5", "true"])
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nstatic func Functions.identity(A:SortU,x:A) A{return x;}\n}', "non-dependent")
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nstatic func Functions.identity(A:Type,Int x) A{return x;}\n}', "non-dependent")
        self.reject('package main {SortU all=SortU;\n}', "not a first-class")

    def test_type_producing_functions_reduce_without_runtime_effects(self):
        self.assertEqual(self.output('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\n\n            static func Functions.IdType(A:Type) Type{return A;}\n            const Type Alias=Functions.IdType(Int);\n            Alias x=5;print(x);\n            class Input{TypeAlias N =Functions.IdType(Int);}\n            static func Functions.consume(n:Input.N) Int{return n;}\n            print(Functions.consume(7));\n        \n}'), ["5", "7"])
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nstatic func Functions.bad() Type{print(1);return Int;}\n}', "pure single-return")
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nType t=Int;static func Functions.bad() Type{return t;}\n}', "must be const")
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nstatic func Functions.bad() Type{return 3;}\n}', "Expected")
        self.assertEqual(self.output('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\n\n            static func Functions.arrow(Type A) Type{return A->A;}\n            const Type F=Functions.arrow(Int);print(F);\n            class Identity{TypeAlias H =((x:Int)->Int);}\n            static func H Identity.id{return x;}\n            const F identity=Identity.id;print(identity(3));\n        \n}'), ["(Int -> Int)", "3"])
        self.assertEqual(self.output('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\n\n            static func Functions.arrow(Type A,Type B) Type{return A->B;}\n            const Type->Type->Type full=Functions.arrow;\n            const Type->Type resultType=full(Int);\n            const Type F=resultType(Int);\n            class Identity{TypeAlias H =((x:Int)->Int);}\n            static func H Identity.id{return x;}\n            const F identity=Identity.id;print(identity(3));\n        \n}'), ["3"])

    def test_type_dependency_rejects_mutable_value_and_accepts_const(self):
        type_function = "\npublic class Functions{public TypeAlias Unary =Int->Int;}\nstatic func Functions.fixed(n:Int) Type{return Int;}"
        self.reject("package main {" + (type_function + "Int n=3;Functions.fixed(n) x=1;") + "\n}", "must be const")
        self.assertEqual(self.output("package main {" + (type_function + "const Int n=3;Functions.fixed(n) x=5;print(x);") + "\n}"), ["5"])
        self.assertEqual(self.output('package main {const Type A=Int;class X{value:A;}X x=X{value:3};print(x.value);\n}'), ["3"])
        self.assertEqual(self.output('package main {const Type A=Int;class X{value:A;}X x;X y=nil;print(x.value);print(y.value);\n}'), ["0", "0"])
        self.reject('package main {const A A=Int;class X{value:A;}\n}', "Cyclic dependency")
        self.reject('package main {const SortU A=Sort(99);class X:Type{value:A;}\n}', "above class")
        from .runtime import World

        program = parse('package main {const Int n=3-5;\n}')
        world = World(program, {})
        world.check()
        declaration = world.entry.declarations["n"]
        symbol = world.symbol(world.entry, declaration.node, "n")
        self.assertEqual(world.normalize_static(world.entry, declaration.node, world.static_values[symbol]).value, -2)

    def test_const_binding_and_field_writes_rejected_through_aliases(self):
        for source in (
            'package main {const Int n=3;n=4;\n}',
            'package main {class C{const Int length;}C c=C{length:3};C alias=c;alias.length=4;\n}',
            'package main {class C{const Int length;}C c=nil;c.length=4;\n}',
            'package main {class C{const Int length;}C c=C{length:3};C d=c.Copy();d.length=4;\n}',
        ):
            with self.subTest(source=source):
                self.reject(source, "const")
        self.assertEqual(self.output('package main {class C{const Int length;Int spare;}C c=C{length:3};c.spare=9;print(c.spare);\n}'), ["9"])

    def test_const_paths_in_nested_dependent_fields(self):
        prefix = """
public class Functions{public TypeAlias Unary =Int->Int;}

            static func Functions.fixed(n:Int) Type{return Int;}
            class Config{const Int length;}
        """
        self.assertEqual(self.output("package main {" + (prefix + """
            class Buffer{const config:Config;data:Functions.fixed(config.length);}
            const Config c=Config{length:3};
            const Buffer b=Buffer{config:c,data:5};
            print(b.data);
        """) + "\n}"), ["5"])
        self.reject("package main {" + (prefix + "class Buffer{config:Config;data:Functions.fixed(config.length);}") + "\n}", "must be const")
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\n\n            static func Functions.fixed(n:Int) Type{return Int;}\n            class Config{Int length;}\n            class Buffer{const config:Config;data:Functions.fixed(config.length);}\n        \n}', "const through every alias")

    def test_mutable_reference_is_not_a_stable_type_path(self):
        prefix = "\npublic class Functions{public TypeAlias Unary =Int->Int;}\nstatic func Functions.fixed(n:Int) Type{return Int;}class Config{const Int length;}"
        self.reject("package main {" + (prefix + "Config c=Config{length:3};Functions.fixed(c.length) value=2;") + "\n}", "must be const")
        self.assertEqual(self.output("package main {" + (prefix + "const Config c=Config{length:3};Functions.fixed(c.length) value=2;print(value);") + "\n}"), ["2"])

    def test_const_can_freeze_a_snapshot_without_reading_it_during_type_checking(self):
        self.assertEqual(self.output('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\n\n            Int changing=3;const Int frozen=changing;changing=4;print(frozen);\n            class Config{const Int length;Int spare;}\n            Config original=Config{length:3};const Config snapshot=original;\n            original=Config{length:4};print(snapshot.length);\n            static func Functions.fixed(n:Int) Type{return Int;}\n            Functions.fixed(snapshot.length) value=5;print(value);\n        \n}'), ["3", "3", "5"])
        self.assertEqual(self.output('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\n\n            static func Functions.f(x:Int) Int{const Int original=x;x=x+1;return original;}\n            class Pair{const Int first;Int second;}\n            constructor func Pair.make(n:Int) Pair {this.first=n;n=n+1;this.second=n;}\n            Pair p=Pair.make(3);print(Functions.f(3));print(p.first);print(p.second);\n        \n}'), ["3", "3", "4"])

    def test_constructor_static_capture_does_not_require_mutable_payload_to_be_static(self):
        self.assertEqual(self.output("package main {" + ("""
        """ + BOX + """
            Int payload=5;const BoxInput input=BoxInput{A:Int,value:payload};
            const Box b=Box.make(input);
            Int extracted=b.value;print(extracted);
        """) + "\n}"), ["5"])

    def test_dependent_function_signatures_are_rejected_even_when_reducible(self):
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nstatic func Functions.id(A:SortU,x:A) A{A=Bool;return x;}\n}', "non-dependent")
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\n\n            static func Functions.fixed(n:Int) Type{return Int;}\n            static func Functions.f(n:Int,x:Functions.fixed(n)) Int{n=4;return x;}\n        \n}', "simple names")
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nclass Box:Sort(2){const A:Type;value:A;}static func Functions.get(Box b) b.A{return b.value;}\n}', "non-dependent")
        self.reject('package main {class Box:Sort(2){const A:Type;value:A;}func Box.get() this.A{return this.value;}\n}', "non-dependent")
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nconst Sort(2) H=(A:Type)->A;static func Functions.use(H h){}\n}', "non-dependent")
        self.assertEqual(self.output('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nstatic func Functions.f(x:Int) Int{x=x+1;return x;}print(Functions.f(2));\n}'), ["3"])

    def test_dependent_field_specialization_and_mutable_value_field(self):
        self.assertEqual(self.output('package main {\n            class Box:Sort(2){const A:Sort(1);value:A;}\n            const Box b=Box{A:Int,value:5};b.value=6;print(b.value);\n            const Box truth=Box{A:Bool,value:true};print(truth.value);\n        \n}'), ["6", "true"])
        self.reject('package main {class Box:Sort(2){const A:Sort(1);value:A;}const Box b=Box{A:Int,value:true};\n}', "Expected Int")
        self.reject('package main {class Box:Sort(2){const A:Sort(1);value:A;}const Box b=Box{A:Int,value:3};b.value=true;\n}', "Expected Int")
        self.reject('package main {class Box:Sort(2){A:Sort(1);value:A;}\n}', "must be const")

    def test_field_order_and_initializer_order_are_explicit(self):
        self.reject('package main {class Box{value:A;const A:SortU;}\n}', "Unknown")
        self.reject('package main {class Box:Sort(2){const A:Type;value:A;}const Box b=Box{value:3,A:Int};\n}', "declaration order")
        self.assertEqual(self.output('package main {class Box:Sort(2){const A:Type;value:A;}const Box b=Box{A:Int};print(b.value);\n}'), ["0"])
        self.assertEqual(self.output('package main {class Pair{Int a;Int b;}Pair p=Pair{b:2,a:1};print(p.a);print(p.b);\n}'), ["1", "2"])

    def test_constructor_builds_all_fields_and_returns_this_implicitly(self):
        result = run_source('package main {\n            class Pair{const Int first;Int second;}\n            constructor func Pair.make(first:Int,second:Int) Pair {this.first=first;this.second=second;}\n            Pair p=Pair.make(1,2);print(p.first);print(p.second);\n        \n}')
        self.assertEqual(result["output"], ["1", "2"])
        self.assertEqual(result["classes"][0]["constructors"], ["make"])
        self.assertIn("first", result["objects"][0]["constFields"])

    def test_multiple_constructors_and_explicit_return_this(self):
        self.assertEqual(self.output('package main {\n            class X{Int n;}\n            constructor func X.first() X {this.n=1;return this;}\n            constructor func X.second() X {this.n=2;}\n            print(X.first().n);print(X.second().n);\n        \n}'), ["1", "2"])

    def test_unnamed_constructor_returns_its_owning_type(self):
        result = run_source('package main {\n            class Box{const Int value;}\n            constructor func Box(Int value) Box {this.value=value;}\n            Box b=Box(5);print(b.value);\n        \n}')
        self.assertEqual(result["output"], ["5"])
        function = next(fn for fn in result["functions"] if fn["name"] == "Box")
        self.assertTrue(function["constructor"])
        self.assertTrue(function["unnamed"])
        self.assertFalse(function["generator"])
        self.assertEqual(function["returns"], "Box")
        self.assertEqual(result["classes"][0]["constructors"], ["(unnamed)"])
        self.assertTrue(any(node.get("unnamed") for node in result["nodes"]))

    def test_named_and_unnamed_constructors_can_coexist(self):
        self.assertEqual(self.output('package main {\n            class X{Int n;}\n            constructor func X(n) X{this.n=n;return this;}\n            constructor func X.special() X {this.n=9;}\n            print(X(3).n);print(X.special().n);\n        \n}'), ["3", "9"])

    def test_unnamed_constructor_can_be_empty_or_schema_dependent(self):
        self.assertEqual(self.output('package main {\n            class Empty{}\n            constructor func Empty() Empty {}\n            Empty a=Empty();Empty b=Empty();print(a==b);\n            class Box:Sort(2){const A:Type;value:A;}\n            constructor func Box(A,value) Box {this.A=A;this.value=value;}\n            const Box box=Box(Int,4);print(box.value);\n        \n}'), ["false", "4"])

    def test_unnamed_constructor_is_unique_and_not_inferred_from_named_ones(self):
        self.reject('package main {class X{}constructor func X() X {}constructor func X() X {}\n}', "Duplicate unnamed constructor")
        self.reject('package main {class X{Int n;}constructor func X(n) X {this.n=n;}constructor func X() X {this.n=0;}\n}', "Duplicate unnamed constructor")
        self.reject('package main {class X{}constructor func X.make() X {}X x=X();\n}', "No unnamed constructor")
        self.assertEqual(self.output('package main {class X{}class Y{}constructor func X() X {}constructor func Y() Y {}X x=X();Y y=Y();\n}'), [])

    def test_unnamed_constructor_checks_arguments_and_complete_initialization(self):
        self.reject('package main {class X{Int n;}constructor func X(n) X {this.n=n;}X x=X();\n}', "'X' expects 1 arguments")
        self.reject('package main {class X{Int n;}constructor func X(n) X {this.n=n;}X x=X(true);\n}', "Expected Int")
        self.reject('package main {class X{Int n;}constructor func X() X {}\n}', "uninitialized")
        self.reject('package main {class X{Int a;Int b;}constructor func X(a,b) X {this.b=b;this.a=a;}\n}', "before")
        self.reject('package main {class X{Int n;}constructor func X(n) X {return this;}\n}', "unfinished")

    def test_unnamed_constructor_does_not_restore_automatic_creation(self):
        prefix = "class X{const Int n;}constructor func X() X {this.n=3;}"
        for suffix in ("X x;", "X x=nil;", "X x=X(nil);", "X x=X{};", "X x=X();X y=x.Copy();"):
            with self.subTest(suffix=suffix):
                self.reject("package main {" + (prefix + suffix) + "\n}")
        self.assertEqual(self.output("package main {" + (prefix + "func X.Copy() X{return X();}X x=X();print(x.Copy().n);") + "\n}"), ["3"])

    def test_unnamed_constructor_keeps_visibility_and_package_ownership(self):
        package = 'package a {public class X{public Int n;}public constructor func X(n) X {this.n=n;}\n}'
        self.assertEqual(run_source('package main {import a;a.X x=a.X(4);print(x.n);\n}', {"a": package})["output"], ["4"])
        self.reject('package main {import a;a.X x=a.X(4);\n}', "Private", packages={"a": package.replace("public constructor func", "constructor func")})
        self.reject('package main {import a;constructor func a.X(n) a.X {this.n=n;}\n}', "class's package", packages={"a": 'package a {public class X{public Int n;}\n}'})

    def test_unnamed_constructor_evaluates_arguments_once_in_order(self):
        self.assertEqual(self.output('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\n\n            Int count=0;\n            static func Functions.next() Int{count=count+1;return count;}\n            class Pair{Int first;Int second;}\n            constructor func Pair(first,second) Pair {this.first=first;this.second=second;}\n            Pair p=Pair(Functions.next(),Functions.next());\n            print(p.first);print(p.second);print(count);\n        \n}'), ["1", "2", "2"])

    def test_unnamed_constructor_accepts_nil_as_an_argument_not_an_owner_bypass(self):
        self.assertEqual(self.output('package main {\n            class Inner{Int n;}\n            class Outer{Inner child;}\n            constructor func Outer(child) Outer {this.child=child;}\n            Outer x=Outer(nil);print(x.child==Inner(nil));\n        \n}'), ["true"])

    def test_constructor_must_be_in_declaring_package(self):
        self.reject('package main {import a;constructor func a.X.make() a.X {}\n}', "class's package",
                    packages={"a": 'package a {public class X{}\n}'})

    def test_constructor_only_creation_no_literal_default_nil_or_implicit_copy(self):
        prefix = "class X{Int n;}constructor func X.make() X {this.n=1;}"
        for suffix in ("X x;", "X x=nil;", "X x=X(nil);", "X x=X{n:1};",
                       "X x=X{};", "X x=X.make();X copy=x.Copy();"):
            with self.subTest(suffix=suffix):
                self.reject("package main {" + (prefix + suffix) + "\n}", "constructor" if "Copy" not in suffix else "checked Copy")
        self.assertEqual(self.output('package main {\n            class X{const Int n;}\n            constructor func X.make(Int n) X {this.n=n;}\n            func X.Copy() X{return X.make(this.n);}\n            X x=X.make(3);X copy=x.Copy();print(copy.n);print(x==copy);\n        \n}'), ["3", "false"])

    def test_implicit_field_defaults_do_not_bypass_controlled_type(self):
        prefix = "class X{Int n;}constructor func X.make() X {this.n=1;}class Outer{X child;}"
        self.reject("package main {" + (prefix + "Outer x;") + "\n}", "constructor")
        self.reject("package main {" + (prefix + "Outer x=Outer{};") + "\n}", "constructor")
        self.assertEqual(self.output("package main {" + (prefix + "Outer x=Outer{child:X.make()};print(x.child.n);") + "\n}"), ["1"])

    def test_constructor_definite_initialization_and_order(self):
        for source, message in (
            ('package main {class X{Int a;Int b;}constructor func X.make() X {this.a=1;}\n}', "uninitialized"),
            ('package main {class X{Int a;Int b;}constructor func X.make() X {this.b=2;this.a=1;}\n}', "before"),
            ('package main {class X{Int a;}constructor func X.make() X {this.a=true;}\n}', "Expected Int"),
            ('package main {class X{const Int a;}constructor func X.make() X {this.a=1;this.a=2;}\n}', "already initialized"),
            ('package main {class X{Int a;}constructor func X.make() X {print(this.a);this.a=1;}\n}', "before initialization"),
        ):
            with self.subTest(source=source):
                self.reject(source, message)

    def test_unfinished_constructor_cannot_escape(self):
        for source in (
            'package main {class X{Int a;}constructor func X.make() X {return this;}\n}',
            'package main {class X{Int a;}constructor func X.make() X {X alias=this;this.a=1;}\n}',
            'package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nclass X{Int a;}static func Functions.consume(x:X) Int{return 1;}constructor func X.make() X {Functions.consume(this);this.a=1;}\n}',
            'package main {class X{Int a;}constructor func X.make() X {return X{a:1};}\n}',
            'package main {class X{Int a;}constructor func X.make() X {this.a=1;return X(nil);}\n}',
        ):
            with self.subTest(source=source):
                self.reject(source)

    def test_constructor_branching_only_after_complete_initialization(self):
        self.reject('package main {class X{Int n;}constructor func X.make(b:Bool) X {if(b){this.n=1;}else{this.n=2;}}\n}', "before branching")
        self.assertEqual(self.output('package main {\n            class X{Int n;}\n            constructor func X.make(b:Bool) X {this.n=1;if(b){return this;}return this;}\n            print(X.make(true).n);\n        \n}'), ["1"])

    def test_dependent_constructor_result_can_be_used_at_its_specialized_type(self):
        self.assertEqual(self.output("package main {" + (BOX + """
            const BoxInput input=BoxInput{A:Int,value:3};
            const Box b=Box.make(input);
            print(b.value);b.value=4;print(b.value);
        """) + "\n}"), ["3", "4"])
        self.reject("package main {" + (BOX + """
            const BoxInput input=BoxInput{A:Int,value:true};
            const Box b=Box.make(input);
        """) + "\n}", "Expected Int")

    def test_class_sort_bounds_and_native_sortu_marker(self):
        self.reject('package main {class X:Int{}\n}', "sort must be")
        self.reject('package main {class Box:Type{const A:Type;}\n}', "above class")
        self.reject('package main {class Box:Sort(2){const A:Type;}const Box b=Box{A:Type};\n}', "Expected Sort(1)")
        self.assertEqual(self.output('package main {class Box:Sort(2){const A:SortU;}const Box b=Box{A:Int};print(b.A);\n}'), ["Int"])
        self.reject('package main {class Box:Type{const A:SortU;}const Box b=Box{A:Int};\n}', "above class")
        self.reject('package main {class Box:Sort(2){const A:SortU;}constructor func Box.make(A:SortU) Box {this.A=A;}\n}', "bounded universe")
        self.reject('package main {class Box:Sort(2){const A:Type;}Box b=nil;\n}', "automatic default")
        self.reject('package main {class Holder{Int->Int f;}Holder h=nil;\n}', "automatic default")

    def test_prop_has_no_field_default_or_nil_creation_even_without_constructor(self):
        for source in ('package main {class P:Prop{}P p;\n}', 'package main {class P:Prop{}P p=nil;\n}', 'package main {class P:Prop{}P p=P{};\n}',
                       'package main {class P:Prop{}P p=P(nil);\n}'):
            self.reject(source)
        self.assertEqual(run_source('package main {class P:Prop{}\n}')["output"], [])

    def test_any_proof_constructor_checks_evidence(self):
        result = run_source("package main {" + (ANY + "const AnyInput input=AnyInput{A:Int,b:Functions.predicate,h:Functions.evidence};Any h=Any.intro(input);print(h);") + "\n}")
        self.assertEqual(result["output"], ["<proof Any>"])
        any_object = next(obj for obj in result["objects"] if obj["type"] == "Any")
        self.assertTrue(any_object["prop"])
        self.assertEqual(any_object["fields"], {})
        self.reject("package main {" + (ANY + "static func Functions.wrong(x:Int) Bool{return true;}const AnyInput input=AnyInput{A:Int,b:Functions.predicate,h:Functions.wrong};") + "\n}", "Expected")

    def test_sortu_accepts_proposition_domains_from_a_bounded_input_class(self):
        self.assertEqual(self.output("package main {" + (TRUTH + """
            class Evidence:Type{
                const A:Prop;
                TypeAlias B =A->Prop;const b:B;
                TypeAlias H =((x:A)->b(x));const h:H;
            }
            class Any:Prop{
                const A:SortU;
                TypeAlias B =A->Prop;const b:B;
                TypeAlias H =((x:A)->b(x));const h:H;
            }
            constructor func Any.intro(Evidence input) Any {
                this.A=input.A;this.b=input.b;this.h=input.h;
            }
            static func Functions.predicate(Truth x) Prop{return Truth;}
            static func Functions.evidence(Truth x) Truth{return x;}
            const Evidence input=Evidence{A:Truth,b:Functions.predicate,h:Functions.evidence};
            Any proof=Any.intro(input);print(proof);
        """) + "\n}"), ["<proof Any>"])

    def test_nontermination_is_not_accepted_as_universal_proof(self):
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\n\n            class Impossible:Prop {}\n            static func Functions.loop(x:Int) Impossible{return Functions.loop(x);}\n        \n}', "Recursive code")
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\n\n            class Impossible:Prop {}\n            static func Functions.bottom(A:SortU) A{return Functions.bottom(A);}\n            static func Functions.evidence(x:Int) Impossible{return Functions.bottom(Impossible);}\n        \n}', "non-dependent")
        self.reject("package main {" + (TRUTH + "static func Functions.evidence(x:Int) Truth{while(true){}return Truth.intro();}") + "\n}", "cannot loop")
        self.reject("package main {" + (TRUTH + "static func Functions.evidence(x:Int) Truth{print(x);return Truth.intro();}") + "\n}", "print effects")
        self.reject("package main {" + (TRUTH + """
            const Int->Truth evidence=Functions.loop;
            static func Functions.loop(Int x) Truth{return Functions.loop(x);}
        """) + "\n}", "Recursive code")
        self.reject("package main {" + (TRUTH + """
            class P:Prop{h:Truth;}
            constructor func P.intro() P {this.h=Functions.spin();}
            static func Functions.spin() Truth{return Functions.spin();}
        """) + "\n}", "Recursive code")
        self.assertEqual(self.output("package main {" + (TRUTH + """
            class Config{const Int length;}
            static func Functions.evidence(Int n) Truth{return Truth.intro();}
            class Proofs{TypeAlias H =((c:Config)->Truth);}
            static func H Proofs.prove{return Functions.evidence(c.length);}
            const Config->Truth proof=Proofs.prove;
            Config c=Config{length:3};print(proof(c));
        """) + "\n}"), ["<proof Truth>"])

    def test_prop_field_extraction_is_not_an_unrestricted_data_operation(self):
        self.reject("package main {" + (ANY + "const AnyInput input=AnyInput{A:Int,b:Functions.predicate,h:Functions.evidence};Any h=Any.intro(input);print(h.A);") + "\n}", "opaque")
        self.reject("package main {" + (TRUTH + "Truth h=Truth.intro();Truth c=h.Copy();") + "\n}", "checked Copy")

    def test_prop_and_dependent_fields_are_initialized_not_filled_by_defaults(self):
        self.reject("package main {" + (TRUTH + "class P:Prop{h:Truth;}constructor func P.intro() P {}") + "\n}", "uninitialized")
        self.reject("package main {" + (TRUTH + "class P:Prop{h:Truth;}constructor func P.intro() P {this.h=nil;}") + "\n}", "constructor")
        self.assertEqual(self.output("package main {" + (TRUTH + """
            class P:Prop{h:Truth;}
            constructor func P.intro(h:Truth) P {this.h=h;}
            P p=P.intro(Truth.intro());print(p);
        """) + "\n}"), ["<proof P>"])

    def test_public_constructor_signature_and_field_visibility(self):
        source = '\n            package p {\n            public class X{const Int n;}\n            public constructor func X.make(n:Int) X {this.n=n;}\n            public func X.get() Int{return this.n;}\n        \n}'
        result = run_source('package main {import p;p.X x=p.X.make(3);print(x.get());\n}', {"p": source})
        self.assertEqual(result["output"], ["3"])
        self.reject('package main {import p;p.X x=p.X.make(3);print(x.n);\n}', "Private field", packages={"p": source})
        self.reject('package main {class Secret{}public class X{Secret s;}public constructor func X.make(s:Secret) X {this.s=s;}\n}',
                    "Public signature")

    def test_public_function_type_parameters_are_checked_recursively(self):
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nclass Hidden{}class Contract{public TypeAlias H =Hidden->Int;}public static func Functions.call(f:Contract.H) Int{return 1;}\n}', "Public signature")
        self.assertEqual(run_source('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\npublic class X{}public class Contract{public TypeAlias H =X->Int;}public static func Functions.call(f:Contract.H) Int{return 1;}\n}')["output"], [])
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\npublic class Box:Sort(2){const A:Type;}public static func Functions.get(b:Box) b.A{return b.A;}\n}',
                    "non-dependent")
        self.reject('package main {\npublic class Functions{public TypeAlias Unary =Int->Int;}\nclass Hidden{}const Type Alias=Hidden;public static func Functions.use(Alias value) Int{return 1;}\n}',
                    "Public")

    def test_live_example_and_constraint_annotations(self):
        result = run_source(Path(__file__).with_name("dependent_example.nod").read_text())
        self.assertEqual(result["output"], ["6", "true", "4", "<proof Any(a=sys.numbers.Nat, b=predicate)>", "9", "5"])
        self.assertTrue(any(node.get("constructor") for node in result["nodes"]))
        self.assertTrue(any(node.get("const") for node in result["nodes"]))
        self.assertTrue(any(family["sort"] == 0 for family in result["generatedPropositions"]))
        self.assertTrue(any(fn["constructor"] for fn in result["functions"] if not fn.get("implicit")))


class AliasContractTests(unittest.TestCase):
    def reject(self, source, message=None):
        with self.assertRaises(LanguageError) as caught:
            run_source(source)
        if message:
            self.assertIn(message, str(caught.exception))

    def test_aliases_are_ordered_transparent_and_not_storage(self):
        result = run_source('package main {\n            class Cell{\n                TypeAlias N =Int; TypeAlias Same =N; const value:Same;\n            }\n            constructor func Cell(Same n) Cell {this.value=n;}\n            Cell c=Cell(3);Int n=c.value;print(n);\n        \n}')
        self.assertEqual(result["output"], ["3"])
        self.assertEqual([field["name"] for field in result["classes"][0]["fields"]], ["value"])
        self.assertEqual([alias["type"] for alias in result["classes"][0]["aliases"]], ["Int", "Int"])
        self.assertEqual(result["objects"][0]["fields"], {"value": 3})
        aliases = [node for node in result["nodes"] if node.get("alias")]
        self.assertEqual(len(aliases), 2)
        self.assertTrue(all("const" not in node for node in aliases))
        self.reject('package main {class Cell{value:N;TypeAlias N =Int;}\n}', "Unknown")
        self.reject('package main {class Cell{TypeAlias N =Later;TypeAlias Later =Int;}\n}', "Unknown")

    def test_aliases_do_not_get_defaults_or_literal_initializers(self):
        result = run_source('package main {class Cell{TypeAlias N =Int;N n;}Cell c;print(c.n);\n}')
        self.assertEqual(result["output"], ["0"])
        self.assertEqual(result["objects"][0]["fields"], {"n": 0})
        for source in (
            'package main {class Cell{TypeAlias N =Int;N n;}Cell c=Cell{N:Int,n:3};\n}',
            'package main {class Cell{TypeAlias N =Int;}Cell c;print(c.N);\n}',
            'package main {class Cell{TypeAlias N =Int;}print(Cell.N);\n}',
            'package main {class Cell{const TypeAlias N =Int;}\n}',
            'package main {class Cell{TypeAlias N =Int=Int;}\n}',
            'package main {class Cell{TypeAlias N =Int;}constructor func Cell() Cell {this.N=Int;}\n}',
        ):
            self.reject(source)

    def test_alias_formation_universe_and_reserved_names(self):
        for source in (
            'package main {class Cell{TypeAlias N =3;}\n}',
            'package main {class Cell{TypeAlias N =Missing;}\n}',
            'package main {class Cell{TypeAlias Type =Int;}\n}',
            'package main {class Cell{TypeAlias N =Int;TypeAlias N =Bool;}\n}',
            'package main {class Cell{Int n;TypeAlias n =Int;}\n}',
            'package main {class Cell{TypeAlias N =Int;Int N;}\n}',
            'package main {class Cell{TypeAlias U =Type;}\n}',
            'package main {class Cell{TypeAlias U =SortU;}\n}',
        ):
            self.reject(source)
        self.assertEqual(run_source('package main {class Cell:Sort(2){TypeAlias U =Type;}\n}')["classes"][0]["aliases"][0]["type"], "Sort(1)")

    def test_alias_dependencies_require_stable_fields(self):
        self.reject('package main {class Cell:Sort(2){A:Type;TypeAlias N =A;}\n}', "must be const")
        self.reject('package main {class Cell:Sort(2){TypeAlias N =A;const A:Type;}\n}', "Unknown")
        result = run_source('package main {\n            class Cell:Sort(2){const A:Type;TypeAlias N =A;const value:N;}\n            constructor func Cell(A a,N n) Cell {this.A=a;this.value=n;}\n            const Cell c=Cell(Int,4);print(c.value);\n        \n}')
        self.assertEqual(result["output"], ["4"])

    def test_simple_parameter_annotations_only(self):
        for type_source in ("Int->Int", "((x:Int)->Int)", "F(Int)", "(Int->Int):Type"):
            self.reject("package main {" + (f"class Owner{{}}static func Int Owner.f({type_source} value){{return 1;}}") + "\n}")
        result = run_source('package main {\n            class Owner{TypeAlias Unary =Int->Int;}\n            static func Owner.inc(Int n) Int{return n+1;}\n            static func Owner.apply(Unary f,Int x) Int{return f(x);}\n            print(Owner.apply(Owner.inc,3));\n        \n}')
        self.assertEqual(result["output"], ["4"])

    def test_constructor_lowercase_schema_binding_and_alias_specialization(self):
        from .test_generated_propositions import QUANTIFIERS

        result = run_source("package main {" + (QUANTIFIERS + """
            const Any@Prop P=Any(Int,Functions.always);print(P.b(Int(0)));
        """) + "\n}")
        fn = next(fn for fn in result["functions"] if fn["name"] == "Any")
        self.assertEqual(fn["parameters"], [("a", "Sort(1)"), ("b", "(a -> Sort(0))")])
        self.assertEqual(result["output"], ["Truth"])
        self.assertEqual(result["generatedPropositions"][0]["aliases"][0]["type"], "(Int -> Sort(0))")
        alias_result = run_source("package main {" + (QUANTIFIERS + """
            const Any@Prop P=Any(Int,Functions.always);
            const P.B predicate=Functions.always;
            print(predicate(Int(0)));
        """) + "\n}")
        self.assertEqual(alias_result["output"], ["Truth"])
        for suffix in (
            "const Any@Prop P=Any(Int,Functions.boolProof);",
            "const Any@Prop P=Any(Int);",
            "const Any@Prop P=Any(Int,Functions.always);print(P.B(Int(0)));",
            "constructor func Any.bad(B b,A a) Prop{this.A=a;this.b=b;}",
            "constructor func Any.bad(A a,B b) Prop{this.A=a;this.B=b;}",
            "static func Functions.bad(Any.B predicate) Prop{return Truth;}",
        ):
            self.reject("package main {" + (QUANTIFIERS + suffix) + "\n}")

    def test_named_dependent_contract_body_is_checked(self):
        prefix = """
            class Truth:Prop{}constructor func Truth() Truth {}
            class Packed{const p:Prop;const h:p;}
            constructor func Packed(p,h) Packed {this.p=p;this.h=h;}
            class Proofs{TypeAlias H =((x:Packed)->x.p);}
        """
        result = run_source("package main {" + (prefix + """
            static func H Proofs.prove{return x.h;}
            const Packed p=Packed(Truth,Truth());print(Proofs.prove(p));
        """) + "\n}")
        self.assertEqual(result["output"], ["<proof Truth>"])
        self.reject("package main {" + (prefix + "static func H Proofs.wrong{return Truth();}") + "\n}", "Expected")
        self.reject("package main {" + (prefix + "static func H Proofs.wrong{return nil;}") + "\n}")
        self.reject("package main {" + (prefix + "static func H Proofs.wrong{while(true){}return x.h;}") + "\n}", "cannot loop")
        self.reject("package main {" + (prefix + "static func H Proofs.wrong{print(1);return x.h;}") + "\n}", "print effects")
        self.reject("package main {" + (prefix + "static func H Proofs.wrong{return Proofs.wrong(x);}") + "\n}", "Recursive")

    def test_contract_parameters_are_not_a_return_type_shortcut(self):
        self.reject('package main {class Owner{TypeAlias N =Int;}static func N Owner.bad{return 1;}\n}', "complete arrow")
        self.reject('package main {class Owner{TypeAlias H =Int->Int;}static func H Owner.bad{return 1;}\n}', "named arrow binders")
        self.reject('package main {class Owner{TypeAlias H =((x:Int)->Int);}func H Owner.bad{return x;}\n}', "static")
        self.reject('package main {class Owner{}static func Int Owner.bad{return 1;}\n}', "class TypeAlias")
        self.reject('package main {class Owner{TypeAlias H =((x:Int)->Int);}static func H Owner.bad{}\n}', "must return")

    def test_qualified_contract_and_explicit_capture_specialization(self):
        result = run_source('package main {\n            class Contracts:Sort(2){TypeAlias I =((T:Type)->(x:T)->T);}\n            class Identity:Sort(2){const A:Type;TypeAlias Apply =A->A;const apply:Apply;}\n            static func Contracts.I Identity.id{return x;}\n            constructor func Identity(A a) Identity {this.A=a;this.apply=Identity.id(a);}\n            const Identity n=Identity(Int);const Identity b=Identity(Bool);\n            print(n.apply(4));print(b.apply(true));\n        \n}')
        self.assertEqual(result["output"], ["4", "true"])
        self.reject('package main {class O:Sort(2){TypeAlias I =((T:Type)->(x:T)->T);}static func O.id(Int n) O.I{return n;}\n}', "non-dependent")

    def test_named_implementations_reduce_alpha_beta_and_delta(self):
        from .test_generated_propositions import QUANTIFIERS

        result = run_source("package main {" + (QUANTIFIERS + """
            class Contracts:Sort(2){
                TypeAlias F =((T:Type)->(x:T)->Prop);
                TypeAlias G =((U:Type)->(y:U)->Prop);
            }
            static func F Contracts.first{return Truth;}
            static func G Contracts.second{return Truth;}
            const Any@Prop P=Any(Int,Contracts.first(Int));
            const Any@Prop Q=Any(Int,Contracts.second(Int));
            const Any@Prop R=Any(Int,Functions.always);
            print(P==Q);print(P==R);
        """) + "\n}")
        self.assertEqual(result["output"], ["true", "true"])
        self.assertEqual(len(result["generatedPropositions"]), 3)

    def test_alias_visibility_and_public_signatures(self):
        package = '\n            package a {public class Owner{public TypeAlias N =Int;TypeAlias Private =Int;}\n            public static func Owner.id(Owner.N n) Int{return n;}\n        \n}'
        self.assertEqual(run_source('package main {import a;a.Owner.N n=3;print(a.Owner.id(n));\n}', {"a": package})["output"], ["3"])
        with self.assertRaises(LanguageError):
            run_source('package main {import a;a.Owner.Private n=3;\n}', {"a": package})
        contract_package = 'package a {public class Contracts:Sort(2){public TypeAlias I =((T:Type)->(x:T)->T);}\n}'
        result = run_source('\n            package main {import a;class Helpers{}\n            static func a.Contracts.I Helpers.identity{return x;}\n            print(Helpers.identity(Int,3));print(Helpers.identity(Bool,true));\n        \n}', {"a": contract_package})
        self.assertEqual(result["output"], ["3", "true"])
        self.reject('package main {class Hidden{}public class Owner{public TypeAlias N =Hidden;}\n}', "Public")
        self.reject('package main {public class Owner{TypeAlias H =((x:Int)->Int);}public static func H Owner.f{return x;}\n}', "private TypeAlias")
        self.reject('package main {public class Owner{TypeAlias H =((x:Int)->Int);}public class Helpers{}public static func Owner.H Helpers.f{return x;}\n}', "private TypeAlias")
        self.reject('package main {class Owner{public TypeAlias H =((x:Int)->Int);}public static func H Owner.f{return x;}\n}', "private type")
        checked = run_source('package main {import a;check a.Owner.N:Type;\n}', {"a": package})
        self.assertEqual(checked["output"], ["a.Owner.N : Sort(1)"])

    def test_no_source_anonymous_functions_in_any_position(self):
        for source in (
            'package main {check fun(x:Type)=>x;\n}',
            'package main {class O{const f:Int->Int;}constructor func O() O {this.f=fun(x:Int)=>x;}\n}',
            'package main {class O{TypeAlias H =((x:Int)->Int);const h:H;}constructor func O(H h) O {this.h=h;}O o=O(fun(x:Int)=>x);\n}',
            'package main {class O{TypeAlias H =((x:Int)->Int);}static func H O.f{return fun(y:Int)=>y;}\n}',
            'package main {const Int->Int f=fun(x:Int)=>x;\n}',
        ):
            self.reject(source)

    def test_formal_class_checks_have_real_annotations_without_execution(self):
        from unittest.mock import patch
        from .runtime import World

        source = 'package main {\n            class Box:Sort(2){const A:Type;value:A;}\n            class Contracts{TypeAlias N =Int;}\n            check Box:Sort(2);check Contracts.N:Type;\n            print(123);Int n=1;while(true){n=n+1;}\n        \n}'
        with patch.object(World, "execute", side_effect=AssertionError("runtime effects")), \
             patch.object(World, "evaluate", side_effect=AssertionError("runtime effects")), \
             patch.object(World, "invoke", side_effect=AssertionError("runtime effects")):
            result = run_source(source)
        self.assertEqual(result["steps"], 0)
        self.assertEqual(result["variables"], {})
        graph = {node["id"]: node for node in result["theory"]["nodes"]}
        for report in result["theory"]["reports"]:
            annotation = graph[report["annotation"]]
            self.assertEqual(annotation["kind"], "Annotation")
            self.assertEqual(annotation["children"], [report["node"], report["typeNode"]])
            self.assertEqual(graph[report["typeNode"]]["kind"], "Sort")
        self.assertEqual(result["output"], ["Box : Sort(2)", "Contracts.N : Sort(1)"])
        self.reject('package main {class Box:Sort(2){const A:Type;}check Box:Type;\n}', "Expected")
        self.reject('package main {class Box{}check (Int->Int);\n}', "named")
        self.reject('package main {check Sort(1);\n}', "named")

    def test_formal_generated_specification_never_materializes_runtime_fields(self):
        from unittest.mock import patch
        from .runtime import World
        from .test_generated_propositions import QUANTIFIERS

        with patch.object(World, "execute", side_effect=AssertionError("effect")):
            result = run_source("package main {" + (QUANTIFIERS + """
                const Type T=Int;const Any@Prop P=Any(T,Functions.always);
                class Evidence:P{TypeAlias H =((x:P.A)->P.b(x));const h:H;}
                constructor func Evidence(H h) Evidence {this.h=h;}
                static func H Evidence.prove{return Truth();}
                check Evidence.H:Prop;
                check P.B:Type;
            """) + "\n}")
        self.assertEqual(result["steps"], 0)
        self.assertEqual(result["output"], ["Evidence.H : Sort(0)", "P.B : Sort(1)"])

    def test_named_contract_value_bindings_preserve_their_checked_type(self):
        self.assertEqual(run_source('package main {\n            class Owner{TypeAlias H =((x:Int)->Int);}\n            static func H Owner.identity{return x;}\n            const Owner.H operation=Owner.identity;\n            print(operation(7));\n        \n}')["output"], ["7"])
        self.reject('package main {\n            class Owner{TypeAlias H =((x:Int)->Int);}\n            static func Owner.wrong(Int x) Bool{return true;}\n            const Owner.H operation=Owner.wrong;\n        \n}', "Expected")


if __name__ == "__main__":
    unittest.main()
