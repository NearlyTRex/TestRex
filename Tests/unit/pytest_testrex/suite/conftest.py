# Imports
import glob
import os
import subprocess
import textwrap

# Third-party imports
import pytest

# Local imports
from pytest_testrex import branch, lint, settings as settings_module, suite, tools

###########################################################
# Sample repositories
#
# Written with pytester, for the suite to run over the way a repository runs
# it. The clean one passes every rule; the broken one fails every rule at least
# once. eslint, luacheck, clang-format, ruff and tsc are faked, failing a file
# that holds UNUSED; the integration suite runs eslint, luacheck and
# clang-format for real.
###########################################################

META = "from pytest_testrex import suite\n\n\nclass TestRex(suite.TestRex):\n    pass\n"

CLEAN_SETTINGS = """
    [tool.pytest.ini_options]
    empty_parameter_set_mark = "fail_at_collect"

    [tool.testrex]
    suites = ["unit", "integration"]
    signature_packages = ["pkg"]
    library_targets = ["pkg"]
    sealed_programs = ["sudo"]
    doc_style = "comment"
    doc_max_lines = 2
    wrappers = { "json.dumps" = "pkg.serialization.dumps" }
    wrapper_modules = ["pkg/serialization.py"]
    command_paths = ["pkg/cli.py"]
    require_tests_for = ["lib"]
    js_sources = ["lib"]
    lua_sources = ["lib/greet.lua"]
    cpp_sources = ["lib"]
    standards = [
        "no-print", "no-exit", "mutable-defaults", "bare-except", "silent-except", "import-time-io",
        "no-narration", "commented-out-code", "blanket-suppression", "long-functions", "long-modules",
        "import-cycles",
    ]
    architecture_sources = ["pkg", "lib"]
    layers = ["pkg/cli", "pkg | lib"]
    design_sources = ["pkg", "lib"]
    type_sources = ["pkg"]
    js_type_sources = ["lib"]
    dependency_sources = ["pkg"]
    approved_dependencies = ["setuptools"]
    dead_code_allowed = ["Child", "read", "run", "?reet"]
    """

CLEAN_FILES = {
    "requirements.txt": "",
    "pkg/__init__.py": "",
    "pkg/mod.py": """
        # The method every tool overrides
        class Base:
            # Hand a back unchanged
            def run(self, a):
                return a


        # A tool that pairs its input with an optional extra
        class Child(Base):
            # Pair a with b
            def run(self, a, b = None):
                return a, b


        # Everything in a UTF-8 text file
        def read(path):
            with open(path, encoding = "utf-8") as handle:
                return handle.read()
        """,
    "pkg/serialization.py": """
        import json


        # Data as JSON text with sorted keys
        def dumps(data):
            return json.dumps(data, sort_keys = True)
        """,
    "pkg/cli.py": """
        import sys


        # Print the arguments and exit with success
        def main(args):
            print(args)
            sys.exit(0)
        """,
    "pkg/big.py": "",
    "lib/greet.js": "exports.greet = (name) => `hello ${name}`;\n",
    "lib/greet.lua": "return { greet = function(name) return 'hello ' .. name end }\n",
    "lib/greet.h": "int Greet(int name);\n",
    "lib/greet.cpp": "int Greet(int name) { return name + 1; }\n",
    "Tests/unit/lib/greet.test.cpp": """
        #include "lib/greet.h"
        #include <gtest/gtest.h>

        TEST(Greet, AddsOne) { EXPECT_EQ(Greet(1), 2); }

        TEST(Greet, SkipsWithAReason) {
            if (Greet(0) != 1) {
                GTEST_SKIP() << "shows the reason";
            }
            EXPECT_EQ(Greet(0), 1);
        }
        """,
    "Tests/integration/lib/greet.test.js": """
        const test = require("node:test");
        const assert = require("node:assert");
        const { greet } = require("../../../lib/greet.js");

        test("greets", () => {
            assert.strictEqual(greet("you"), "hello you");
        });
        """,
    "Tests/integration/lib/greet_spec.lua": """
        local greet = require("lib.greet").greet

        describe("greet", function()
            it("greets", function()
                assert.are.equal("hello you", greet("you"))
            end)
        end)
        """,
    "Tests/unit/pkg/test_mod.py": """
        import pytest


        def double(value):
            return value * 2


        def test_double():
            assert double(2) == 4


        class TestMore:
            def test_twice(self):
                with pytest.raises(TypeError):
                    double(None)
        """,
    "Tests/unit/pkg/test_serialization.py": """
        from pkg.serialization import dumps


        def test_keys_are_sorted():
            assert dumps({"b": 1, "a": 2}) == '{"a": 2, "b": 1}'
        """,
    "Tests/unit/pkg/test_cli.py": """
        import pytest

        from pkg.cli import main


        def test_main_exits_with_success(capsys):
            with pytest.raises(SystemExit) as exited:
                main(["x"])

            assert exited.value.code == 0
            assert capsys.readouterr().out == "['x']\\n"
        """,
    "Tests/unit/pkg/test_big/conftest.py": "",
    "Tests/unit/pkg/test_big/test_area.py": "def test_area():\n    assert len('ab') == 2\n",
    "Tests/integration/pkg/test_mod.py": """
        import subprocess

        import pytest

        pytestmark = [pytest.mark.integration, pytest.mark.requires_binary("python3")]


        def test_runs():
            assert subprocess.run(["python3", "-c", "pass"], check = False).returncode == 0
        """,
}

