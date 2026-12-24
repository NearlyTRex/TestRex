# Third-party imports
import pytest

# Local imports
from pytest_testrex import design, settings


###########################################################
# Design rules
###########################################################

@pytest.fixture
def configured(write_file, tmp_path):
    def configure(files, **table):
        for relative, text in files.items():
            write_file(relative, text)
        return settings.from_table(dict({"design_sources": ["src"]}, **table), str(tmp_path))
    return configure


@pytest.mark.parametrize("rule, limits, text, expected", [
    ("complexity", {"max_complexity": 1}, "int f(int a) { return a ? 1 : 2; }\nint g() { return 1; }\n",
     ["src/a.cpp:1: f has a complexity of 2, at most 1"]),
    ("function-size", {"max_function_lines": 2, "max_nesting": 1}, "void f() {\n  if (a) { if (b) {} }\n}\nvoid g() {\n  if (a) {} }\n",
     ["src/a.cpp:1: f is 3 lines, at most 2", "src/a.cpp:1: f is nested 2 deep, at most 1"]),
    ("parameters", {"max_parameters": 1}, "void f(int a, int b) {}\nvoid g(int a) {}\n",
     ["src/a.cpp:1: f takes 2 parameters, at most 1"]),
    ("class-size", {"max_methods": 1}, "class A { int f(); int g(); };\nclass B { int f(); };\n",
     ["src/a.cpp:1: A has 2 methods, at most 1"]),
])
def test_what_is_over_a_limit_is_found_and_what_meets_it_is_not(configured, rule, limits, text, expected):
    assert design.findings(configured({"src/a.cpp": text}, **limits), rule) == expected


def test_the_size_of_python_functions_is_left_to_the_standard(configured):
    loaded = configured({"src/a.py": "def f():\n    a = 1\n    return a\n"}, max_function_lines = 1)

    assert design.findings(loaded, "function-size") == []


def test_every_rule_has_a_check_and_a_fix():
    assert set(design.CHECKS) == set(design.FIXES) == set(design.DESIGN_RULES)


def test_a_rule_is_off_without_its_sources(configured):
    assert design.why_off(configured({}), "complexity") is None
    assert design.why_off(configured({}), "types") == "no type_sources in [tool.testrex]"
    assert design.why_off(configured({}, design_sources = []), "dead-code") == "no design_sources in [tool.testrex]"
    assert design.why_off(configured({}), "dependencies") == "no dependency_sources in [tool.testrex]"
    assert design.why_off(configured({}, approved_dependencies = ["a"]), "approved-dependencies") is None


def test_sources_without_code_are_named(configured):
    loaded = configured({"src/a.cpp": "", "docs/a.md": ""}, design_sources = ["src", "docs", "gone.py"], type_sources = ["src"],
                        dependency_sources = ["docs"], js_type_sources = ["src"])

    assert design.empty_sources(loaded) == ["docs", "gone.py", "docs", "src", "src"]
