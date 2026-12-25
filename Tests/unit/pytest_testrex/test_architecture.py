# Third-party imports
import pytest

# Local imports
from pytest_testrex import architecture, settings


###########################################################
# Architecture rules
#
# Each is run over C headers written under src, the shortest language to state
# a dependency in; test_dependencies.py reads the others.
###########################################################

def includes(*names):
    return "".join(f'#include "{name}"\n' for name in names)


@pytest.fixture
def configured(write_file, tmp_path):
    def configure(files, **table):
        for relative, text in files.items():
            write_file(relative, text)
        return settings.from_table(dict({"architecture_sources": ["src"]}, **table), str(tmp_path))
    return configure


def test_files_that_include_each_other_are_found_with_the_way_back(configured):
    loaded = configured({"src/a.h": includes("b.h"), "src/b.h": includes("c.h"), "src/c.h": includes("a.h"), "src/d.h": includes("a.h")})

    assert architecture.findings(loaded, "file-cycles") == [
        "src/a.h:1: depends on src/b.h, which leads back: src/b.h -> src/c.h -> src/a.h",
        "src/b.h:1: depends on src/c.h, which leads back: src/c.h -> src/a.h -> src/b.h",
        "src/c.h:1: depends on src/a.h, which leads back: src/a.h -> src/b.h -> src/c.h"]


def test_python_loops_are_left_to_the_import_cycles_standard(configured):
    loaded = configured({"src/a.py": "import b\n", "src/b.py": "import a\n"})

    assert architecture.findings(loaded, "file-cycles") == []
    assert len(architecture.findings(loaded, "component-cycles")) == 2


def test_components_in_a_loop_are_found_even_when_no_file_is(configured):
    loaded = configured({
        "src/battle/turn.h": includes("util/log.h"), "src/battle/unit.h": includes("util/log.h", "battle/turn.h"),
        "src/util/log.h": "", "src/util/dump.h": includes("battle/turn.h"), "src/main.cpp": includes("battle/turn.h")})

    assert architecture.findings(loaded, "file-cycles") == []
    assert architecture.findings(loaded, "component-cycles") == [
        "src/util/dump.h:1: src/util depends on src/battle in 1 place(s), which leads back: src/battle -> src/util",
        "src/battle/turn.h:1: src/battle depends on src/util in 2 place(s), which leads back: src/util -> src/battle"]


def test_another_component_joining_a_loop_raises_the_count(configured):
    loop = {"src/a/x.h": includes("b/x.h"), "src/b/x.h": "", "src/b/y.h": includes("a/x.h")}
    before = len(architecture.findings(configured(loop), "component-cycles"))
    joined = dict(loop, **{"src/c/x.h": includes("a/x.h"), "src/b/z.h": includes("c/x.h")})

    assert (before, len(architecture.findings(configured(joined), "component-cycles"))) == (2, 4)


@pytest.mark.parametrize("path, component", [
    ("src/battle/deep/turn.h", "src/battle"),
    ("src/turn.h", "src/turn"),
    ("src/turn.cpp", "src/turn"),
    ("src/inner/part/x.h", "src/inner/part"),
    ("tool.py", "tool"),
])
def test_a_component_is_what_sits_directly_under_the_innermost_root(configured, tmp_path, path, component):
    loaded = configured(
        {"src/battle/deep/turn.h": "", "src/inner/part/x.h": "", "src/turn.h": "", "src/turn.cpp": "", "tool.py": ""},
        architecture_sources = ["src", "src/inner", "tool.py"])

    assert architecture.component_of(loaded, str(tmp_path / path)) == component


LAYERED = {
    "src/ui/view.h": includes("core/log.h"), "src/net/http.h": includes("disk/file.h", "net/url.h"), "src/net/url.h": "",
    "src/disk/file.h": "", "src/core/log.h": includes("ui/view.h")}


def test_a_dependency_up_or_across_the_layers_is_found(configured):
    loaded = configured(LAYERED, layers = ["src/ui", "src/net | src/disk", "src/core"])

    assert architecture.findings(loaded, "layers") == [
        "src/core/log.h:1: depends on src/ui/view.h; src/core is below src/ui, so it may not depend on it",
        "src/net/http.h:1: depends on src/disk/file.h; src/net and src/disk share a layer, so neither may depend on the other"]


