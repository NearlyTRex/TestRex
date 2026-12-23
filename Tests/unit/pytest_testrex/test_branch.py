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
