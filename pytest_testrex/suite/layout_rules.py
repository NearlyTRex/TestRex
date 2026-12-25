# Imports
import os

# Third-party imports
import pytest

# Local imports
from pytest_testrex import coverage_policy, layout
from pytest_testrex.discovery import SCRIPT_LANGUAGES

###########################################################
# The meta suite's rules over where tests are
#
# Each test mirrors a source, each source has a test, and coverage isn't configured away.
###########################################################

# The checks, parametrized by the plugin over the files they read
class LayoutRules:

    ###########################################################
    # Layout
    ###########################################################

    def test_a_split_package_holds_test_modules(self, split_package):
        assert any(layout.is_test_module_name(name) for name in layout.python_files(split_package)), (
            "no test_<area>.py files inside")

    def test_a_split_package_has_no_uncollected_tests(self, split_package):
        uncollected = layout.uncollected_test_files(split_package)

        assert not uncollected, f"tests outside a test_*.py file are never collected: {uncollected}"

    def test_a_split_package_covers_a_real_module(self, split_package, testrex_survey):
        settings = testrex_survey.settings
        candidates = layout.source_candidates(
            split_package, layout.suite_of(split_package, settings.suite_dirs), settings.repo_root,
            settings.source_extensions)

        assert any(os.path.exists(path) for path in candidates), (
            "no source to mirror; expected one of " + ", ".join(os.path.relpath(path, settings.repo_root) for path in candidates))

    def test_a_split_package_has_no_single_file_twin(self, split_package):
        twin = layout.single_file_twin(split_package)

        assert twin is None, f"{os.path.basename(twin)} and {os.path.basename(split_package)}/ both exist"

    def test_a_test_directory_is_a_split_package_or_mirrors_the_repo(self, mirror_directory, testrex_survey):
        settings = testrex_survey.settings
        targets = layout.mirror_targets(mirror_directory, layout.suite_of(mirror_directory, settings.suite_dirs), settings.repo_root)
        mirrors = layout.is_meta(mirror_directory, settings.tests_dir, settings.meta_dirs) or any(
            os.path.isdir(path) for path in targets)
        name = os.path.basename(mirror_directory)

        assert mirrors, (
            f"'{testrex_survey.relative(mirror_directory)}' mirrors nothing in the repository; "
            f"if it is a split of test_{name}.py, name it test_{name}/")

    def test_a_script_test_mirrors_a_source(self, script_test_file, testrex_survey):
        settings = testrex_survey.settings
        language = testrex_survey.language_of(script_test_file)
        candidates = layout.script_source_candidates(
            script_test_file, layout.suite_of(script_test_file, settings.suite_dirs), settings.repo_root,
            settings.script_test_patterns[language], SCRIPT_LANGUAGES[language].extensions)

        assert any(os.path.exists(path) for path in candidates), (
            "no source to mirror; expected one of " + ", ".join(os.path.relpath(path, settings.repo_root) for path in candidates)
            if candidates else "its name matches no test pattern with a single *, so it mirrors nothing")

    ###########################################################
    # Coverage
    #
    # Every module has tests, and the figure is earned, not configured.
    ###########################################################

    def test_every_source_module_has_tests(self, source_module, testrex_survey):
        candidates = layout.mirrored_tests(
            source_module, testrex_survey.settings.suite_dirs, testrex_survey.script_patterns_for(source_module))

        assert any(os.path.exists(path) for path in candidates), "no tests; expected one of " + ", ".join(
            os.path.relpath(path, testrex_survey.settings.repo_root) for path in candidates)

    def test_coverage_is_not_gamed_with_pragmas_or_exclusions(self, testrex_survey):
        settings = testrex_survey.settings
        if not settings.check_coverage_config:
            pytest.skip("check_coverage_config is off in [tool.testrex]")
        files = coverage_policy.measured_files(settings.repo_root, settings.tests_dir)
        omit, exclude = coverage_policy.declared_exclusions(settings.repo_root)
        cpp_tests, cpp_sources = testrex_survey.lint_files("cpp")
        problems = {
            "no-cover pragmas": coverage_policy.pragma_lines(files, settings.repo_root),
            "C++ exclusion markers": coverage_policy.cpp_marker_lines(cpp_tests + cpp_sources, settings.repo_root),
            "omit patterns": coverage_policy.disallowed(omit, settings.coverage_omit_allowed),
            "exclusion patterns": coverage_policy.disallowed(exclude, settings.coverage_exclude_allowed),
        }
        found = {kind: items for kind, items in problems.items() if items}

        assert not found, f"coverage is raised without a test: {found}"
