# Imports
import types

# Third-party imports
import pytest

# Local imports
from pytest_testrex import ordering

###########################################################
# Test order
###########################################################

SAMPLE = """
    import pytest

    @pytest.mark.parametrize("number", range(8))
    def test_number(number):
        assert number >= 0

    class TestGroup:
        def test_first(self):
            assert TestGroup

        def test_second(self):
            assert TestGroup
    """


# The ids a run of pytest reports as passed, in the order they ran
def ran(result):
    return [line.split(" ")[0] for line in result.outlines if " PASSED" in line]


# Runs pytest over a sample repository whose settings are given
@pytest.fixture
def run(pytester):
    def run_sample(*options, table = "[tool.testrex]"):
        pytester.makepyprojecttoml(table)
        pytester.makepyfile(test_a = SAMPLE, test_b = SAMPLE)
        return pytester.runpytest("-v", *options)
    return run_sample


def items(*names):
    return [types.SimpleNamespace(nodeid = name) for name in names]


def test_the_tests_run_as_written_unless_asked(run):
    result = run()

    assert ran(result)[:2] == ["test_a.py::test_number[0]", "test_a.py::test_number[1]"]
    result.stdout.no_fnmatch_line("*testrex order*")


def test_a_seed_gives_one_order_and_another_seed_another(run):
    first, again, other, plain = (ran(run(*options)) for options in (
        ["--testrex-shuffle", "one"], ["--testrex-shuffle", "one"], ["--testrex-shuffle", "two"], []))

    assert first == again
    assert first != other != plain != first
    assert sorted(first) == sorted(other) == sorted(plain)


def test_the_setting_shuffles_by_the_commit_and_says_how_to_repeat_it(run, monkeypatch):
    monkeypatch.setattr(ordering, "commit", lambda directory: "abc123")
    on = "[tool.testrex]\nshuffle = true\n"
    result = run(table = on)

    result.stdout.fnmatch_lines(["testrex order: --testrex-shuffle=abc123 runs the tests in this order again"])
    assert ran(result) == ran(run("--testrex-shuffle", "abc123"))
    assert ran(run("--testrex-shuffle", "off", table = on))[0] == "test_a.py::test_number[0]"


def test_modules_and_classes_stay_together():
    names = [f"{module}::{test}" for module in ("a.py", "b.py", "c.py") for test in ("t1", "t2[x::y]", "K::t1", "K::t2")]

    found = [item.nodeid for item in ordering.shuffled(items(*names), "seed")]

    assert sorted(found) == sorted(names)
    assert [name.split("::")[0] for name in found[::4]] == [name.split("::")[0] for name in found[3::4]]
    places = [number for number, name in enumerate(found) if name.startswith("a.py::K")]
    assert places[1] - places[0] == 1


@pytest.mark.requires_binary("git")
def test_outside_a_repository_the_order_is_still_the_same_every_time(tmp_path):
    assert ordering.commit(str(tmp_path)) == "testrex"


def test_the_commit_is_what_git_says(tmp_path, monkeypatch):
    def git(command, cwd, text, **_):
        assert (command[0], cwd, text) == ("git", str(tmp_path), True)
        return types.SimpleNamespace(stdout = "0123456789ab\n")
    monkeypatch.setattr(ordering.subprocess, "run", git)

    assert ordering.commit(str(tmp_path)) == "0123456789ab"


def test_each_test_repeats(run):
    result = run("--testrex-repeat", "3", "-k", "first")

    assert ran(result)[:3] == [f"test_a.py::TestGroup::test_first[run{number}]" for number in (1, 2, 3)]
    result.assert_outcomes(passed = 6, deselected = 54)


def test_the_meta_suite_does_not_repeat(run, pytester):
    pytester.makepyfile(test_meta = "from pytest_testrex import suite\nclass TestRex(suite.TestRex):\n    pass\n")

    result = run("--testrex-repeat", "2", "--collect-only", "-q", "test_meta.py")

    assert any("test_the_design_holds_to_the_rule" in line for line in result.outlines)
    assert not any("run2" in line for line in result.outlines)


def test_repeating_less_than_once_is_refused(run):
    result = run("--testrex-repeat", "0")

    assert "--testrex-repeat must be at least 1" in result.stderr.str()
