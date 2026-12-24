# Third-party imports
import pytest

# Local imports
from pytest_testrex import branch, growth, settings

###########################################################
# Growth
#
# What the branch started from is given as text, so git is not needed.
###########################################################

# A Python function of some lines, and one with some branches
def long(name, lines):
    return "def %s():\n%s" % (name, "    a = 1\n" * (lines - 1))


def branchy(name, branches):
    return "def %s(a):\n%s" % (name, "    if a: pass\n" * branches)


# What grew between two states of a repository's files
@pytest.fixture
def grown(write_file, tmp_path, monkeypatch):
    def find(before, after, **table):
        for name, text in after.items():
            write_file(name, text)
        monkeypatch.setattr(branch, "text_before", lambda root, name: before.get(name))
        limits = {"design_sources": ["src"], "library_targets": ["src"], "standards": ["long-functions", "long-modules"],
                  "max_complexity": 3, "max_function_lines": 5, "max_module_lines": 30, "max_methods": 1}
        return growth.grown(settings.from_table(dict(limits, **table), str(tmp_path)), branch.Changed("main", frozenset({*before, *after})))
    return find


@pytest.mark.parametrize("before, after, expected", [
    (long("f", 8), long("f", 9), ["src/a.py:1: f is 9 lines, up from 8, at most 5"]),
    (long("f", 8), long("f", 8), []),
    (long("f", 9), long("f", 8), []),
    (long("f", 2), long("f", 5), []),
    (long("f", 2), long("f", 6), ["src/a.py:1: f is 6 lines, up from 2, at most 5"]),
    ("", long("f", 6), ["src/a.py:1: f is 6 lines, and is new, at most 5"]),
    (branchy("f", 3), branchy("f", 4), ["src/a.py:1: f has a complexity of 5, up from 4, at most 3"]),
    (long("f", 8), long("g", 8), []),
    (long("f", 8), long("g", 9), ["src/a.py:1: g is 9 lines, and is new, at most 5"]),
    ("a = 1\n" * 31, "a = 1\n" * 32, ["src/a.py: a.py is 32 lines, up from 31, at most 30"]),
    ("def f(:\n", long("f", 6), ["src/a.py:1: f is 6 lines, and is new, at most 5"]),
])
def test_what_is_over_a_limit_may_only_shrink(grown, before, after, expected):
    assert grown({"src/a.py": before}, {"src/a.py": after}) == expected


def test_a_second_thing_of_one_name_is_new(grown):
    text = long("f", 8)

    assert grown({"src/a.py": text}, {"src/a.py": text + long("f", 7)}) == ["src/a.py:9: f is 7 lines, and is new, at most 5"]


def test_moving_code_to_another_file_is_no_growth(grown):
    text = long("f", 8)

    assert grown({"src/a.py": text}, {"src/a.py": "", "src/b.py": text}) == []


def test_growth_is_told_of_the_file_that_grew(grown):
    before = {"src/a.py": long("main", 7), "src/b.py": long("main", 9)}
    after = {"src/a.py": long("main", 10), "src/b.py": long("main", 9) + "b = 1\n"}

    assert grown(before, after) == ["src/a.py:1: main is 10 lines, up from 7, at most 5"]


def test_shrinking_in_one_file_does_not_hide_growth_in_another(grown):
    before = {"src/a.py": long("main", 7), "src/b.py": long("main", 12)}
    after = {"src/a.py": long("main", 10), "src/b.py": long("main", 8)}

    assert grown(before, after) == ["src/a.py:1: main is 10 lines, up from 7, at most 5"]


def test_moved_code_may_leave_a_short_one_of_its_name_behind(grown):
    assert grown({"src/a.py": long("f", 8)}, {"src/a.py": long("f", 2), "src/b.py": long("f", 8)}) == []


def test_one_dropped_name_answers_for_one_added(grown):
    assert grown({"src/a.py": long("f", 8)}, {"src/a.py": long("g", 8) + long("h", 7)}) == [
        "src/a.py:9: h is 7 lines, and is new, at most 5"]


def test_a_file_the_branch_deleted_has_not_grown(grown):
    assert grown({"src/a.py": long("f", 8)}, {}) == []


def test_other_languages_are_measured_without_the_python_standards(grown):
    before, after = "struct A { int f(); int g(); };\n", "struct A { int f(); int g(); int h(); };\n"

    assert grown({"src/a.cpp": before}, {"src/a.cpp": after}, standards = []) == ["src/a.cpp:1: A has 3 methods, up from 2, at most 1"]


def test_python_lines_are_the_standards_and_other_files_nobodys(grown):
    after = {"src/a.py": long("f", 9), "docs/a.py": branchy("f", 9), "src/a.min.js": "function f() {" + "\n" * 9 + "}"}

    assert grown({}, after, standards = []) == []


@pytest.mark.parametrize("table, on", [
    ({}, False), ({"design_sources": ["src"]}, True), ({"library_targets": ["src"]}, False),
    ({"library_targets": ["src"], "standards": ["long-modules"]}, True)])
def test_growth_is_on_with_any_limit(tmp_path, table, on):
    assert growth.is_on(settings.from_table(table, str(tmp_path))) is on
