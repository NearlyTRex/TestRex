# Imports
import os

# Third-party imports
import pytest

# Local imports
from pytest_testrex import dependencies


###########################################################
# Dependencies
#
# Each language's sources are written under src and read back as (source,
# target, line), by paths from the repository root.
###########################################################

def dependencies_in(write_file, tmp_path, files, sources = ("src",)):
    for relative, text in files.items():
        write_file(relative, text)
    _, found = dependencies.read_dependencies([str(tmp_path / source) for source in sources], str(tmp_path))
    return [(os.path.relpath(source, tmp_path), os.path.relpath(target, tmp_path), line) for source, target, line in found]


def test_an_include_resolves_beside_its_file_and_from_the_source_roots(write_file, tmp_path):
    found = dependencies_in(write_file, tmp_path, {
        "src/app/main.cpp": '#include "local.h"\n#include <core/base.h>\n#include "src/core/other.h"\n#include <vector>\n',
        "src/app/local.h": "",
        "src/core/base.h": "",
        "src/core/other.h": "",
    })

    assert found == [
        ("src/app/main.cpp", "src/app/local.h", 1),
        ("src/app/main.cpp", "src/core/base.h", 2),
        ("src/app/main.cpp", "src/core/other.h", 3)]


def test_the_header_beside_the_source_wins_over_one_in_a_root(write_file, tmp_path):
    found = dependencies_in(write_file, tmp_path, {
        "src/app/main.c": '#include "util.h"\n', "src/app/util.h": "", "src/util.h": ""})

    assert found == [("src/app/main.c", "src/app/util.h", 1)]


@pytest.mark.parametrize("source, expected", [
    ('// #include "a.h"\n#include "b.h"\n', [("b.h", 2)]),
    ('/* one\n#include "a.h"\n*/\n  #  include "b.h"\n', [("b.h", 4)]),
    ('const char* glob = "src/*";\n#include "a.h"\n/* end */\n', [("a.h", 2)]),
    ("char quote = '\"';\n#include <a.h>\n", [("a.h", 2)]),
    ("#include HEADER\n", []),
])
def test_only_an_include_outside_comments_counts(source, expected):
    assert dependencies.included_headers(source) == expected


def test_javascript_imports_exports_and_requires_are_dependencies(write_file, tmp_path):
    found = dependencies_in(write_file, tmp_path, {
        "src/main.js": """\
            import { a } from "./a.js";
            export * from './b';
            const c = require("./c");
            const lazy = () => import("./d.mjs");
            import fs from "node:fs";
            const computed = require(name);
            const nothing = require();
            export const own = 1;
            other("./unused.js");
            """,
        "src/a.js": "", "src/b.js": "", "src/c/index.js": "", "src/d.mjs": "", "src/unused.js": "",
    })

    assert found == [
        ("src/main.js", "src/a.js", 1), ("src/main.js", "src/b.js", 2),
        ("src/main.js", "src/c/index.js", 3), ("src/main.js", "src/d.mjs", 4)]


def test_lua_requires_are_dependencies(write_file, tmp_path):
    found = dependencies_in(write_file, tmp_path, {
        "src/main.lua": 'local a = require("game.a")\nlocal b = require "game.b"\nlocal c = require [[game.a]]\nprint("game.c")\nrequire(name)\n',
        "src/game/a.lua": "", "src/game/b/init.lua": "", "src/game/c.lua": "",
    })

    assert found == [("src/main.lua", "src/game/a.lua", 1), ("src/main.lua", "src/game/b/init.lua", 2)]


def test_python_imports_are_dependencies_even_inside_a_function(write_file, tmp_path):
    found = dependencies_in(write_file, tmp_path, {
        "src/pkg/__init__.py": "from . import a\n",
        "src/pkg/a.py": "import os\nfrom pkg.sub import b\ndef load():\n    import pkg.c\n",
        "src/pkg/c.py": "from pkg.sub.b import VALUE\n",
        "src/pkg/sub/__init__.py": "",
        "src/pkg/sub/b.py": "VALUE = 1\n",
    })

    assert found == [
        ("src/pkg/__init__.py", "src/pkg/a.py", 1),
        ("src/pkg/a.py", "src/pkg/c.py", 4),
        ("src/pkg/a.py", "src/pkg/sub/b.py", 2),
        ("src/pkg/c.py", "src/pkg/sub/b.py", 1)]


def test_a_type_checking_import_is_no_dependency_but_its_else_is(write_file, tmp_path):
    found = dependencies_in(write_file, tmp_path, {
        "src/pkg/__init__.py": "",
        "src/pkg/a.py": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from pkg import b\nelse:\n    from pkg import c\n",
        "src/pkg/b.py": "", "src/pkg/c.py": "",
    })

    assert found == [("src/pkg/a.py", "src/pkg/c.py", 5)]


def test_a_file_named_twice_is_one_dependency_at_its_first_line(write_file, tmp_path):
    found = dependencies_in(write_file, tmp_path, {
        "src/a.h": '#pragma once\n#include "b.h"\n#include "b.h"\n#include "a.h"\n', "src/b.h": ""})

    assert found == [("src/a.h", "src/b.h", 2)]


def test_a_source_may_be_one_file_and_several_roots_see_each_other(write_file, tmp_path):
    found = dependencies_in(write_file, tmp_path, {
        "tools/run.cpp": '#include "core/base.h"\n', "tools/other.cpp": '#include "core/base.h"\n', "src/core/base.h": "",
    }, sources = ("tools/run.cpp", "src"))

    assert found == [("tools/run.cpp", "src/core/base.h", 1)]


def test_the_search_reaches_from_each_root_up_to_the_repository(write_file, tmp_path):
    write_file("a/b/x.py")
    write_file("c/y.py")

    found = dependencies.search_directories([str(tmp_path / "a" / "b"), str(tmp_path / "c" / "y.py")], str(tmp_path))

    assert [os.path.relpath(path, tmp_path) for path in found] == [os.path.join("a", "b"), "a", ".", "c"]
