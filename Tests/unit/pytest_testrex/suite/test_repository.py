# Imports
import inspect
import os

# Third-party imports
import pytest

# Local imports
from pytest_testrex import suite
from pytest_testrex.parsers import ParserMissing
from pytest_testrex.suite import repository

###########################################################
# The files the meta suite reads
###########################################################

def test_a_kind_of_file_the_repository_lacks_skips_its_checks_with_a_reason(write_repository, run_the_suite):
    write_repository("""
        [tool.pytest.ini_options]
        empty_parameter_set_mark = "fail_at_collect"

        [tool.testrex]
        suites = ["unit"]
        integration_suites = []
        """, {})

    run = run_the_suite()
    _, skipped, _ = run.listoutcomes()
    reasons = {report.longrepr[2] for report in skipped}

    assert run.getfailedcollections() == []
    assert {"Skipped: no script test files in this repository", "Skipped: no integration files in this repository"} <= reasons


def test_a_script_test_carries_the_integration_marker_only_when_one_is_set(pytester, write_repository):
    files = {"Tests/integration/lib/greet.test.js": "test('greets', () => { assert.ok(1); });\n"}
    write_repository("[tool.testrex]\n", files)
    marked = pytester.inline_run("--collect-only", "-p", "no:cacheprovider", "-m", "integration")
    write_repository("[tool.testrex]\nintegration_marker = ''\n", files)
    unmarked = pytester.inline_run("--collect-only", "-p", "no:cacheprovider", "-m", "integration")

    assert [item.path.name for item in marked.getcalls("pytest_collection_finish")[0].session.items] == ["greet.test.js"]
    assert unmarked.getcalls("pytest_collection_finish")[0].session.items == []


@pytest.mark.usefixtures("linters")
@pytest.mark.requires_binary("git")
def test_script_rules_skip_without_the_grammar(monkeypatch, clean_repository, run_the_suite):
    clean_repository()

    def missing(path, language):
        raise ParserMissing(f"reading {language} needs its grammar")
    monkeypatch.setattr(repository, "parsed_script", missing)

    _, skipped, _ = run_the_suite().listoutcomes()

    script_rules = ("test_every_script_test_file_holds_at_least_one_test", "test_every_script_test_checks_something")
    cpp_rules = script_rules + ("test_a_cpp_test_is_neither_disabled_nor_skipped_without_a_reason",)
    assert {report.nodeid.split("::")[-1] for report in skipped} == {
        f"{rule}[{os.path.join('integration', 'lib', name)}]" for name in ("greet.test.js", "greet_spec.lua")
        for rule in script_rules} | {f"{rule}[{os.path.join('unit', 'lib', 'greet.test.cpp')}]" for rule in cpp_rules}
    assert {report.longrepr[2] for report in skipped} == {
        "Skipped: reading javascript needs its grammar", "Skipped: reading lua needs its grammar",
        "Skipped: reading cpp needs its grammar"}


@pytest.mark.parametrize("argument", [
    "test_file", "python_file", "integration_file", "unit_file", "split_package", "mirror_directory",
    "script_test_file", "cpp_test_file", "runnable_test_file", "source_module", "library_rule",
    "architecture_rule", "design_rule"])
def test_every_parametrized_argument_is_used_by_a_rule(argument):
    assert any(argument in inspect.signature(member).parameters for _, member in inspect.getmembers(suite.TestRex, inspect.isfunction))
