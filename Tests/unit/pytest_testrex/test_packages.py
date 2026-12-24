# Imports
import json

# Third-party imports
import pytest

# Local imports
from pytest_testrex import packages, settings, tools


###########################################################
# Packages
###########################################################

PROJECT = '[project]\nname = "app"\nversion = "1"\ndependencies = ["pytest"%s]\n'


# The settings of a repository holding some files
@pytest.fixture
def configured(write_file, tmp_path):
    def configure(files, **table):
        for relative, text in dict({"pyproject.toml": PROJECT % ""}, **files).items():
            write_file(relative, text)
        return settings.from_table(dict({"dependency_sources": ["src"]}, **table), str(tmp_path))
    return configure


def test_a_package_imported_but_not_declared_is_found(configured):
    loaded = configured({"src/app/__init__.py": "", "src/app/a.py": "import pytest\nimport nosuchpackage\nfrom app import b\n",
                         "src/app/b.py": "import os\n"})

    assert packages.undeclared(loaded) == [
        "src/app/a.py:2: 'nosuchpackage' imported but missing from the dependency definitions (DEP001)"]


def test_the_repositorys_own_modules_are_not_packages(configured):
    loaded = configured({"src/a.py": "import pytest\nimport helper\nimport tools.build\n", "src/helper.py": "", "tools/build.py": ""})

    assert packages.undeclared(loaded) == []


def test_a_package_declared_but_not_imported_is_found(configured):
    loaded = configured({"pyproject.toml": PROJECT % ', "pylint"', "src/a.py": "import pytest\n"})

    assert packages.undeclared(loaded) == ["pyproject.toml: 'pylint' defined as a dependency but not used in the codebase (DEP002)"]


@pytest.mark.parametrize("load", ['importlib.import_module("pylint.lint")', 'importlib.import_module("pylint." + name)'])
def test_a_package_loaded_by_name_counts_as_used(configured, load):
    loaded = configured({"pyproject.toml": PROJECT % ', "pylint"',
                         "src/a.py": f"import importlib\nimport pytest\ndef f(name):\n    return {load}\n"})

    assert packages.undeclared(loaded) == []


def test_a_name_that_is_computed_loads_nothing_known(configured):
    loaded = configured({"src/a.py": "import importlib\ndef f(name):\n    return importlib.import_module(name)\n"})

    assert packages.packages_loaded(loaded) == set()


def test_the_repositorys_own_deptry_settings_hold(configured):
    table = '\n[tool.deptry]\nknown_first_party = ["generated"]\n[tool.deptry.per_rule_ignores]\nDEP002 = ["pylint"]\n'
    loaded = configured({"pyproject.toml": PROJECT % ', "pylint"' + table, "src/a.py": "import pytest\nimport generated\n"})

    assert packages.undeclared(loaded) == []


@pytest.mark.parametrize("own, found", [
    ("", 0), ('\n[tool.deptry]\noptional_dependencies_dev_groups = ["other"]\n', 1),
])
def test_a_development_extra_need_not_be_imported_unless_the_repository_says(configured, own, found):
    extras = '[project.optional-dependencies]\ndev = ["pylint"]\nother = []\n'
    loaded = configured({"pyproject.toml": PROJECT % "" + extras + own, "src/a.py": "import pytest\n"})

    assert len(packages.undeclared(loaded)) == found


def test_deptry_failing_is_not_a_pass(configured):
    loaded = configured({"pyproject.toml": "[tool.deptry]\nnonsense = 1\n", "src/a.py": "import os\n"})

    with pytest.raises(tools.ToolFailed, match = "deptry wrote no report"):
        packages.undeclared(loaded)


def test_a_script_may_import_what_its_nearest_package_json_declares(configured):
    loaded = configured({
        "package.json": json.dumps({"dependencies": {"outer": "1"}}),
        "src/web/package.json": json.dumps({"name": "web", "dependencies": {"vue": "3"}, "devDependencies": {"@scope/tool": "1"}}),
        "src/web/lib/b.js": "", "src/web/tsconfig.json": '{"compilerOptions": {"paths": {"~/*": ["./lib/*"]}}}',
        "src/web/a.ts": """\
            import vue from "vue/dist/vue.js";
            import tool from "@scope/tool/sub";
            import fs from "fs/promises";
            import path from "node:path";
            import own from "web";
            import inner from "#inner";
            import near from "./lib/b.js";
            import gone from "./gone.js";
            import alias from "~/b";
            import outer from "outer";
            import left from "@left/pad/x";
            """})

    assert packages.undeclared(loaded) == [
        "src/web/a.ts:10: 'outer' imported but not in package.json", "src/web/a.ts:11: '@left/pad' imported but not in package.json"]


def test_without_a_package_json_a_script_may_import_no_package(configured):
    assert packages.undeclared(configured({"src/a.js": 'require("lodash");\n'})) == ["src/a.js:1: 'lodash' imported but not in package.json"]


###########################################################
# Approved packages
###########################################################

def test_every_file_that_declares_packages_is_held_to_the_list(configured):
    loaded = configured({
        "pyproject.toml": """\
            [build-system]
            requires = ["setuptools>=69"]
            [project]
            name = "app"
            dependencies = ["requests[socks]>=2; python_version > '3'"]
            [project.optional-dependencies]
            dev = ["Types_PyYAML"]
            [dependency-groups]
            test = ["pytest", {include-group = "lint"}]
            """,
        "tools/requirements-dev.in": "# Tools\n-r other.in\n\nruff==1  # The linter\n./local\ngit+https://example.test/x.git\nnamed @ https://example.test/n.whl\n",
        "requirements.txt": "hidden==1 --hash=sha256:00\n",
        "web/package.json": json.dumps({"dependencies": {"vue": "3"}, "devDependencies": {"@types/node": "1"}}),
        "node_modules/x/package.json": json.dumps({"dependencies": {"theirs": "1"}}),
        ".cache/requirements.txt": "theirs\n", "Tests/data/requirements.txt": "sample\n",
    }, data_dirs = ["data"], approved_dependencies = ["pytest"])

    assert packages.unapproved(loaded) == [f"{path} is not in approved_dependencies" for path in (
        "pyproject.toml: requests", "pyproject.toml: setuptools", "pyproject.toml: types-pyyaml",
        "tools/requirements-dev.in: git+https://example.test/x.git", "tools/requirements-dev.in: named", "tools/requirements-dev.in: ruff",
        "web/package.json: @types/node", "web/package.json: vue")]


def test_an_approval_may_be_a_pattern(configured):
    loaded = configured({"package.json": json.dumps({"dependencies": {"@types/node": "1"}})}, approved_dependencies = ["py*", "@types/*"])

    assert packages.unapproved(loaded) == []
