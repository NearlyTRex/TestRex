# Imports
import subprocess
import types

# Third-party imports
import pytest

# Local imports
from pytest_testrex import branch, changed_lines, plugin, settings

###########################################################
# Coverage of changed lines
#
# What changed and what was missed are given, so neither git nor a test run is needed.
###########################################################

RESULTS = {"src/a.sh": {"missed": [(2, 2), (4, 6)], "missed_source": ["echo a", "run ..."]}}


# A finished session whose shell plugin measured RESULTS, in a repository that changed some lines
@pytest.fixture
def session(tmp_path, monkeypatch):
    monkeypatch.setattr(branch, "start", lambda root: ("main", "abc"))

    def make(changed, results = None, on = True, **attributes):
        monkeypatch.setattr(branch, "changed_lines", lambda root: changed)
        config = types.SimpleNamespace(rootpath = tmp_path, stash = pytest.Stash(), shell_cov_results = results, **attributes)
        config.stash[plugin.SETTINGS_KEY] = settings.from_table({"changed_line_coverage": on}, str(tmp_path))
        return types.SimpleNamespace(config = config, exitstatus = 0)
    return make


# What the summary says after the session
def reported(config):
    lines = []
    changed_lines.pytest_terminal_summary(
        types.SimpleNamespace(write_sep = lambda mark, title: lines.append(title), write_line = lines.append), config)
    return lines


def test_a_changed_line_no_test_runs_fails_the_session(session):
    finished = session({"src/a.sh": {1, 5}}, RESULTS)

    changed_lines.pytest_sessionfinish(finished)

    assert finished.exitstatus == pytest.ExitCode.TESTS_FAILED
    assert reported(finished.config) == ["coverage of changed lines", "\n".join([
        "1 changed line(s) or branch(es) no test runs, since main:", "src/a.sh:4: run ...", changed_lines.FIX])]


def test_an_old_line_no_test_runs_does_not(session):
    finished = session({"src/a.sh": {1, 3}, "src/b.sh": {2}}, RESULTS)

    changed_lines.pytest_sessionfinish(finished)

    assert finished.exitstatus == 0
    assert reported(finished.config)[1] == "Every changed line the tests can reach was run"


@pytest.mark.parametrize("options", [{"on": False, "results": RESULTS}, {"results": None}, {"results": RESULTS, "workerinput": {}}])
def test_nothing_is_said_when_off_unmeasured_or_on_a_worker(session, options):
    finished = session({"src/a.sh": {2}}, **options)

    changed_lines.pytest_sessionfinish(finished)

    assert (finished.exitstatus, reported(finished.config)) == (0, [])


def test_a_repository_without_settings_is_left_alone():
    config = types.SimpleNamespace(stash = pytest.Stash())
    finished = types.SimpleNamespace(config = config, exitstatus = 0)

    changed_lines.pytest_sessionfinish(finished)

    assert (finished.exitstatus, reported(config)) == (0, [])


@pytest.mark.parametrize("base, covered", [("", True), ("main", False)])
def test_not_knowing_what_changed_fails_only_a_pull_request(monkeypatch, tmp_path, base, covered):
    monkeypatch.setenv("GITHUB_BASE_REF", base)
    monkeypatch.setattr(branch, "start", lambda root: None)

    result = changed_lines.verdict(settings.from_table({}, str(tmp_path)), {})

    assert result == (covered, ["Not checked: " + branch.why_unknown()[0]])


def test_a_long_list_is_cut(session):
    missed = {"src/a.sh": {"missed": [(line, line) for line in range(1, 61)], "missed_source": ["a"] * 60}}
    finished = session({"src/a.sh": set(range(1, 61))}, missed)

    changed_lines.pytest_sessionfinish(finished)

    assert "src/a.sh:50: a\n... and 10 more\nTo fix" in reported(finished.config)[1]


PYTHON = """\
def f(a):
    if (a and
            a > 1):
        return go(
            1)
    try:
        pass
    except ValueError:
        pass
    match a:
        case 1: pass
        case 2:
            pass
"""


def test_a_statement_spans_its_own_lines_but_not_its_body():
    spans = changed_lines.statement_spans(PYTHON)

    assert spans == {1: 1, 2: 3, 4: 5, 6: 6, 7: 7, 8: 8, 9: 9, 10: 13, 11: 11, 13: 13}


def test_what_coverage_missed_is_told_by_statement_and_branch(write_file):
    path = write_file("a.py", PYTHON)
    report = {"missing_lines": [4], "missing_branches": [[2, 4], [12, -1]]}

    assert changed_lines.python_misses(str(path), report) == [
        (4, 5, "return go("), (2, 3, "never goes on to line 4"), (12, 12, "never leaves here")]


###########################################################
# The command
###########################################################

# What the command returns and says in a repository with some settings
@pytest.fixture
def command(write_file, tmp_path, monkeypatch):
    def run(table):
        write_file("pyproject.toml", table)
        monkeypatch.chdir(tmp_path)
        said = []
        return changed_lines.main(said.append), "".join(said)
    return run


@pytest.mark.parametrize("table", ["", "[tool.testrex]\n"])
def test_the_command_is_quiet_unless_asked_for(command, table):
    assert command(table) == (0, "")


def test_a_wrong_setting_stops_the_command(command):
    status, said = command("[tool.testrex]\nchanged_line_coverage = 100\n")

    assert (status, "must be a bool" in said) == (1, True)


def test_the_command_passes_on_what_it_finds(command, monkeypatch):
    monkeypatch.setattr(changed_lines, "python_results", lambda directory: {})
    monkeypatch.setattr(changed_lines, "verdict", lambda loaded, results: (True, ["fine"]))

    assert command("[tool.testrex]\nchanged_line_coverage = true\n") == (0, "Coverage of changed lines:\nfine\n")


# Stands in for coverage.py: writes a report where it is told to, or fails
def fake_coverage(text, status = 0):
    def run(command, **options):
        with open(command[command.index("-o") + 1], "w", encoding = "utf-8") as handle:
            handle.write(text)
        return subprocess.CompletedProcess(command, status, "No data to report.\n", "")
    return run


def test_the_report_is_read_by_file(write_file, tmp_path, monkeypatch):
    write_file("src/a.py", "a = 1\nb = 2\n")
    monkeypatch.setattr(changed_lines.subprocess, "run", fake_coverage('{"files": {"src/a.py": {"missing_lines": [2]}}}'))

    assert changed_lines.python_results(str(tmp_path)) == {str(tmp_path / "src/a.py"): [(2, 2, "b = 2")]}


def test_a_report_that_cannot_be_made_stops_the_command(command, monkeypatch):
    monkeypatch.setattr(changed_lines.subprocess, "run", fake_coverage("", 1))

    assert command("[tool.testrex]\nchanged_line_coverage = true\n") == (
        1, "Coverage of changed lines:\ncoverage.py has no report to read: No data to report.\n")
