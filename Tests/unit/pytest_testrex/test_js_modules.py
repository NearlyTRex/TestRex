# Imports
import os

# Third-party imports
import pytest

# Local imports
from pytest_testrex import dependencies, js_modules


###########################################################
# JavaScript and TypeScript modules
###########################################################

@pytest.mark.parametrize("name, source, expected", [
    ("a.ts", 'import { a } from "./a";\nimport b = require("./b");\n', [("./a", 1), ("./b", 2)]),
    ("a.ts", 'import type { A } from "./a";\nexport type { B } from "./b";\n', []),
    ("a.ts", 'import { type A } from "./a";\nconst x = <number>y;\n', [("./a", 1)]),
    ("a.tsx", 'import V from "./v";\nconst x = <V a={1} />;\nconst l = import("./w");\n', [("./v", 1), ("./w", 3)]),
    ("a.jsx", 'import V from "./v";\nconst x = <V />;\n', [("./v", 1)]),
    ("a.js", "require();\nrequire(name);\nexport const own = 1;\n", []),
])
def test_a_script_names_the_modules_it_runs(name, source, expected):
    assert js_modules.imported_modules(name, source) == expected


# The files main.ts under src depends on, by paths from the repository root
@pytest.fixture
def resolved(write_file, tmp_path):
    def resolve(name, files, **js_aliases):
        write_file("src/app/main.ts", f'import "{name}";\n')
        for relative, text in files.items():
            write_file(relative, text)
        aliases = {prefix: str(tmp_path / path) for prefix, path in js_aliases.items()}
        _, found = dependencies.read_dependencies([str(tmp_path / "src")], str(tmp_path), aliases)
        return [os.path.relpath(dependency.target, tmp_path) for dependency in found]
    return resolve


@pytest.mark.parametrize("name, target", [
    ("./a", "src/app/a.ts"),
    ("./a.js", "src/app/a.ts"),
    ("./a.js", "src/app/a.tsx"),
    ("./a.mjs", "src/app/a.mts"),
    ("../b", "src/b/index.tsx"),
])
def test_a_relative_name_finds_typescript(resolved, name, target):
    assert resolved(name, {target: ""}) == [target]


def test_a_config_alias_is_followed_through_what_it_extends(resolved):
    files = {
        "tsconfig.base.json": '{"compilerOptions": {"paths": {"@lib/*": ["./src/lib/*"]}}}',
        "tsconfig.json": '{\n  // the app\n  "extends": "./tsconfig.base", /* "x" */\n  "compilerOptions": {"strict": true,},\n}\n',
        "src/lib/a.ts": ""}

    assert resolved("@lib/a", files) == ["src/lib/a.ts"]
    assert resolved("other/a", files) == []


def test_the_nearest_config_holds_and_its_most_specific_pattern_wins(resolved):
    files = {
        "tsconfig.json": '{"compilerOptions": {"paths": {"@/*": ["./src/wrong/*"]}}}',
        "src/jsconfig.json": '{"compilerOptions": {"paths": {"@/*": ["./*"], "@/x/*": ["./gone/*", "./y/*"], "exact": ["./b.ts"]}}}',
        "src/wrong/a.ts": "", "src/x/a.ts": "", "src/y/a.ts": "", "src/b.ts": ""}

    assert resolved("@/x/a", files) == ["src/y/a.ts"]
    assert resolved("exact", files) == ["src/b.ts"]
    assert resolved("exactly", files) == []


def test_a_base_url_makes_bare_names_files(resolved):
    files = {"tsconfig.json": '{"compilerOptions": {"baseUrl": "src"}}', "src/lib/a.ts": ""}

    assert resolved("lib/a", files) == ["src/lib/a.ts"]


def test_configs_that_extend_each_other_a_package_or_nothing_end(resolved):
    files = {
        "tsconfig.json": '{"extends": ["./other.json", "@some/package", "./missing"]}',
        "other.json": '{"extends": "./tsconfig.json", "compilerOptions": {"paths": {"~/*": ["src/*"]}}}', "src/a.ts": ""}

    assert resolved("~/a", files) == ["src/a.ts"]


def test_a_config_that_does_not_parse_is_an_error(resolved):
    with pytest.raises(ValueError, match = "tsconfig.json does not parse, so its path aliases are unknown"):
        resolved("@/a", {"tsconfig.json": "{"})


def test_a_configured_alias_maps_its_longest_prefix(resolved):
    files = {"src/lib/a.ts": "", "src/deep/a.ts": ""}

    assert resolved("/lib/a", files, **{"/": "src"}) == ["src/lib/a.ts"]
    assert resolved("/lib/a", files, **{"/": "src", "/lib/": "src/deep"}) == ["src/deep/a.ts"]


def test_scripts_in_one_directory_share_its_config(resolved):
    files = {"tsconfig.json": '{"compilerOptions": {"paths": {"@/*": ["src/*"]}}}', "src/a.ts": "",
             "src/app/other.ts": 'import "@/a";\n'}

    assert resolved("@/a", files) == ["src/a.ts", "src/a.ts"]


def test_the_search_for_a_config_ends_at_the_filesystem_root():
    assert js_modules.Aliases({}, "/not/above").config_for(os.path.abspath(os.sep)) == {}
