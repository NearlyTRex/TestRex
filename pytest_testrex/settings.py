# Imports
import dataclasses
import os
import tomllib
import typing

# Local imports
from pytest_testrex.architecture import ARCHITECTURE_RULES, layer_members
from pytest_testrex.design import DESIGN_RULES
from pytest_testrex.documentation import DOC_STYLES
from pytest_testrex.standards import STANDARDS

###########################################################
# Settings
#
# A repository opts in with a [tool.testrex] table in its pyproject.toml,
# found by walking up from pytest's rootdir. Without one the plugin does
# nothing, so installing it never changes another project's run. Every path
# is relative to the directory holding that pyproject.toml.
###########################################################

DEFAULT_FIXTURE_PROGRAMS = {
    "shell_sandbox": ["bash", "unshare"],
    "shell_traced_env": ["bash"],
    "js_traced_env": ["node"],
    "lua_traced_env": ["lua5.4|lua|luajit"],
}

# A table's values are of any type until check_types has compared them with these
DEFAULTS: dict[str, typing.Any] = {
    # Where the suites live, and their names under it
    "tests_dir": "Tests",
    "suites": ["unit", "integration"],
    # Suites whose files need a program outside the process, and say which
    "integration_suites": ["integration"],
    # The marker every integration file sets on the whole module, so
    # `pytest -m "not integration"` leaves them out; empty turns the rule off
    "integration_marker": "integration",
    # Directories under tests_dir that mirror nothing on purpose
    "meta_dirs": ["unit/meta"],
    # Directories under tests_dir that hold data, not tests; never read
    "data_dirs": [],
    # What a split test_<name>/ package may cover besides a source directory
    "source_extensions": [".py", ".sh", ".js", ".mjs", ".cjs", ".lua", ".cpp", ".cc", ".cxx"],
    "max_lines": 900,
    # Fewer test files than this means discovery is looking in the wrong place
    "min_test_files": 1,
    # Markers that declare a program a test needs; requires_binary is built in,
    # and any other needs a pytest_testrex_requirement_checkers hook to enforce it
    "requirement_markers": ["requires_binary"],
    # Standalone test files run as one pytest item each, by node --test and
    # busted; an empty list turns the language off
    "js_test_patterns": ["*.test.js", "*.test.mjs", "*.test.cjs"],
    "lua_test_patterns": ["*_spec.lua"],
    # GoogleTest files, which the repository's build compiles and runs; the
    # rules only read them
    "cpp_test_patterns": ["*.test.cpp", "*_test.cpp"],
    # Code eslint and luacheck read besides those test files: files, or
    # directories searched for the language's extensions
    "js_sources": [],
    "lua_sources": [],
    # C++ clang-format reads besides the C++ test files: files, or directories
    # searched for .cpp, .cc, .cxx, .h and .hpp
    "cpp_sources": [],
    # Linter configs; empty uses the repository's own, else the shipped default
    "eslint_config": "",
    "luacheck_config": "",
    # The clang-format to run, such as clang-format-23 to match the compiler;
    # it reads the repository's .clang-format
    "clang_format": "clang-format",
    # Fixtures that need programs, and which, beyond the built-in shell ones
    "fixture_programs": {},
    # Pylint over the tests; empty uses the rcfile shipped with the plugin
    "pylint_rcfile": "",
    # Library code held to a few pylint rules its own linter lacks
    "library_targets": [],
    "library_rules": ["unspecified-encoding"],
    # library_targets held to pylint; empty uses the library rcfile shipped with the plugin
    "pylint_source": True,
    "pylint_source_rcfile": "",
    # ruff over the repository, under its own config, else the defect rules
    # Workflows' CI selects; ruff_format also holds it to ruff's formatting
    "ruff": True,
    "ruff_format": False,
    # Packages whose overrides must keep their base method's signature
    "signature_packages": [],
    # Programs a test may never start for real
    "sealed_programs": [],
    # Refuse in-process outbound connections unless a test is marked allow_network
    "block_network": True,
    # Refuse a program a test starts without declaring it
    "block_undeclared_programs": True,
    # How library_targets document public code: "comment", "docstring" or "either"
    "doc_style": "",
    # Most lines a definition's description may run to; 0 sets no limit
    "doc_max_lines": 0,
    # {call: what to use instead} for calls the library makes through a wrapper,
    # and the wrappers' own files, which make the calls
    "wrappers": {},
    "wrapper_modules": [],
    # Built-in coding standards library_targets are held to
    "standards": [],
    # Command entry points, which may print and exit
    "command_paths": [],
    # The long-functions and long-modules standards' limits
    "max_function_lines": 40,
    "max_nesting": 3,
    "max_module_lines": 900,
    # Directories or files, in any language the plugin reads, whose dependencies the
    # architecture rules check; empty turns them off
    "architecture_sources": [],
    # {prefix: path} for JavaScript and TypeScript names a bundler or web server maps to
    # files, such as "@/"; those in a tsconfig.json or jsconfig.json are found by themselves
    "js_aliases": {},
    # The layers, the top one first: paths from the repository root, "a | b" for several
    # in one layer. Each may depend only on the layers below it
    "layers": [],
    # The most files one may depend on; and the most for a hub, a file more than
    # hub_dependents others depend on
    "max_dependencies": 20,
    "hub_dependents": 20,
    "max_hub_dependencies": 5,
    # Directories or files, in any language the plugin reads, held to the design rules; empty
    # turns them off. Function lines and nesting take the long-functions standard's limits
    "design_sources": [],
    "max_complexity": 12,
    "max_parameters": 6,
    "max_methods": 30,
    # The shortest stretch of repeated code to report, in tokens: names, operators and literals
    "min_duplicate_tokens": 70,
    # Names, as globs, that something outside the repository calls, such as "pytest_*"
    "dead_code_allowed": [],
    # Python held to basedpyright, and how strictly when the repository has no pyright config
    "type_sources": [],
    "type_mode": "standard",
    # Directories or files, Python or JavaScript, that may import only declared packages, and
    # must use each one that is
    "dependency_sources": [],
    # The packages any requirements file, pyproject.toml or package.json may declare, as globs;
    # empty approves everything
    "approved_dependencies": [],
    # JavaScript and TypeScript held to the TypeScript compiler's types, under the nearest
    # tsconfig.json or jsconfig.json when there is one, else type_mode
    "js_type_sources": [],
    # Scripts under design_sources that something else loads, such as a page or a framework, so
    # nothing here need import what they export; as globs from the repository root
    "js_entries": [],
    # Fail when a test runs less than every line a branch wrote or edited
    "changed_line_coverage": False,
    # Run the tests in an order that each commit changes
    "shuffle": False,
    # Every module of library_targets, and of these further directories or
    # files, has tests mirroring it
    "require_tests": True,
    "require_tests_for": [],
    # Files under those that are not modules, such as a shipped config; each
    # wants a comment saying why it needs no tests
    "tests_not_required": [],
    # Fail on a no-cover pragma, and on a coverage omit or exclusion pattern not listed here
    "check_coverage_config": True,
    "coverage_omit_allowed": ["Tests/*", ".venv/*", "venv/*"],
    "coverage_exclude_allowed": ["if __name__ == .__main__.:"],
    # {library rule: findings allowed}, to adopt a rule before every finding is
    # fixed; a count that drops must be lowered, so progress is never lost
    "baseline": {},
}

