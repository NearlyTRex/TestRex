# Imports
import inspect

# Third-party imports
import pytest

# Local imports
from pytest_testrex import suite
from pytest_testrex.architecture import ARCHITECTURE_RULES
from pytest_testrex.design import DESIGN_RULES
from pytest_testrex.settings import LIBRARY_RULES

###########################################################
# The suite end to end
#
# A clean repository passes every rule and a broken one fails every rule, so
# no rule is wired up in a way that cannot fail.
###########################################################

def rule_names(reports):
    return {report.nodeid.split("::")[-1].split("[")[0] for report in reports}


def every_rule():
    return {name for name, _ in inspect.getmembers(suite.TestRex, inspect.isfunction) if name.startswith("test_")}


# The library rules a run reports on, from the ids of the parametrized check
def library_rules_in(reports):
    return {report.nodeid.split("[")[-1].rstrip("]") for report in reports
            if "::test_the_library_holds_to_the_rule[" in report.nodeid}


# The architecture rules a run reports on
def architecture_rules_in(reports):
    return {report.nodeid.split("[")[-1].rstrip("]") for report in reports
            if "::test_the_architecture_holds_to_the_rule[" in report.nodeid}


# The design rules a run reports on
def design_rules_in(reports):
    return {report.nodeid.split("[")[-1].rstrip("]") for report in reports
            if "::test_the_design_holds_to_the_rule[" in report.nodeid}


@pytest.mark.usefixtures("linters")
@pytest.mark.requires_binary("git")
def test_a_clean_repository_passes_every_rule(clean_repository, run_the_suite):
    clean_repository()

    passed, skipped, failed = run_the_suite().listoutcomes()

    assert [report.nodeid for report in failed] == []
    assert skipped == []
    assert rule_names(passed) == every_rule()
    assert library_rules_in(passed) == set(LIBRARY_RULES)
    assert architecture_rules_in(passed) == set(ARCHITECTURE_RULES)
    assert design_rules_in(passed) == set(DESIGN_RULES)


@pytest.mark.usefixtures("linters")
@pytest.mark.requires_binary("git")
def test_a_broken_repository_fails_every_rule(broken_repository, run_the_suite):
    broken_repository()

    _, _, failed = run_the_suite().listoutcomes()

    assert rule_names(failed) == every_rule()
    assert library_rules_in(failed) == set(LIBRARY_RULES)
    assert architecture_rules_in(failed) == set(ARCHITECTURE_RULES)
    assert design_rules_in(failed) == set(DESIGN_RULES)


def test_unconfigured_checks_skip(write_repository, run_the_suite):
    write_repository("[tool.testrex]\nsuites = ['unit']\nintegration_suites = []\n", {})

    _, skipped, _ = run_the_suite().listoutcomes()
    reasons = {report.longrepr[2] for report in skipped}

    assert "Skipped: no signature_packages in [tool.testrex]" in reasons
    assert "Skipped: no library_targets in [tool.testrex]" in reasons
    assert "Skipped: no architecture_sources in [tool.testrex]" in reasons
    assert "Skipped: no design_sources in [tool.testrex]" in reasons
    assert "Skipped: no type_sources in [tool.testrex]" in reasons
    assert "Skipped: no dependency_sources in [tool.testrex]" in reasons
    assert "Skipped: no approved_dependencies in [tool.testrex]" in reasons


@pytest.mark.usefixtures("linters")
@pytest.mark.requires_binary("git")
def test_rules_turned_off_skip(write_repository, run_the_suite):
    write_repository("""
        [tool.testrex]
        library_targets = ["pkg"]
        integration_marker = ""
        pylint_source = false
        ruff = false
        check_coverage_config = false
        """, {
            "pkg/__init__.py": "",
            "lib/greet.js": "exports.greet = () => 1;\n",
            "Tests/integration/lib/greet.test.js": "test('greets', () => { assert.ok(1); });\n",
            "Tests/integration/pkg/test_run.py": "def test_run():\n    assert len('a') == 1\n",
            "Tests/unit/pkg/test_run.py": "def test_run():\n    assert len('a') == 1\n"})

    _, skipped, _ = run_the_suite().listoutcomes()
    reasons = {report.longrepr[2] for report in skipped}

    assert {
        "Skipped: integration_marker is empty in [tool.testrex]", "Skipped: pylint_source is off in [tool.testrex]",
        "Skipped: ruff is off in [tool.testrex]", "Skipped: check_coverage_config is off in [tool.testrex]"} <= reasons
