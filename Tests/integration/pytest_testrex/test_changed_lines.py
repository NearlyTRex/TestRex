# Imports
import subprocess
import sys

# Third-party imports
import pytest

# Local imports
from fixture_helpers import git

pytestmark = [pytest.mark.integration, pytest.mark.requires_binary("git")]

SETTINGS = """\
[tool.testrex]
changed_line_coverage = true

[tool.coverage.run]
branch = true
source = ["src"]
"""


# A repository with one untested line on main, and a branch from it
@pytest.fixture
def repository(write_file, tmp_path):
    pytest.importorskip("coverage", reason = "coverage.py is not installed")
    write_file("pyproject.toml", SETTINGS)
    write_file(".gitignore", ".coverage\n")
    write_file("src/a.py", "def old(a):\n    if a:\n        return 1\n    return 2\n")
    write_file("run.py", "import sys\nsys.path.insert(0, 'src')\nimport a\na.old(0)\n")
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "checkout", "-qb", "feature")
    return tmp_path


# Run a module in the repository, apart from any coverage of this run
def run_module(directory, *arguments):
    return subprocess.run(
        [sys.executable, "-m", *arguments], cwd = directory, capture_output = True, text = True, check = False)


@pytest.fixture(autouse = True)
def clean_environment(monkeypatch):
    for name in ("COVERAGE_FILE", "COVERAGE_PROCESS_START", "GITHUB_BASE_REF"):
        monkeypatch.delenv(name, raising = False)


def test_only_what_the_branch_wrote_must_be_run(repository, write_file):
    text = (repository / "src" / "a.py").read_text(encoding = "utf-8")
    write_file("src/a.py", text + "\n\ndef new(\n        a):\n    return go(a,\n              2)\n")
    write_file("src/unloaded.py", "VALUE = 1\n")

    assert run_module(repository, "coverage", "run", "run.py").returncode == 0
    checked = run_module(repository, "pytest_testrex.changed_lines")

    assert checked.returncode == 1
    assert "2 changed line(s)" in checked.stdout
    assert "src/a.py:9: return go(a," in checked.stdout
    assert "src/unloaded.py:1: VALUE = 1" in checked.stdout


def test_a_branch_whose_lines_all_run_passes_whatever_main_misses(repository, write_file):
    write_file("run.py", "import sys\nsys.path.insert(0, 'src')\nimport a\na.old(0)\na.old(0)\n")

    assert run_module(repository, "coverage", "run", "run.py").returncode == 0
    checked = run_module(repository, "pytest_testrex.changed_lines")

    assert (checked.returncode, checked.stdout) == (0, "Coverage of changed lines:\nEvery changed line the tests can reach was run\n")


def test_a_run_that_measured_nothing_is_a_failure(repository):
    checked = run_module(repository, "pytest_testrex.changed_lines")

    assert checked.returncode == 1
    assert "coverage.py has no report to read" in checked.stdout