# The rules over library code, by the names baseline counts them under
LIBRARY_RULES = ("documented", "doc-sections", "doc-length", "doc-paraphrase", "wrappers") + STANDARDS

# Everything a baseline may count: the library, architecture and design rules, and pylint's
# messages over the library
BASELINE_RULES = LIBRARY_RULES + ARCHITECTURE_RULES + DESIGN_RULES + ("pylint-source",)


# Settings taken as they are, lists as tuples
KEPT_SETTINGS = (
    "suites", "integration_suites", "integration_marker", "source_extensions", "max_lines", "min_test_files",
    "js_test_patterns", "lua_test_patterns", "cpp_test_patterns", "clang_format", "library_rules", "signature_packages", "block_network",
    "block_undeclared_programs", "doc_style",
    "doc_max_lines", "standards", "max_function_lines", "max_nesting", "max_module_lines", "ruff", "ruff_format",
    "pylint_source", "require_tests", "check_coverage_config", "coverage_omit_allowed", "coverage_exclude_allowed",
    "layers", "max_dependencies", "hub_dependents", "max_hub_dependencies",
    "max_complexity", "max_parameters", "max_methods", "min_duplicate_tokens", "dead_code_allowed", "type_mode",
    "approved_dependencies", "shuffle", "js_entries", "changed_line_coverage")

# How strictly types are checked, by basedpyright's names
TYPE_MODES = ("basic", "standard", "strict")


# A [tool.testrex] table that names or types a setting wrongly
class SettingsError(Exception):
    pass


