# Imports
import ast
import json
import os
import subprocess
import sys
import tempfile

# Third-party imports
import pytest

# Local imports
from pytest_testrex import branch, statement_coverage
from pytest_testrex import settings as settings_module
from pytest_testrex.plugin import get_settings

###########################################################
# Coverage of changed lines
#
# With changed_line_coverage on, every line a branch wrote or edited must be run
# by a test, however low the floor the rest of the code is held to. The coverage
# plugins here have what they need when the session ends, so theirs is checked
# then. coverage.py's is only whole once the run is over and its parts are
# combined, so Python is checked by a command:
#
#     python -m pytest_testrex.changed_lines
###########################################################

# The plugins that leave results, by the prefix their config attributes carry
PREFIXES = ("shell-cov", "js-cov", "lua-cov", "cpp-cov")

RESULT_KEY = pytest.StashKey()
TITLE = "coverage of changed lines"

FIX = (
    "To fix: write a test that runs each line and checks what it does, or delete the line if nothing needs it. "
    "Don't leave the code out of coverage.")

# Most lines listed; the count says how many more there are
MAX_LISTED = 50


# Coverage that can't be read
class CoverageError(Exception):
    pass


###########################################################
# What was missed
###########################################################

# (first line, last line) of each statement in a Python file by its first: a compound one's are its
# header's, up to the line before its body
def statement_spans(text):
    spans = {}
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, (ast.stmt, ast.ExceptHandler)):
            body = getattr(node, "body", None)
            last = body[0].lineno - 1 if body else node.end_lineno or node.lineno
            spans[node.lineno] = max(node.lineno, last, spans.get(node.lineno, 0))
    return spans


# How a branch no test took is told, by the line it leads to; one below zero leaves the function
def untaken(target):
    return "never goes on to line %d" % target if target > 0 else "never leaves here"


# [(first, last, what)] for what coverage.py says no test ran in one file
def python_misses(path, report):
    with open(path, "r", encoding = "utf-8") as handle:
        text = handle.read()
    spans, lines = statement_spans(text), text.splitlines()
    missed = [(line, spans.get(line, line), lines[line - 1].strip()) for line in report["missing_lines"]]
    return missed + [(line, spans.get(line, line), untaken(target)) for line, target in report.get("missing_branches", [])]


# {absolute path: misses} from the .coverage data in a directory
def python_results(directory):
    with tempfile.TemporaryDirectory() as scratch:
        output = os.path.join(scratch, "coverage.json")
        finished = subprocess.run(
            [sys.executable, "-m", "coverage", "json", "-o", output], cwd = directory, capture_output = True, text = True, check = False)
        if finished.returncode:
            raise CoverageError("coverage.py has no report to read: %s" % (finished.stdout + finished.stderr).strip())
        with open(output, "r", encoding = "utf-8") as handle:
            files = json.load(handle)["files"]
    paths = {os.path.join(directory, name): report for name, report in files.items()}
    return {path: python_misses(path, report) for path, report in paths.items()}


# {absolute path: misses} from what the language plugins measured this session
def plugin_results(config):
    found = {}
    for prefix in PREFIXES:
        results = getattr(config, statement_coverage.attribute(prefix, "results"), None) or {}
        for name, result in results.items():
            found[os.path.join(str(config.rootpath), name)] = [
                (first, last, text) for (first, last), text in zip(result["missed"], result["missed_source"], strict = True)]
    return found


# "path:line: what" for each miss on a line the branch changed
def missed_changes(settings, results):
    changed = branch.changed_lines(settings.repo_root) or {}
    found = []
    for path, misses in sorted(results.items()):
        name = os.path.relpath(os.path.realpath(path), os.path.realpath(settings.repo_root)).replace(os.sep, "/")
        lines = changed.get(name, set())
        found += ["%s:%d: %s" % (name, first, what) for first, last, what in sorted(misses)
                  if not lines.isdisjoint(range(first, last + 1))]
    return found


# (whether the changed lines are covered, what to say)
def verdict(settings, results):
    begun = branch.start(settings.repo_root)
    if begun is None:
        reason, is_fault = branch.why_unknown()
        return not is_fault, ["Not checked: " + reason]
    found = missed_changes(settings, results)
    if not found:
        return True, ["Every changed line the tests can reach was run"]
    listed = found[:MAX_LISTED] + (["... and %d more" % (len(found) - MAX_LISTED)] if len(found) > MAX_LISTED else [])
    return False, ["%d changed line(s) or branch(es) no test runs, since %s:" % (len(found), begun[0]),
                   *listed, FIX]


###########################################################
# In a session, for the plugins' languages
###########################################################

# Last, once each plugin has measured
@pytest.hookimpl(trylast = True)
def pytest_sessionfinish(session):
    settings = get_settings(session.config)
    if settings is None or not settings.changed_line_coverage or statement_coverage.is_worker(session.config):
        return
    results = plugin_results(session.config)
    if not results:
        return
    session.config.stash[RESULT_KEY] = result = verdict(settings, results)
    if not result[0] and session.exitstatus == 0:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter, config):
    result = config.stash.get(RESULT_KEY, None)
    if result is not None:
        terminalreporter.write_sep("=", TITLE)
        terminalreporter.write_line("\n".join(result[1]))


###########################################################
# As a command, for Python
###########################################################

# Check the coverage.py data in the working directory; 0 when the changed lines were run, or the
# repository doesn't ask
def main(write = sys.stdout.write):
    try:
        settings = settings_module.load(os.getcwd())
        if settings is None or not settings.changed_line_coverage:
            return 0
        covered, lines = verdict(settings, python_results(os.getcwd()))
    except (CoverageError, settings_module.SettingsError) as error:
        covered, lines = False, [str(error)]
    write("\n".join(["%s:" % TITLE.capitalize(), *lines]) + "\n")
    return 0 if covered else 1


if __name__ == "__main__":
    sys.exit(main())
