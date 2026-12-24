# Third-party imports
import pytest

# Local imports
from pytest_testrex import branch


CHANGED = branch.Changed("main", frozenset({"src/battle/turn.cpp", "src/log.h"}))


@pytest.mark.parametrize("finding, held", [
    ("src/log.h:3: depends on src/a.h", True),
    ("src/log.h: 900 lines", True),
    ("src/battle: in no layer", True),
    ("src/log: in no layer", True),
    ("src/bat: in no layer", False),
    ("src/other.h:1: depends on src/log.h", False),
])
def test_a_finding_is_the_branchs_when_its_file_changed(finding, held):
    assert CHANGED.holds(finding) is held


def test_without_git_nothing_is_known(monkeypatch, tmp_path):
    def missing(*arguments, **options):
        raise FileNotFoundError("git")
    monkeypatch.setattr(branch.subprocess, "run", missing)

    assert branch.changed(str(tmp_path)) is None


@pytest.mark.parametrize("base, expected", [("", (branch.UNKNOWN, False)), ("main", (branch.UNFETCHED, True))])
def test_not_knowing_is_a_fault_only_in_a_pull_request(monkeypatch, base, expected):
    monkeypatch.setenv("GITHUB_BASE_REF", base)

    assert branch.why_unknown() == expected


def test_without_history_no_line_or_text_is_known(monkeypatch, tmp_path):
    monkeypatch.setattr(branch, "start", lambda repo_root: None)

    assert branch.changed_lines(str(tmp_path)) is None
    assert branch.text_before(str(tmp_path), "a.py") is None
