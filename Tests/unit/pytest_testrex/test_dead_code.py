# Third-party imports
import pytest

# Local imports
from pytest_testrex import branch, dead_code, settings


###########################################################
# Dead code
#
# Each case is a small repository, read from the files on disk as git is not there.
###########################################################

# The names reported dead among some files, src being the source
@pytest.fixture
def dead(write_file, tmp_path, monkeypatch):
    monkeypatch.setattr(branch, "git", lambda *arguments: None)

    def find(files, **table):
        for relative, text in files.items():
            write_file(relative, text)
        loaded = settings.from_table(dict({"design_sources": ["src"]}, **table), str(tmp_path))
        return [finding.split()[3] for finding in dead_code.dead_code(loaded)]
    return find


@pytest.mark.requires_binary("git")
def test_a_finding_says_where_it_is(write_file, tmp_path):
    write_file("src/a.py", "\ndef f(): pass\n")

    assert dead_code.dead_code(settings.from_table({"design_sources": ["src"]}, str(tmp_path))) == [
        "src/a.py:2: nothing uses f outside the tests"]


@pytest.mark.parametrize("text, expected", [
    ("def f(): pass\n", ["f"]),
    ("def f():\n    return f()\n", ["f"]),
    ("class A:\n    def go(self): pass\nA()\n", ["go"]),
    ("class A:\n    @property\n    def go(self): pass\nA()\n", ["go"]),
    ("LIMIT = 1\na.b = LIMIT\nOTHER = 2\n", ["OTHER"]),
    ("import b.f\ndef f(): pass\n", []),
    ("@route('/')\ndef f(): pass\n", []),
    ("def __getattr__(name): pass\ndef main(): pass\n", []),
    ("HANDLERS = ['f']\nHANDLERS.sort()\ndef f(): pass\n", []),
    ("def f():\n    'Not a use of g'\ndef g():\n    f()\n", ["g"]),
])
def test_python_is_dead_when_nothing_else_names_it(dead, text, expected):
    assert dead({"src/a.py": text}) == expected


@pytest.mark.parametrize("name, text, expected", [
    ("a.cpp", "int Unit::Go() { return 1; }\nint Stop() { return Stop(); }\nvoid Run(Unit u) { u.Go(); }\n", ["Stop", "Run"]),
    ("a.h", '#include "Unit.h"\n// Unit is unused\nclass Unit { Unit(); ~Unit() {} Unit(const Unit&) = delete; };\n', ["Unit"]),
    ("a.h", "class Unit { Unit(); };\nUnit unit;\n", []),
    ("a.h", '#include "Unit.h"\n// Unit is unused\nclass Unit { int Go(); };\n', ["Unit"]),
    ("a.h", "struct { int Go() { return 1; } } unit;\n", ["Go"]),
    ("a.h", "struct Unit : Base { int Go() override { return 1; } bool operator==(int o) { return Unit(); } };\nUnit u;\n", []),
    ("a.js", "// f and g\nfunction f() { g(); }\nconst g = () => 1;\nclass A { constructor() {} go() {} }\n", ["f", "A", "go"]),
    ("a.lua", "local function f() g() end\nfunction M.g() h('--f') end\n", []),
    ("a.lua", "-- f\nlocal function f() g() end\nfunction M.g() h() end\n", ["f"]),
])
def test_other_languages_are_held_to_the_same(dead, name, text, expected):
    assert dead({"src/" + name: text}) == expected


def test_another_language_or_a_config_is_a_use_and_a_test_is_not(dead):
    files = {
        "src/a.py": "def called(): pass\ndef configured(): pass\ndef tested(): pass\ndef templated(): pass\n",
        "web/page.js": "called();\n", "setup.cfg": "entry = a:configured\n", "tool/broken.py": "{{ templated }} def\n",
        "Tests/unit/test_a.py": "from a import tested\n", "src/a.test.cpp": "TEST(A, B) { tested(); }\n",
        "node_modules/x.js": "tested();\n", "notes.md": "tested\n"}

    assert dead(files) == ["tested"]


def test_a_name_called_from_outside_is_allowed_by_a_glob(dead):
    assert dead({"src/a.py": "def on_load(): pass\ndef onward(): pass\n"}, dead_code_allowed = ["on_*"]) == ["onward"]