# The [tool.testrex] settings, with every path absolute
@dataclasses.dataclass(frozen = True, eq = False)
class Settings:
    repo_root: str
    tests_dir: str
    suites: tuple
    integration_suites: tuple
    integration_marker: str
    meta_dirs: tuple
    data_dirs: tuple
    source_extensions: tuple
    max_lines: int
    min_test_files: int
    js_test_patterns: tuple
    lua_test_patterns: tuple
    cpp_test_patterns: tuple
    js_sources: tuple
    lua_sources: tuple
    cpp_sources: tuple
    eslint_config: str
    luacheck_config: str
    clang_format: str
    requirement_markers: tuple
    fixture_programs: dict
    pylint_rcfile: str
    library_targets: tuple
    library_rules: tuple
    pylint_source: bool
    pylint_source_rcfile: str
    ruff: bool
    ruff_format: bool
    signature_packages: tuple
    sealed_programs: frozenset
    block_network: bool
    block_undeclared_programs: bool
    doc_style: str
    doc_max_lines: int
    wrappers: dict
    wrapper_modules: tuple
    standards: tuple
    command_paths: tuple
    max_function_lines: int
    max_nesting: int
    max_module_lines: int
    architecture_sources: tuple
    js_aliases: dict
    layers: tuple
    max_dependencies: int
    hub_dependents: int
    max_hub_dependencies: int
    design_sources: tuple
    max_complexity: int
    max_parameters: int
    max_methods: int
    min_duplicate_tokens: int
    dead_code_allowed: tuple
    type_sources: tuple
    type_mode: str
    dependency_sources: tuple
    approved_dependencies: tuple
    js_type_sources: tuple
    js_entries: tuple
    changed_line_coverage: bool
    shuffle: bool
    require_tests: bool
    require_tests_for: tuple
    tests_not_required: tuple
    check_coverage_config: bool
    coverage_omit_allowed: tuple
    coverage_exclude_allowed: tuple
    baseline: dict

    # A path as it reads from the repository root
    def relative(self, path):
        return os.path.relpath(path, self.repo_root)

    # The suites, as directories
    @property
    def suite_dirs(self):
        return tuple(os.path.join(self.tests_dir, suite) for suite in self.suites)

    # The integration suites, as directories
    @property
    def integration_dirs(self):
        return tuple(os.path.join(self.tests_dir, suite) for suite in self.integration_suites)

    # {language: file name patterns} for the standalone test files
    @property
    def script_test_patterns(self):
        return {"javascript": self.js_test_patterns, "lua": self.lua_test_patterns, "cpp": self.cpp_test_patterns}

    # The data directories, which no rule reads
    @property
    def ignored_dirs(self):
        return tuple(os.path.join(self.tests_dir, path) for path in self.data_dirs)

    # The sources whose every module needs tests; none when require_tests is off
    @property
    def tested_sources(self):
        return self.library_targets + self.require_tests_for if self.require_tests else ()

    # The pylint rcfile the tests are held to: the repository's own, else the shipped one
    @property
    def rcfile(self):
        if self.pylint_rcfile:
            return self.pylint_rcfile
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "pylintrc")

    # The pylint rcfile the library is held to: the repository's own, else the shipped one
    @property
    def source_rcfile(self):
        if self.pylint_source_rcfile:
            return self.pylint_source_rcfile
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "library-pylintrc")


# Whether a value is of the type, a bool counting only as a bool and not as the int it subclasses
def is_exactly(value, expected):
    return isinstance(value, expected) and isinstance(value, bool) == (expected is bool)


# Refuse settings the plugin doesn't know, and values of the wrong type
def check_types(table):
    for key, value in table.items():
        if key not in DEFAULTS:
            raise SettingsError("[tool.testrex] has no setting %r; known: %s" % (key, ", ".join(sorted(DEFAULTS))))
        expected = type(DEFAULTS[key])
        if not is_exactly(value, expected):
            raise SettingsError("[tool.testrex] %s must be a %s, not %r" % (key, expected.__name__, value))


# The library rule settings name only rules, styles and counts that exist
def check_library_settings(values):
    if values["doc_style"] not in ("",) + DOC_STYLES:
        raise SettingsError("[tool.testrex] doc_style must be one of %s, not %r" % (list(DOC_STYLES), values["doc_style"]))
    unknown = sorted(set(values["standards"]) - set(STANDARDS))
    if unknown:
        raise SettingsError("[tool.testrex] standards has no %s; known: %s" % (unknown, ", ".join(STANDARDS)))
    unknown = sorted(set(values["baseline"]) - set(BASELINE_RULES))
    if unknown:
        raise SettingsError("[tool.testrex] baseline has no rule %s; known: %s" % (unknown, ", ".join(BASELINE_RULES)))
    if min(values["max_function_lines"], values["max_nesting"], values["max_module_lines"]) < 1:
        raise SettingsError("[tool.testrex] max_function_lines, max_nesting and max_module_lines must be at least 1")
    if values["doc_max_lines"] < 0:
        raise SettingsError("[tool.testrex] doc_max_lines must be 0 (no limit) or more, not %d" % values["doc_max_lines"])
    counts = [rule for rule, count in values["baseline"].items() if not is_exactly(count, int) or count < 0]
    if counts:
        raise SettingsError("[tool.testrex] baseline counts must be whole numbers of findings: %s" % sorted(counts))


