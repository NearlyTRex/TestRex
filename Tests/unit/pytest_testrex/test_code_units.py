# Third-party imports
import pytest

# Local imports
from pytest_testrex import code_units


###########################################################
# Functions and classes
###########################################################

# The functions and classes of a source, without their lines
@pytest.fixture
def measured(write_file):
    def measure(name, text):
        return code_units.units(str(write_file(name, text)))
    return measure


@pytest.mark.parametrize("name, text, expected", [
    ("a.py", "def f(a, *b, c = 1, **d):\n    return a and b and c\n", ("f", 1, 2, 3, 0, 4)),
    ("a.py", "class A:\n    def f(self, a):\n        for b in a:\n            if b:\n                pass\n", ("f", 2, 4, 3, 2, 1)),
    ("a.py", "def f(a):\n    def g():\n        return 1 if a else 2\n    return g\n", ("f", 1, 4, 1, 0, 1)),
    ("a.cpp", "int A::f(int a, int b) {\n  if (a) { return 1; } else if (b && a) { return 2; }\n  return 3;\n}\n", ("f", 1, 4, 4, 1, 2)),
    ("a.cpp", "int f(void) { switch (g) { case 1: case 2: return h ? 1 : 2; } }\n", ("f", 1, 1, 3, 1, 0)),
    ("a.h", "struct A { operator bool() const { return true; } };\n", ("anonymous", 1, 1, 1, 0, 0)),
    ("a.cpp", "auto f = [](int a, int b) { return a; };\n", ("f", 1, 1, 1, 0, 2)),
    ("a.cpp", "void f() { g([] { return 1; }); }\n", ("anonymous", 1, 1, 1, 0, 0)),
    ("a.js", "const f = a => a ?? 1;\n", ("f", 1, 1, 2, 0, 1)),
    ("a.js", "x.go = function (a, /* why */ b) { try { a(); } catch (e) { while (e) {} } };\n", ("x.go", 1, 1, 3, 2, 2)),
    ("a.ts", "class A { f(a: number, b?: string): void {} }\n", ("f", 1, 1, 1, 0, 2)),
    ("a.lua", "function M.f(a, ...)\n  if a and b then c() elseif d then e() end\nend\n", ("M.f", 1, 3, 4, 1, 2)),
    ("a.lua", "local f = function() repeat g() until h end\n", ("f", 1, 1, 2, 1, 0)),
    ("a.lua", "g(function() h() end)\n", ("anonymous", 1, 1, 1, 0, 0)),
])
def test_a_function_is_measured_alike_in_every_language(measured, name, text, expected):
    functions, _ = measured(name, text)

    assert expected in [tuple(function) for function in functions]


@pytest.mark.parametrize("name, text, expected", [
    ("a.py", "class A:\n    x = 1\n    def f(self): pass\n    async def g(self): pass\n", ("A", 1, 2)),
    ("a.h", "class A;\nclass A {\n  A();\n  int f(int a);\n  int g() { return 1; }\n  template <class T> void h(T a);\n"
            "  int x;\n  void (*callback)(int);\n};\n", ("A", 2, 4)),
    ("a.h", "struct { int f(); } a;\n", ("anonymous", 1, 1)),
    ("a.js", "class A { constructor() {} f() {} x = 1; }\n", ("A", 1, 2)),
])
def test_a_class_is_measured_by_the_methods_it_declares(measured, name, text, expected):
    _, classes = measured(name, text)

    assert [tuple(found) for found in classes] == [expected]


def test_minified_scripts_are_not_read(write_file, tmp_path):
    write_file("src/a.js")
    write_file("src/lib.min.js")

    assert code_units.written_sources([str(tmp_path / "src")]) == [str(tmp_path / "src/a.js")]
