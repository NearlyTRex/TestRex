# Imports
import sys

# Third-party imports
import pytest

# Local imports
from pytest_testrex import branch, library, lint

###########################################################
# The meta suite's rules that run a linter
#
# Pylint, ruff, eslint, luacheck and clang-format, each skipped when it isn't installed.
###########################################################

# The checks, parametrized by the plugin over the files they read
class LintRules:

    ###########################################################
    # Pylint
    ###########################################################

    # With the import path the tests run under, so what a test imports resolves for pylint too
    def test_pylint_is_clean_over_all_tests(self, testrex_survey):
        settings = testrex_survey.settings
        roots = lint.import_roots(settings.tests_dir, testrex_survey.all_files) + [path for path in sys.path if path]
        result = lint.run_pylint(
            settings.rcfile, settings.repo_root, roots, *lint.pylint_targets(settings.tests_dir, testrex_survey.all_files))

        assert result.returncode == 0, result.stdout + result.stderr

    def test_the_library_holds_to_the_library_rules(self, testrex_survey):
        settings = testrex_survey.settings
        if not settings.library_targets:
            pytest.skip("no library_targets in [tool.testrex]")
        if not settings.library_rules:
            pytest.skip("no library_rules in [tool.testrex]")
        result = lint.run_pylint(
            settings.rcfile, settings.repo_root, [settings.tests_dir],
            *lint.only_rules(settings.library_rules), *settings.library_targets)

        assert result.returncode == 0, result.stdout + result.stderr

    # The library under the repository's own pylint config, with the import path the
    # tests run under, so imports a conftest made resolvable still resolve
    def test_the_library_is_pylint_clean(self, testrex_survey):
        settings = testrex_survey.settings
        if not settings.library_targets:
            pytest.skip("no library_targets in [tool.testrex]")
        if not settings.pylint_source:
            pytest.skip("pylint_source is off in [tool.testrex]")
        roots = [settings.tests_dir] + [path for path in sys.path if path]
        result = lint.run_pylint(
            settings.source_rcfile, settings.repo_root, roots, "--recursive=y", *settings.library_targets)
        assert not result.returncode & lint.UNFINISHED, result.stdout + result.stderr
        problem = library.ratchet(
            "pylint-source", lint.pylint_messages(result.stdout), settings.baseline.get("pylint-source", 0),
            changed = branch.changed(settings.repo_root))

        assert problem is None, problem

    ###########################################################
    # Ruff
    ###########################################################

    def test_ruff_is_clean(self, testrex_survey):
        settings = testrex_survey.settings
        if not settings.ruff:
            pytest.skip("ruff is off in [tool.testrex]")
        if lint.ruff_command() is None:
            pytest.skip("ruff not installed")
        failures = [result.stdout + result.stderr
                    for result in lint.run_ruff(settings.repo_root, settings.ruff_format) if result.returncode]

        assert not failures, "\n".join(failures)

    ###########################################################
    # eslint, luacheck and clang-format
    ###########################################################

    def test_eslint_is_clean(self, testrex_survey):
        settings = testrex_survey.settings
        tests, sources = testrex_survey.lint_files("javascript")
        if not tests + sources:
            pytest.skip("no JavaScript test files or js_sources")
        if not lint.installed("eslint"):
            pytest.skip("eslint not installed")
        result = lint.run_eslint(settings.repo_root, settings.eslint_config, tests + sources)

        assert result.returncode == 0, result.stdout + result.stderr

    def test_luacheck_is_clean(self, testrex_survey):
        settings = testrex_survey.settings
        tests, sources = testrex_survey.lint_files("lua")
        if not tests + sources:
            pytest.skip("no Lua test files or lua_sources")
        if not lint.installed("luacheck"):
            pytest.skip("luacheck not installed")
        failures = [
            result.stdout + result.stderr
            for result in lint.run_luacheck(settings.repo_root, settings.luacheck_config, tests, sources) if result.returncode]

        assert not failures, "\n".join(failures)

    def test_clang_format_is_clean(self, testrex_survey):
        settings = testrex_survey.settings
        tests, sources = testrex_survey.lint_files("cpp")
        if not tests + sources:
            pytest.skip("no C++ test files or cpp_sources")
        if not lint.installed(settings.clang_format):
            pytest.skip(f"{settings.clang_format} not installed")
        result = lint.run_clang_format(settings.repo_root, settings.clang_format, tests + sources)

        assert result.returncode == 0, result.stdout + result.stderr