# The architecture settings fit together: limits that can be met, and layers over some sources, each named once
def check_architecture_settings(values):
    if min(values["max_dependencies"], values["hub_dependents"], values["max_hub_dependencies"]) < 1:
        raise SettingsError("[tool.testrex] max_dependencies, hub_dependents and max_hub_dependencies must be at least 1")
    if values["layers"] and not values["architecture_sources"]:
        raise SettingsError("[tool.testrex] layers needs architecture_sources, the code it holds to them")
    names = [name for layer in layer_members(values["layers"]) for name in layer]
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated or "" in names:
        raise SettingsError("[tool.testrex] layers must name each path once, and no empty one: %s" % (repeated or names))


# The design settings are limits that can be met, and a type checking mode there is
def check_design_settings(values):
    limits = ("max_complexity", "max_parameters", "max_methods", "min_duplicate_tokens")
    if min(values[name] for name in limits) < 1:
        raise SettingsError("[tool.testrex] %s must be at least 1" % " and ".join([", ".join(limits[:-1]), limits[-1]]))
    if values["type_mode"] not in TYPE_MODES:
        raise SettingsError("[tool.testrex] type_mode must be one of %s, not %r" % (list(TYPE_MODES), values["type_mode"]))


# Settings that name paths, made absolute against repo_root; an empty single
# path stays empty, meaning the default
PATH_SETTINGS = (
    "library_targets", "wrapper_modules", "command_paths", "js_sources", "lua_sources", "cpp_sources",
    "require_tests_for", "tests_not_required", "architecture_sources",
    "design_sources", "type_sources", "js_type_sources", "dependency_sources")
FILE_SETTINGS = ("pylint_rcfile", "eslint_config", "luacheck_config", "pylint_source_rcfile")


# {setting: absolute path or paths} for the settings that name them
def absolute_paths(values, repo_root):
    found: dict[str, typing.Any] = {
        key: tuple(os.path.normpath(os.path.join(repo_root, path)) for path in values[key]) for key in PATH_SETTINGS}
    found.update({key: os.path.join(repo_root, values[key]) if values[key] else "" for key in FILE_SETTINGS})
    return found


# The [tool.testrex] table in pyproject.toml, merged over the defaults, with
# paths made absolute against repo_root
def from_table(table, repo_root):
    check_types(table)
    values: dict[str, typing.Any] = dict(DEFAULTS, **table)
    unknown_suites = sorted(set(values["integration_suites"]) - set(values["suites"]))
    if unknown_suites:
        raise SettingsError("[tool.testrex] integration_suites names suites not in suites: %s" % unknown_suites)
    check_library_settings(values)
    check_architecture_settings(values)
    check_design_settings(values)
    kept: dict[str, typing.Any] = {
        key: tuple(value) if isinstance(value, list) else value for key, value in values.items() if key in KEPT_SETTINGS}
    markers = ["requires_binary"] + [name for name in values["requirement_markers"] if name != "requires_binary"]
    return Settings(
        repo_root = repo_root,
        tests_dir = os.path.join(repo_root, values["tests_dir"]),
        meta_dirs = tuple(os.path.normpath(path) for path in values["meta_dirs"]),
        data_dirs = tuple(os.path.normpath(path) for path in values["data_dirs"]),
        requirement_markers = tuple(markers),
        fixture_programs = {
            name: set(programs) for name, programs in dict(DEFAULT_FIXTURE_PROGRAMS, **values["fixture_programs"]).items()},
        sealed_programs = frozenset(values["sealed_programs"]),
        wrappers = dict(values["wrappers"]),
        baseline = dict(values["baseline"]),
        js_aliases = {prefix: os.path.join(repo_root, path) for prefix, path in values["js_aliases"].items()},
        **absolute_paths(values, repo_root),
        **kept)


# The pyproject.toml at or above start that has a [tool.testrex] table, as
# (path, table), or None
def find_table(start):
    directory = os.path.abspath(start)
    while True:
        path = os.path.join(directory, "pyproject.toml")
        if os.path.isfile(path):
            with open(path, "rb") as handle:
                table = tomllib.load(handle).get("tool", {}).get("testrex")
            if table is not None:
                return path, table
        parent = os.path.dirname(directory)
        if parent == directory:
            return None
        directory = parent


# The settings for the repository at or above start, or None when it has no [tool.testrex] table
def load(start):
    found = find_table(start)
    if found is None:
        return None
    path, table = found
    return from_table(table, os.path.dirname(path))
