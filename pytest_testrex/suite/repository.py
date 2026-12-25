# Imports
import dataclasses
import os

# Third-party imports
import pytest

# Local imports
from pytest_testrex import layout, library
from pytest_testrex.architecture import ARCHITECTURE_RULES
from pytest_testrex.design import DESIGN_RULES
from pytest_testrex.discovery import (
    SCRIPT_LANGUAGES, discover_python_files, discover_script_tests, parsed_script, script_language)
from pytest_testrex.parsers import ParserMissing
from pytest_testrex.settings import LIBRARY_RULES, Settings
from pytest_testrex.statement_coverage import find_sources

###########################################################
# The files the meta suite reads
#
# Found once from the settings, and handed to each check by the plugin.
###########################################################

# What the meta suite reads, found once from the settings
@dataclasses.dataclass(frozen = True)
class Survey:
    settings: Settings
    test_files: list
    all_files: list
    integration_files: list
    unit_files: list
    stray_files: list
    split_packages: list
    mirror_directories: list
    library_files: list
    script_test_files: list
    source_modules: list

    # A path relative to the tests directory, as it appears in test ids
    def relative(self, path):
        return os.path.relpath(path, self.settings.tests_dir)

    # {argument: (values, ids)} for the checks parametrized over files
    def parameters(self):
        found = {}
        for argument, values in [
                ("test_file", self.test_files), ("python_file", self.all_files),
                ("integration_file", self.integration_files), ("unit_file", self.unit_files),
                ("split_package", self.split_packages), ("mirror_directory", self.mirror_directories),
                ("script_test_file", self.script_test_files), ("cpp_test_file", self.cpp_test_files),
                ("runnable_test_file", self.runnable_test_files)]:
            found[argument] = (values, [self.relative(path) for path in values])
        found["source_module"] = (self.source_modules, list(self.source_modules))
        found["library_rule"] = (list(LIBRARY_RULES), list(LIBRARY_RULES))
        found["architecture_rule"] = (list(ARCHITECTURE_RULES), list(ARCHITECTURE_RULES))
        found["design_rule"] = (list(DESIGN_RULES), list(DESIGN_RULES))
        return found

    # Every test file, Python or standalone
    @property
    def every_test_file(self):
        return self.test_files + self.script_test_files

    # The language of a standalone test file
    def language_of(self, path):
        return script_language(os.path.basename(path), self.settings.script_test_patterns)

    # The GoogleTest files, which the repository's build runs
    @property
    def cpp_test_files(self):
        return [path for path in self.script_test_files if self.language_of(path) == "cpp"]

    # The standalone test files a runner here runs
    @property
    def runnable_test_files(self):
        return [path for path in self.script_test_files if SCRIPT_LANGUAGES[self.language_of(path)].runner]

    # (test files, sources) a language's linter reads
    def lint_files(self, language):
        sources = {
            "javascript": self.settings.js_sources, "lua": self.settings.lua_sources, "cpp": self.settings.cpp_sources}[language]
        tests = [path for path in self.script_test_files if self.language_of(path) == language]
        return tests, find_sources(sources, SCRIPT_LANGUAGES[language].extensions)

    # The standalone test patterns of the languages a source file is written in
    def script_patterns_for(self, source):
        return [pattern for language, patterns in self.settings.script_test_patterns.items()
                if source.endswith(SCRIPT_LANGUAGES[language].extensions) for pattern in patterns]

    # (syntax, tree) of a standalone test file, skipping the test when its
    # language's grammar is not installed
    def read_script(self, path):
        language = self.language_of(path)
        try:
            return SCRIPT_LANGUAGES[language], parsed_script(path, language)
        except ParserMissing as error:
            raise pytest.skip.Exception(str(error)) from error


# Find every file and directory the rules are parametrized over
def survey(settings):
    ignored = settings.ignored_dirs
    test_files = discover_python_files(settings.suite_dirs, True, ignored)
    integration_files = discover_python_files(settings.integration_dirs, True, ignored)
    script_patterns = settings.script_test_patterns
    return Survey(
        settings = settings,
        test_files = test_files,
        all_files = discover_python_files(settings.suite_dirs, False, ignored),
        integration_files = integration_files,
        unit_files = [path for path in test_files if path not in integration_files
                      and not layout.is_meta(os.path.dirname(path), settings.tests_dir, settings.meta_dirs)],
        stray_files = sorted(set(discover_python_files((settings.tests_dir,), True, ignored)) - set(test_files)),
        split_packages = layout.discover_split_packages(settings.suite_dirs, ignored),
        mirror_directories = layout.discover_mirror_directories(
            settings.suite_dirs, ignored, [pattern for patterns in script_patterns.values() for pattern in patterns]),
        library_files = library.discover_library_files(settings.library_targets),
        script_test_files = discover_script_tests(settings.suite_dirs, script_patterns, ignored),
        source_modules = [
            path for path in layout.discover_source_modules(
                settings.repo_root, settings.tested_sources, settings.source_extensions, settings.tests_dir)
            if os.path.join(settings.repo_root, path) not in settings.tests_not_required])
