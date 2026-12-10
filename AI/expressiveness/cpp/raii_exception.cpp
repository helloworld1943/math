#include <iostream>
#include <string>
#include <vector>
std::vector<std::string> events;
struct Guard {
    std::string name;
    explicit Guard(std::string value) : name(value) { events.push_back("construct " + name); }
    ~Guard() { events.push_back("destroy " + name); }
};
int main() {
    try { Guard a("a"); Guard b("b"); throw 1; }
    catch (int) { events.push_back("caught"); }
    std::cout << "{\"events\":[";
    for (std::size_t i = 0; i < events.size(); ++i) {
        if (i) std::cout << ',';
        std::cout << '"' << events[i] << '"';
    }
    std::cout << "]}\n";
}
