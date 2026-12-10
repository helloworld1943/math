#include <iostream>
struct B { virtual int f() const { return 1; } virtual ~B() = default; };
struct L : B { int f() const override { return 2; } };
struct R : B {};
struct D : L, R {};
int main() {
    D object;
    B* left = static_cast<L*>(&object);
    B* right = static_cast<R*>(&object);
    std::cout << "{\"differentSubobjects\":" << std::boolalpha << (left != right)
              << ",\"dispatch\":[" << left->f() << ',' << right->f() << "]}\n";
}
