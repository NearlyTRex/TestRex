# Imports
import types

# Third-party imports
import pytest

# Local imports
from pytest_testrex import branch, growth, settings
from pytest_testrex.suite import code_rules

###########################################################
# Rules over code in every language
#
# The suite's own tests run each rule over a clean and a broken repository;
# here are the answers that depend on what git knows.
###########################################################

# What the growth rule does with a file over the limit, as the exception it raises
@pytest.fixture
def outcome(write_file, tmp_path, monkeypatch):
    def run(changed):
        write_file("src/a.py", "def f(a):\n    if a:\n        return 1\n")
        monkeypatch.setattr(branch, "changed", lambda root: changed)
        survey = types.SimpleNamespace(settings = settings.from_table({"design_sources": ["src"], "max_complexity": 1}, str(tmp_path)))
        with pytest.raises((AssertionError, pytest.skip.Exception), match = "changed|larger") as raised:
            code_rules.CodeRules().test_code_over_a_limit_does_not_grow(survey)
        return raised.type.__name__, str(raised.value)
    return run


# In a pull request something must say what changed, so not knowing is a failure there
@pytest.mark.parametrize("base, kind, reason", [
    ("", "Skipped", "no main branch to compare with"),
    ("main", "AssertionError", "check out with fetch-depth: 2"),
])
def test_growth_needs_something_to_compare_with(outcome, monkeypatch, base, kind, reason):
    monkeypatch.setenv("GITHUB_BASE_REF", base)

    raised, told = outcome(None)

    assert raised == kind
    assert reason in told


@pytest.mark.requires_binary("git")
def test_growth_says_what_grew_since_when_and_how_to_fix_it(outcome):
    raised, told = outcome(branch.Changed("main", frozenset({"src/a.py"})))

    assert raised == "AssertionError"
    assert [line.strip() for line in told.splitlines()[:2]] == [
        "larger than on main:", "src/a.py:1: f has a complexity of 2, and is new, at most 1"]
    assert growth.FIX in told


@pytest.mark.requires_binary("git")
def test_a_library_rule_is_held_to_its_baseline(surveyed):
    files = {"src/shop.py": "def sell(items = []):\n    return items\n"}
    table = {"library_targets": ["src"], "standards": ["mutable-defaults"]}
    rule = code_rules.CodeRules().test_the_library_holds_to_the_rule

    with pytest.raises(AssertionError, match = r"mutable-defaults: 1 finding\(s\), 0 allowed"):
        rule("mutable-defaults", surveyed(files, **table))
    assert rule("mutable-defaults", surveyed(files, baseline = {"mutable-defaults": 1}, **table)) is None
