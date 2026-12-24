# Imports
import json
import subprocess
import sys

# Third-party imports
import pytest

# Local imports
from pytest_testrex import branch, settings, tools


###########################################################
# jscpd and basedpyright
#
# Both are Python packages in the test requirements, so they run for real.
###########################################################

BODY = "".join(f"    total = total + {number} * value\n" for number in range(12))


@pytest.fixture
def configured(write_file, tmp_path):
    def configure(files, **table):
        for relative, text in dict({"pyproject.toml": ""}, **files).items():
            write_file(relative, text)
        return settings.from_table(table, str(tmp_path))
    return configure


def test_repeated_code_is_found_whatever_the_repository_tells_jscpd(configured):
    copy = f"int f(int value) {{\n    int total = 0;\n{BODY.replace(chr(10), ';' + chr(10))}    return total;\n}}\n"
    loaded = configured({"src/a.h": copy, "src/b.cpp": copy, "src/c.min.js": copy, ".jscpd.json": '{"minTokens": 9999}'},
                        design_sources = ["src"])

    assert tools.duplicates(loaded) == ["src/a.h:1: 16 lines are also at src/b.cpp:1"]
    assert tools.duplicates(configured({}, design_sources = ["src"], min_duplicate_tokens = 500)) == []


@pytest.mark.parametrize("changed, expected", [
    (None, "a.py:3: 9 lines are also at b.py:7"),
    (branch.Changed("main", frozenset({"b.py"})), "b.py:7: 9 lines are also at a.py:3"),
    (branch.Changed("main", frozenset({"a.py", "b.py"})), "a.py:3: 9 lines are also at b.py:7"),
])
def test_a_copy_is_told_from_the_file_the_branch_changed(configured, tmp_path, monkeypatch, changed, expected):
    monkeypatch.setattr(branch, "changed", lambda repo_root: changed)
    clone = {"lines": 9, "firstFile": {"name": str(tmp_path / "b.py"), "start": 7}, "secondFile": {"name": str(tmp_path / "a.py"), "start": 3}}

    assert tools.duplicate(configured({}), clone) == expected


def test_type_errors_are_found_with_the_repositorys_own_modules(configured):
    loaded = configured({
        "src/pkg/__init__.py": "", "src/pkg/a.py": "def f(a: int) -> int:\n    return a\n",
        "src/pkg/b.py": "from pkg.a import f\nimport pytest\nf('x')\n"}, type_sources = ["src"])

    found = tools.type_errors(loaded)

    assert len(found) == 1
    assert found[0].startswith('src/pkg/b.py:3: Argument of type "Literal[\'x\']"')
    assert found[0].endswith("(reportArgumentType)")


@pytest.mark.parametrize("files", [
    {"pyrightconfig.json": '{"reportArgumentType": false}'},
    {"pyproject.toml": "[tool.basedpyright]\nreportArgumentType = false\ntypeCheckingMode = 'standard'\n"},
])
def test_the_repositorys_own_pyright_config_is_used_but_only_type_sources_count(configured, files):
    loaded = configured(dict(files, **{"src/a.py": "len(1)\nmissing\n", "other/b.py": "missing\n"}), type_sources = ["src"])

    assert tools.type_errors(loaded) == ['src/a.py:2: "missing" is not defined (reportUndefinedVariable)']


def test_type_sources_that_hold_nothing_to_check_are_an_error(configured):
    with pytest.raises(tools.ToolFailed, match = "basedpyright read no files"):
        tools.type_errors(configured({"src/a.txt": ""}, type_sources = ["src"]))


def test_a_real_failure_is_told_in_the_tools_own_words(configured):
    with pytest.raises(tools.ToolFailed, match = r"wrote no report:\n(.*\n)*.*does not exist"):
        tools.duplicates(configured({}, design_sources = ["gone"]))


def test_a_missing_tool_is_an_error_naming_its_extra(monkeypatch):
    monkeypatch.setattr(tools.shutil, "which", lambda name, path = None: None)

    with pytest.raises(tools.ToolMissing, match = r'jscpd is not installed; .*"pytest-testrex\[design\]"'):
        tools.find_tool("jscpd", "design")


def test_a_tool_beside_this_python_comes_before_one_on_the_path(monkeypatch):
    monkeypatch.setattr(tools.shutil, "which", lambda name, path = None: "/beside" if path else "/on-path")

    assert tools.find_tool("jscpd", "design") == "/beside"


def test_a_tool_that_stops_without_a_report_says_what_it_said(configured, monkeypatch):
    monkeypatch.setattr(tools.subprocess, "run", lambda *arguments, **options: subprocess.CompletedProcess([], 1, "", "it broke"))

    with pytest.raises(tools.ToolFailed, match = "jscpd wrote no report:\nit broke"):
        tools.duplicates(configured({}, design_sources = ["src"]))


def test_a_report_is_read_as_json():
    finished = subprocess.CompletedProcess([sys.executable], 0, "", "")

    assert tools.read_report("jscpd", json.dumps({"duplicates": []}), finished) == {"duplicates": []}
