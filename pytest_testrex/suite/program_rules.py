# Imports
import os

# Third-party imports
import pytest

# Local imports
from pytest_testrex import requirements
from pytest_testrex.discovery import SCRIPT_LANGUAGES, parsed

###########################################################
# The meta suite's rules over the programs tests run
#
# Each is declared by a marker, and the tests that need one are integration tests.
###########################################################

# The checks, parametrized by the plugin over the files they read
class ProgramRules:

    ###########################################################
    # Required programs
    ###########################################################

    def test_no_program_is_required_imperatively(self, test_file, testrex_survey):
        # A requirement checked inside a test or fixture runs after the test's
        # other fixtures have already started; the marker skips before any do.
        markers = testrex_survey.settings.requirement_markers
        lines = requirements.imperative_gates(parsed(test_file), markers)

        assert not lines, (
            f"checks for a program at run time (line(s) {lines}); declare it with a marker instead: {list(markers)}")

    def test_requirement_markers_name_programs_literally(self, test_file, testrex_survey):
        # A computed name can't be checked here or named in the skip reason.
        markers = testrex_survey.settings.requirement_markers
        lines = requirements.non_literal_markers(parsed(test_file), markers)

        assert not lines, f"requirement markers take string literals (line(s) {lines}): {list(markers)}"

    def test_tests_using_a_program_fixture_declare_its_programs(self, test_file, testrex_survey):
        settings = testrex_survey.settings
        conftests = [parsed(path) for path in requirements.visible_conftests(test_file, settings.tests_dir)]
        missing = requirements.undeclared_fixture_programs(parsed(test_file), conftests, settings.fixture_programs)

        assert not missing, "; ".join(missing)

    def test_programs_run_through_subprocess_are_declared(self, test_file):
        tree = parsed(test_file)
        undeclared = requirements.subprocess_binaries(tree) - requirements.accepted(requirements.declared_anywhere(tree))

        assert not undeclared, f"runs {sorted(undeclared)} but never declares it with pytest.mark.requires_binary(...)"

    def test_an_integration_file_declares_the_programs_it_needs(self, integration_file, testrex_survey):
        # Integration tests are the ones that need a program outside the
        # process; one that needs none belongs in a unit suite.
        markers = testrex_survey.settings.requirement_markers

        assert requirements.declares_a_program(parsed(integration_file), markers), (
            "declares no program; mark what it runs, or move it to a unit suite if it runs none")

    def test_an_integration_file_carries_the_integration_marker(self, integration_file, testrex_survey):
        # `pytest -m "not integration"` is the fast run; an unmarked integration
        # file would sneak slow tests into it
        marker = testrex_survey.settings.integration_marker
        if not marker:
            pytest.skip("integration_marker is empty in [tool.testrex]")

        assert requirements.module_marked(parsed(integration_file), marker), (
            f"add pytestmark = pytest.mark.{marker} at module level")

    def test_a_unit_file_is_not_marked_integration(self, unit_file, testrex_survey):
        # A unit file that carries the marker is left out of the fast run
        marker = testrex_survey.settings.integration_marker
        if not marker:
            pytest.skip("integration_marker is empty in [tool.testrex]")

        assert not requirements.module_marked(parsed(unit_file), marker), (
            f"is marked {marker} but is not in an integration suite; move it or drop the marker")

    def test_a_script_test_lives_in_an_integration_suite(self, runnable_test_file, testrex_survey):
        # Its runner is a program outside the process, so it is an integration
        # test. A C++ test is compiled into the build's own test programs instead.
        settings = testrex_survey.settings
        runner = SCRIPT_LANGUAGES[testrex_survey.language_of(runnable_test_file)].runner[0]

        assert any(runnable_test_file.startswith(suite + os.sep) for suite in settings.integration_dirs), (
            f"runs under {runner}, a program outside the process; move it to an integration suite: "
            f"{list(settings.integration_suites)}")