def test_a_component_in_no_layer_and_a_layer_that_holds_nothing_are_found(configured):
    loaded = configured({"src/ui/a.h": includes("new/b.h"), "src/new/b.h": "", "src/new/c.h": ""}, layers = ["src/ui", "src/typo"])

    assert architecture.findings(loaded, "layers") == [
        "src/new: in no layer; add it to layers in [tool.testrex]", "src/typo: named in layers, but holds no source file"]


def test_the_innermost_layer_entry_holds_a_file(configured, tmp_path):
    loaded = configured({"src/ui/a.h": "", "src/ui/base/b.h": "", "src/log.h": ""}, layers = ["src/ui", "src/log", "src/ui/base"])

    assert [architecture.layer_of(loaded, str(tmp_path / path)) for path in ("src/ui/a.h", "src/ui/base/b.h", "src/log.h")] == [
        (0, "src/ui"), (2, "src/ui/base"), (1, "src/log")]


def test_a_file_that_depends_on_too_many_is_found(configured):
    files = {"src/all.h": includes("a.h", "b.h", "c.h"), "src/a.h": "", "src/b.h": "", "src/c.h": ""}

    assert architecture.findings(configured(files, max_dependencies = 3), "god-modules") == []
    assert architecture.findings(configured(files, max_dependencies = 2), "god-modules") == [
        "src/all.h: depends on 3 files, at most 2"]


def test_a_hub_may_depend_on_little_and_a_leaf_everything_uses_is_fine(configured):
    files = {"src/hub.h": includes("leaf.h", "x.h"), "src/leaf.h": "", "src/x.h": "",
             "src/a.h": includes("hub.h", "leaf.h"), "src/b.h": includes("hub.h", "leaf.h")}

    assert architecture.findings(configured(files, hub_dependents = 1, max_hub_dependencies = 2), "god-modules") == []
    assert architecture.findings(configured(files, hub_dependents = 1, max_hub_dependencies = 1), "god-modules") == [
        "src/hub.h: 2 files depend on it and it depends on 2; a file with over 1 dependents may have at most 1"]


def test_a_package_may_list_its_own_modules_but_not_much_else(configured):
    files = {"src/pkg/__init__.py": "from . import a, b\nfrom .deep import c\nimport x\nimport y\n",
             "src/pkg/a.py": "", "src/pkg/b.py": "", "src/pkg/deep/__init__.py": "", "src/pkg/deep/c.py": "",
             "src/x.py": "", "src/y.py": ""}

    assert architecture.findings(configured(files, max_dependencies = 2), "god-modules") == []
    assert architecture.findings(configured(files, max_dependencies = 1), "god-modules") == [
        "src/pkg/__init__.py: depends on 2 files, at most 1"]


def test_a_module_beside_an_init_still_counts_its_package(configured):
    files = {"src/pkg/__init__.py": "", "src/pkg/main.py": "from . import a, b\n", "src/pkg/a.py": "", "src/pkg/b.py": ""}

    assert architecture.findings(configured(files, max_dependencies = 1), "god-modules") != []


def test_a_rule_says_why_it_is_off(configured):
    assert architecture.why_off(configured({}, architecture_sources = []), "file-cycles") == "no architecture_sources in [tool.testrex]"
    assert architecture.why_off(configured({}), "layers") == "no layers in [tool.testrex]"
    assert architecture.why_off(configured({}, layers = ["src/a"]), "layers") is None
    assert architecture.why_off(configured({}), "god-modules") is None


def test_a_source_that_holds_no_code_is_named(configured):
    loaded = configured({"src/a.h": "", "one.py": "", "docs/a.md": ""}, architecture_sources = ["src", "one.py", "docs", "gone"])

    assert architecture.empty_sources(loaded) == ["docs", "gone"]


def test_every_rule_has_a_check_and_a_fix():
    assert set(architecture.CHECKS) == set(architecture.FIXES) == set(architecture.ARCHITECTURE_RULES)
