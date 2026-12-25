# Imports
import os

# Third-party imports

# Local imports
from pytest_testrex import hygiene, library, practices, standards
from pytest_testrex.discovery import defines_tests, parsed

###########################################################
# The meta suite's rules over the test files as files
#
# That every test is found, none is lost to a second definition, and none leaves
# the process changed behind it.
###########################################################

# The checks, parametrized by the plugin over the files they read
class FileRules:

    ###########################################################
    # Discovery
    #
    # These checks only guard the files they see.
    ###########################################################

    def test_test_files_were_discovered(self, testrex_survey):
        minimum = testrex_survey.settings.min_test_files

        assert len(testrex_survey.every_test_file) >= minimum, (
            "found %d test files under %s, fewer than min_test_files (%d)" % (
                len(testrex_survey.every_test_file), testrex_survey.settings.tests_dir, minimum))

    def test_every_test_file_lives_in_a_suite(self, testrex_survey):
        # pytest collects a test file anywhere under the tests directory, but
        # none of these rules read one outside the suites
        stray = [testrex_survey.relative(path) for path in testrex_survey.stray_files]

        assert not stray, f"outside the suites {list(testrex_survey.settings.suites)}: {stray}"

    def test_every_suite_was_discovered(self, testrex_survey):
        empty = [
            testrex_survey.relative(suite) for suite in testrex_survey.settings.suite_dirs
            if not any(path.startswith(suite + os.sep) for path in testrex_survey.every_test_file)]

        assert not empty, f"no tests found under {empty}"

    ###########################################################
    # File hygiene
    ###########################################################

    def test_no_test_is_defined_twice(self, test_file):
        # The second definition wins and the first never runs.
        duplicates = hygiene.duplicate_tests(parsed(test_file))

        assert not duplicates, f"defined more than once: {duplicates}"

    def test_no_test_method_is_defined_twice_within_a_class(self, test_file):
        duplicates = hygiene.duplicate_test_methods(parsed(test_file))

        assert not duplicates, f"defined more than once: {duplicates}"

    def test_no_helper_is_defined_twice(self, test_file):
        # The same hazard, and harder to notice because nothing stops collecting.
        duplicates = hygiene.duplicate_definitions(parsed(test_file))

        assert not duplicates, f"defined more than once: {duplicates}"

    def test_no_constant_is_assigned_twice(self, test_file):
        # A second module level assignment quietly replaces the first, so tests
        # above it and below it run against different values.
        duplicates = hygiene.duplicate_constants(parsed(test_file))

        assert not duplicates, f"assigned more than once: {duplicates}"

    def test_module_imports_stay_at_the_top(self, test_file):
        # An import buried between sections reads as belonging to that section,
        # and the next file to be split moves the section without it.
        late = hygiene.late_imports(parsed(test_file))

        assert not late, f"imported below the header at line(s) {late}"

    def test_a_test_file_stays_a_readable_size(self, test_file, testrex_survey):
        # Past this, split it into a directory of the same name with one file
        # per area and shared helpers beside them.
        length = hygiene.line_count(test_file)

        assert length <= testrex_survey.settings.max_lines, f"{length} lines; split it into a package of the same name"

    def test_process_state_is_not_changed_directly(self, test_file):
        # monkeypatch undoes its changes at teardown; a direct change to
        # os.environ, the working directory, sys.path and the like lasts for
        # the rest of the process, so every later test silently inherits it.
        found = practices.process_mutations(parsed(test_file))

        assert not found, f"changes the process directly instead of through monkeypatch or a fixture: {found}"

    def test_pytest_raises_names_the_error_it_expects(self, test_file):
        # pytest.raises(Exception) passes for any error at all, a typo in the
        # test included; name the error, or match its message.
        found = practices.broad_raises(parsed(test_file))

        assert not found, f"pytest.raises(Exception) without a match, at {found}"

    def test_a_raises_block_holds_only_the_call_that_raises(self, test_file):
        # With more in the block, a line other than the one under test can
        # raise the expected error and the test passes.
        found = practices.crowded_raises(parsed(test_file))

        assert not found, f"pytest.raises blocks with more than one statement, at {found}"

    def test_a_skip_or_xfail_says_why(self, test_file):
        # A skip nobody can explain is a test nobody dares delete or fix.
        found = practices.unexplained_skips(parsed(test_file))

        assert not found, f"skip, xfail or skipif without a reason, at {found}"

    def test_a_suppression_names_what_it_suppresses(self, python_file):
        # A bare noqa or type: ignore also hides the next problem to appear on the line.
        found = standards.blanket_suppressions(library.read_source(python_file))

        assert not found, f"suppressions that silence more than they name: {found}"

    def test_every_test_file_holds_at_least_one_test(self, test_file):
        assert defines_tests(parsed(test_file)), "no tests in a file named like one"

    def test_an_empty_parameter_list_fails_collection(self, pytestconfig):
        # Under pytest's default, a parametrize list that comes back empty skips its test,
        # so a filter that stops matching drops every case it used to run without a failure.
        assert pytestconfig.getini("empty_parameter_set_mark") == "fail_at_collect", (
            "set empty_parameter_set_mark = fail_at_collect in the pytest configuration")

    def test_every_script_test_file_holds_at_least_one_test(self, script_test_file, testrex_survey):
        syntax, tree = testrex_survey.read_script(script_test_file)

        assert hygiene.holds_script_tests(tree, syntax), "no test(...) or it(...) in a file named like a test file"
