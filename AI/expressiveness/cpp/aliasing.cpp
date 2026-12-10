#include <iostream>
int main() {
    int x = 1;
    int& alias = x;
    int* pointer = &x;
    const int& readOnly = x;
    alias = 5;
    *pointer = 7;
    std::cout << "{\"value\":" << readOnly << ",\"sameStorage\":"
              << std::boolalpha << (&alias == pointer && pointer == &readOnly) << "}\n";
}
