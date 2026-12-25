# Local imports
from pytest_testrex import practices, quality
from pytest_testrex.discovery import checker_names, parsed

###########################################################
# The meta suite's rules over what tests check
#
# Whether each test can fail, and fails for the reason it says.
###########################################################

# The checks, parametrized by the plugin over the files they read
class QualityRules:

    ###########################################################
    # Test quality
    ###########################################################

    def test_no_exception_is_silently_swallowed(self, python_file):
        # except X: pass around a test's steps hides the failure the test
        # exists to catch; expect it with pytest.raises, or assert on what
        # handling it did.
        lines = quality.swallowed_handlers(parsed(python_file))

        assert not lines, f"except handler that does nothing, line(s) {lines}"

    def test_every_test_checks_something(self, test_file, testrex_survey):
        # A test that only calls the code passes unless the code raises,
        # whatever it returns or does.
        unchecked = quality.unchecked_tests(parsed(test_file), checker_names(test_file, testrex_survey.settings.tests_dir))

        assert not unchecked, f"asserts nothing: {unchecked}"

    def test_a_cpp_test_is_neither_disabled_nor_skipped_without_a_reason(self, cpp_test_file, testrex_survey):
        # GoogleTest builds a DISABLED_ test and never runs it, and a bare
        # GTEST_SKIP() reports a skip nobody can explain.
        syntax, tree = testrex_survey.read_script(cpp_test_file)
        found = practices.unexplained_cpp_skips(tree, syntax)

        assert not found, f"tests that never run, or skip without saying why: {found}"

    def test_every_script_test_checks_something(self, script_test_file, testrex_survey):
        # The runner passes a test whose callback only calls the code.
        syntax, tree = testrex_survey.read_script(script_test_file)
        unchecked = quality.unchecked_script_tests(tree, syntax)

        assert not unchecked, f"asserts nothing: {unchecked}"

    def test_every_test_has_a_check_that_always_runs(self, test_file, testrex_survey):
        # Checks only inside an if, a loop or a try may never execute (an
        # empty list, a branch not taken, an exception raised first) and the
        # test passes.
        conditional = quality.conditional_tests(
            parsed(test_file), checker_names(test_file, testrex_survey.settings.tests_dir))

        assert not conditional, f"every check is conditional: {conditional}"

    def test_no_assertion_is_true_by_construction(self, test_file):
        found = quality.tautologies(parsed(test_file))

        assert not found, f"cannot fail: {found}"

    def test_no_test_only_checks_that_a_value_exists_or_has_a_type(self, test_file, testrex_survey):
        # is not None and isinstance pass for nearly any value; assert what it is.
        weak = quality.weak_only_tests(parsed(test_file), checker_names(test_file, testrex_survey.settings.tests_dir))

        assert not weak, f"only checks existence or type: {weak}"

    def test_no_raising_callable_is_built_from_a_generator(self, python_file):
        lines = quality.generator_throws(parsed(python_file))

        assert not lines, f"define a function that raises instead, line(s) {lines}"

    def test_no_helper_is_copied_between_files(self, testrex_survey):
        # A helper pasted into several files is fixed in one and left broken
        # in the rest. Share it from the nearest conftest.py or a *_helpers.py.
        copied = quality.copied_helpers({
            testrex_survey.relative(path): quality.module_helpers(parsed(path)) for path in testrex_survey.all_files})

        assert not copied, f"identical helper defined in several files: {copied}"
