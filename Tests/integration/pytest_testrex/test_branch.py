# Imports
import subprocess

# Third-party imports
import pytest

# Local imports
from pytest_testrex import branch

pytestmark = [pytest.mark.integration, pytest.mark.requires_binary("git")]


# Run git in a directory, with an identity to commit under
def git(directory, *arguments):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *arguments], cwd = directory, check = True, capture_output = True)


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


def test_outside_a_repository_nothing_is_known(tmp_path):
    assert branch.changed(str(tmp_path)) is None
