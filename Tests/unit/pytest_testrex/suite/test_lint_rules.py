# Third-party imports
import pytest

# Local imports
from pytest_testrex import lint

###########################################################
# The rules that run a linter
###########################################################

# pylint given no rule to run fails, rather than finding nothing
def test_a_library_held_to_no_library_rules_skips_them(write_repository, run_the_suite):
    settings = "suites = ['unit']\nintegration_suites = []\nlibrary_targets = ['src']\nlibrary_rules = []\n"
    write_repository(f"[tool.testrex]\n{settings}", {
        "src/shop.py": "PRICE = 1\n"})

    result = run_the_suite("-k", "library_rules")
    _, skipped, failed = result.listoutcomes()

    assert failed == []
    assert [report.longrepr[2] for report in skipped] == ["Skipped: no library_rules in [tool.testrex]"]


@pytest.mark.usefixtures("linters")
@pytest.mark.requires_binary("git")
def test_script_rules_skip_without_their_linters(monkeypatch, clean_repository, run_the_suite):
    clean_repository()
    monkeypatch.setattr(lint, "installed", lambda program: False)
    monkeypatch.setattr(lint, "ruff_command", lambda: None)

    _, skipped, _ = run_the_suite().listoutcomes()
    reasons = {report.longrepr[2] for report in skipped}

    assert reasons == {
        "Skipped: eslint not installed", "Skipped: luacheck not installed", "Skipped: clang-format not installed",
        "Skipped: ruff not installed"}
