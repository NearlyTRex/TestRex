# Third-party imports
import pytest

# Local imports
from fixture_helpers import git
from pytest_testrex import branch

pytestmark = [pytest.mark.integration, pytest.mark.requires_binary("git")]


# A repository whose feature branch left main after one commit
@pytest.fixture
def repository(write_file, tmp_path):
    write_file("sub/old.py", "a = 1\n")
    write_file("sub/kept.py", "a = 1\n")
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "checkout", "-qb", "feature")
    return tmp_path


def test_commits_edits_and_new_files_are_changes(repository, write_file):
    write_file("sub/committed.py", "a = 1\n")
    git(repository, "add", ".")
    git(repository, "commit", "-qm", "work")
    write_file("sub/old.py", "a = 2\n")
    write_file("sub/new name.py", "a = 3\n")

    assert branch.changed(str(repository)) == branch.Changed("main", frozenset({"sub/committed.py", "sub/old.py", "sub/new name.py"}))
    assert branch.changed(str(repository / "sub")).files == {"committed.py", "old.py", "new name.py"}


def test_only_the_lines_written_or_edited_are_changed(repository, write_file):
    write_file("sub/old.py", "a = 1\nb = 2\nc = 3\n")
    git(repository, "mv", "sub/kept.py", "sub/moved here.py")
    write_file("new.py", "a = 1\nb = 1")
    write_file("new name.py", "z = 5\n")
    git(repository, "add", "new name.py")

    assert branch.changed_lines(str(repository)) == {"sub/old.py": {2, 3}, "new.py": {1, 2}, "new name.py": {1}}
    assert branch.changed_lines(str(repository / "sub")) == {"old.py": {2, 3}}
    assert branch.text_before(str(repository), "sub/old.py") == "a = 1\n"
    assert branch.text_before(str(repository / "sub"), "old.py") == "a = 1\n"
    assert branch.text_before(str(repository), "new.py") is None


# GitHub checks a pull request out as its merge into the base, whose branch has no name there
def test_a_pull_request_is_compared_with_what_it_merges_into(repository, write_file, monkeypatch):
    write_file("sub/old.py", "a = 2\n")
    git(repository, "commit", "-qam", "work")
    git(repository, "checkout", "-q", "main")
    write_file("sub/kept.py", "a = 9\n")
    git(repository, "commit", "-qam", "meanwhile")
    git(repository, "checkout", "-q", "--detach")
    git(repository, "merge", "-q", "--no-ff", "-m", "merge", "feature")
    git(repository, "branch", "-D", "main")
    monkeypatch.setenv("GITHUB_BASE_REF", "main")

    assert branch.changed(str(repository)) == branch.Changed("main", frozenset({"sub/old.py"}))


def test_outside_a_repository_nothing_is_known(tmp_path):
    assert branch.changed(str(tmp_path)) is None