BROKEN_SETTINGS = """
    [tool.testrex]
    suites = ["unit", "integration", "empty"]
    max_lines = 60
    min_test_files = 100
    signature_packages = ["pkg"]
    library_targets = ["pkg"]
    doc_style = "comment"
    doc_max_lines = 1
    max_module_lines = 20
    wrappers = { "json.dumps" = "pkg.serialization.dumps" }
    standards = [
        "no-print", "no-exit", "mutable-defaults", "bare-except", "silent-except", "import-time-io",
        "no-narration", "commented-out-code", "blanket-suppression", "long-functions", "long-modules",
        "import-cycles",
    ]
    architecture_sources = ["pkg", "native", "nowhere"]
    layers = ["native/ui", "native/core"]
    max_dependencies = 1
    design_sources = ["pkg", "native", "nowhere"]
    type_sources = ["pkg"]
    js_type_sources = ["native"]
    dependency_sources = ["pkg"]
    approved_dependencies = ["setuptools"]
    max_complexity = 3
    max_parameters = 1
    max_methods = 1
    min_duplicate_tokens = 20
    """

BROKEN_MOD_TESTS = """
    import os
    import subprocess
    import shutil

    import pytest

    LIMIT = 1
    LIMIT = 2


    def helper():
        return 1


    def helper():
        return 2


    def shared(value):
        return value + 1


    def test_twice():
        assert shared(1) == 2


    def test_twice():
        assert shared(2) == 3


    def test_unchecked():
        shared(1)


    def test_conditional(flag):
        if flag:
            assert shared(1)


    def test_tautology():
        assert True


    def test_weak():
        assert shared(1) is not None


    def test_swallowed():
        try:
            shared(None)
        except TypeError:
            pass
        assert shared(1) == 2


    def test_generator():
        boom = lambda: (_ for _ in ()).throw(ValueError("x"))
        with pytest.raises(ValueError):
            boom()


    def test_gate():
        if not shutil.which("git"):
            pytest.skip("no git")
        assert shared(1) == 2


    @pytest.mark.requires_binary(NAME)
    def test_computed():
        assert shared(1) == 2


    def test_undeclared():
        assert subprocess.run(["git", "status"], check = False).returncode == 0


    def test_shell(shell_sandbox):
        assert shell_sandbox


    def leak():
        os.environ["LEAK"] = "1"


    def test_broad():
        with pytest.raises(Exception):
            shared(None)


    def test_crowded():
        with pytest.raises(TypeError):
            value = None
            shared(value)


    @pytest.mark.skip
    def test_skipped():
        assert shared(1) == 2


    UNUSED = 1  # noqa


    class TestDuplicate:
        def test_x(self):
            assert shared(1) == 2

        def test_x(self):
            assert shared(1) == 2


    import json
    """

BROKEN_FILES = {
    "pkg/__init__.py": "",
    "pkg/mod.py": """
        import json
        import os  # noqa
        import sys

        from pkg import orphan

        HOME = os.environ["HOME"]


        class Base:
            def run(self, a):
                return a


        class Child(Base):
            def run(self, b):
                return b


        def read(path):
            with open(path) as handle:
                return handle.read()


        # Read the file
        def read_file(path):
            \"\"\"Read it.

            Args:
                name: Gone.
            \"\"\"
            return path


        # Save data as JSON,
        # then stop
        def save(data, seen=[]):
            print(json.dumps(data))
            sys.exit(1)
            # x = run()
            # Now fixed


        # Look through nested data
        def guard(data):
            try:
                pass
            except:
                pass
            for a in data:
                for b in a:
                    for c in b:
                        if c:
                            pass
        """,
    "pkg/orphan.py": "from pkg import mod\nVALUE = 1  # pragma: no cover\n",
    "native/ui/view.h": '#include "native/core/log.h"\n#include "native/core/file.h"\n',
    "native/core/log.h": '#include "native/ui/view.h"\n',
    "native/core/file.h": "",
    "native/core/twice.cpp": """
        struct Pair {
            int First(int a, int b) {
                for (;;) {
                    while (a) {
                        if (a) {
                            do { a = a - b; } while (b);
                        }
                    }
                }
            }
            int Second(int a, int b) {
                for (;;) {
                    while (a) {
                        if (a) {
                            do { a = a - b; } while (b);
                        }
                    }
                }
            }
        };
        """,
    "pkg/typed.py": "SIZE: int = 'large'  # TODO\n",
    "pkg/whole.py": "from pkg import mod\n\n\nclass Whole(mod.Child):\n    pass\n",
    "native/ui/view.js": "export const UNUSED = 1;\n",
    "requirements.txt": "unused-package\n",
    "Tests/test_stray.py": "def test_stray():\n    assert len('a') == 1\n",
    "Tests/unit/pkg/test_mod.py": BROKEN_MOD_TESTS,
    "Tests/unit/pkg/test_other.py": """
        import pytest

        pytestmark = pytest.mark.integration


        def shared(value):
            return value + 1


        def test_other():
            assert shared(1) == 2
        """,
    "Tests/unit/pkg/test_empty.py": "VALUE = 1\n",
    "Tests/unit/pkg/test_split.py": "def test_split():\n    assert len('a') == 1\n",
    "Tests/unit/pkg/test_split/cases.py": "def test_hidden():\n    assert len('a') == 1\n",
    "Tests/unit/nowhere/test_lost.py": "def test_lost():\n    assert len('a') == 1\n",
    "Tests/integration/pkg/test_mod.py": "def test_in_process():\n    assert len('a') == 1\n",
    "Tests/empty/README.md": "",
    "Tests/unit/web/empty.test.js": "const UNUSED = 1;\n",
    "Tests/unit/web/greet.test.js": "test('only calls', () => { greet(); });\n",
    "Tests/unit/web/greet_spec.lua": "local UNUSED = 1\nit('only calls', function() greet() end)\n",
    "Tests/unit/web/greet.test.cpp": "int UNUSED = 1; // LCOV_EXCL_LINE\nTEST(DISABLED_Greet, Off) { Greet(); }\n",
}


