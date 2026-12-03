// Standalone Language X. The unit name is metadata, not a loaded Nod file.
node program;
node unit;
node main;
node Int;
node ten;
node five;
node x;
node sum;
node output;

Req_Program(program, unit);
Req_Unit(unit, "main.nod", "user", main);
Req_InContext(program, unit);
Req_IsPackage(main, "main");
Req_InContext(unit, main);
Req_BuiltinType(Int, "Int");

Req_IntegerLiteral(ten, 10);
Req_IntegerLiteral(five, 5);
Req_IsVar(x);
Req_Name(x, "x");
Req_InContext(main, x);
Req_DeclaredType(x, Int);
Req_Initialize(x, ten);
Req_PackageItem(x);
Req_Item(main, 0, x);

Req_Operation(sum, "+", x, five);
Req_Print(output, sum);
Req_InContext(main, output);
Req_PackageItem(output);
Req_Item(main, 1, output);
Req_CheckProgram(program);
