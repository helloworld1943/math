#include <iostream>
template<class T> T identity(T value) { return value; }
int f(int) { return 1; }
int f(double) { return 2; }
int main() {
    std::cout << "{\"identity\":" << identity<int>(7)
              << ",\"overloads\":[" << f(7) << ',' << f(7.5) << "]}\n";
}