# Stands in for an eslint or luacheck run: fails when a file holds UNUSED
def fake_lint(files):
    dirty = []
    for path in files:
        with open(path, encoding = "utf-8") as handle:
            if "UNUSED" in handle.read():
                dirty.append(path)
    return subprocess.CompletedProcess(["lint"], 1 if dirty else 0, "\n".join(dirty), "")


# Stands in for a ruff run over a repository: fails when one of its Python files holds UNUSED
def fake_ruff(repo_root, check_format):
    return [fake_lint(glob.glob(os.path.join(repo_root, "**", "*.py"), recursive = True))]


# Stands in for a tsc run: one error when a script holds UNUSED
def fake_tsc(loaded, config, sources):
    dirty = fake_lint([path for source in sources for path in glob.glob(os.path.join(source, "**", "*.js"), recursive = True)])
    return [tools.TSC_ERROR.match(f"{dirty.stdout}(1,1): error TS1: unused")] if dirty.returncode else []


# The linters and tsc installed and faked, and a branch that changed one file, for a run in this process


# The linters and tsc installed and faked, and a branch that changed one file, for a run in this process
@pytest.fixture
def linters(monkeypatch):
    monkeypatch.setattr(lint, "installed", lambda program: True)
    monkeypatch.setattr(lint, "ruff_command", lambda: ["ruff"])
    monkeypatch.setattr(lint, "run_ruff", fake_ruff)
    monkeypatch.setattr(tools, "run_tsc", fake_tsc)
    monkeypatch.setattr(branch, "changed", lambda repo_root: branch.Changed("main", frozenset(["native/core/twice.cpp"])))
    monkeypatch.setattr(lint, "run_eslint", lambda repo_root, configured, files: fake_lint(files))
    monkeypatch.setattr(lint, "run_luacheck", lambda repo_root, configured, tests, sources: [fake_lint(tests), fake_lint(sources)])
    monkeypatch.setattr(lint, "run_clang_format", lambda repo_root, program, files: fake_lint(files))


# Writes a repository of these settings and files, with the meta suite in it
@pytest.fixture
def write_repository(pytester):
    def write(settings, files):
        pytester.makepyprojecttoml(textwrap.dedent(settings))
        for relative_path, text in dict({"Tests/unit/meta/test_rex.py": META}, **files).items():
            path = pytester.path / relative_path
            path.parent.mkdir(parents = True, exist_ok = True)
            path.write_text(textwrap.dedent(text).lstrip("\n"), encoding = "utf-8")
        pytester.syspathinsert()
    return write


# Writes the repository that passes every rule
@pytest.fixture
def clean_repository(write_repository):
    return lambda: write_repository(CLEAN_SETTINGS, CLEAN_FILES)


# Writes the repository that fails every rule
@pytest.fixture
def broken_repository(write_repository):
    return lambda: write_repository(BROKEN_SETTINGS, BROKEN_FILES)


# Runs the meta suite over the repository written, with any more arguments
@pytest.fixture
def run_the_suite(pytester):
    return lambda *arguments: pytester.inline_run(os.path.join("Tests", "unit", "meta"), "-p", "no:cacheprovider", *arguments)


# What the suite finds in a repository of these files, for calling a rule by itself
@pytest.fixture
def surveyed(write_file, tmp_path):
    def survey(files, **table):
        for relative_path, text in files.items():
            write_file(relative_path, text)
        return suite.survey(settings_module.from_table(dict({"suites": ["unit"], "integration_suites": []}, **table), str(tmp_path)))
    return survey
