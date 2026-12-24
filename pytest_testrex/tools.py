# Imports
import json
import os
import shutil
import subprocess
import sys
import tempfile

# Local imports
from pytest_testrex import branch
from pytest_testrex.code_units import MINIFIED
from pytest_testrex.dependencies import C_EXTENSIONS, search_directories
from pytest_testrex.library import is_under

###########################################################
# jscpd and basedpyright
#
# Two checkers that ship as Python packages, so a repository locks their
# versions with its test requirements. Each writes a report, which is read into
# one line per finding. One that is configured but missing is an error, not a
# skip: a gate that passes because its tool is gone is no gate.
###########################################################

# The languages jscpd compares, and the C and C++ files it would otherwise tell apart by extension
DUPLICATION_FORMATS = "python,javascript,jsx,typescript,tsx,lua,cpp"
CPP_FORMAT = "cpp:" + ",".join(extension[1:] for extension in C_EXTENSIONS)

# Where a repository configures pyright itself, besides a pyproject.toml table
PYRIGHT_CONFIG = "pyrightconfig.json"


# A checker the settings ask for that isn't installed
class ToolMissing(Exception):
    pass


# A checker that stopped without saying what it found
class ToolFailed(Exception):
    pass


# The path of a checker: beside this Python, else on PATH
def find_tool(name, extra):
    beside = os.path.dirname(sys.executable)
    found = shutil.which(name, path = beside) or shutil.which(name)
    if found is None:
        raise ToolMissing(
            "%s is not installed; install it with: pip install \"pytest-testrex[%s]\", or add %s to the hash-locked "
            "test requirements" % (name, extra, name))
    return found


# A checker's JSON report from its text, or ToolFailed with what it said instead
def read_report(name, text, finished):
    try:
        return json.loads(text)
    except ValueError as error:
        raise ToolFailed("%s wrote no report:\n%s%s" % (name, finished.stdout[-2000:], finished.stderr[-2000:])) from error


# Each stretch of code found twice, told from the copy in a file the branch changed when only
# one is. It runs in an empty directory, so no config of the repository's quietly narrows it
def duplicates(settings):
    program = find_tool("jscpd", "design")
    with tempfile.TemporaryDirectory() as output:
        finished = subprocess.run(
            [program, *settings.design_sources, "--absolute", "--mode", "weak", "--reporters", "json", "--output", output,
             "--format", DUPLICATION_FORMATS, "--formats-exts", CPP_FORMAT, "--min-lines", "5",
             "--ignore", "**/*" + MINIFIED,
             "--min-tokens", str(settings.min_duplicate_tokens)],
            cwd = output, capture_output = True, text = True, check = False)
        path = os.path.join(output, "jscpd-report.json")
        text = ""
        if os.path.isfile(path):
            with open(path, "r", encoding = "utf-8") as handle:
                text = handle.read()
    report = read_report("jscpd", text, finished)
    return sorted(duplicate(settings, clone) for clone in report["duplicates"])


# One clone, as "path:line: 12 lines are also at path:line"
def duplicate(settings, clone):
    places = sorted("%s:%d" % (os.path.relpath(copy["name"], settings.repo_root), copy["start"])
                    for copy in (clone["firstFile"], clone["secondFile"]))
    changed = branch.changed(settings.repo_root)
    if changed is not None:
        places.sort(key = lambda place: not changed.holds(place))
    return "%s: %d lines are also at %s" % (places[0], clone["lines"], places[1])


# Whether the repository configures pyright itself
def has_pyright_config(repo_root):
    if os.path.isfile(os.path.join(repo_root, PYRIGHT_CONFIG)):
        return True
    with open(os.path.join(repo_root, "pyproject.toml"), "r", encoding = "utf-8") as handle:
        return any(line.startswith(("[tool.pyright", "[tool.basedpyright")) for line in handle)


# Run basedpyright over type_sources, under the repository's own config when it has one, with the
# packages of the Python running the tests
def run_pyright(settings, program):
    with tempfile.TemporaryDirectory() as directory:
        project = settings.repo_root
        if not has_pyright_config(settings.repo_root):
            project = os.path.join(directory, PYRIGHT_CONFIG)
            with open(project, "w", encoding = "utf-8") as handle:
                json.dump({
                    "include": list(settings.type_sources), "typeCheckingMode": settings.type_mode,
                    "extraPaths": search_directories(settings.type_sources, settings.repo_root)}, handle)
        return subprocess.run(
            [program, "--project", project, "--pythonpath", sys.executable, "--outputjson"],
            cwd = settings.repo_root, capture_output = True, text = True, check = False)


# Each type error under type_sources
def type_errors(settings):
    finished = run_pyright(settings, find_tool("basedpyright", "types"))
    report = read_report("basedpyright", finished.stdout, finished)
    if not report["summary"]["filesAnalyzed"]:
        raise ToolFailed("basedpyright read no files under type_sources:\n%s" % finished.stderr[-2000:])
    return sorted("%s:%d: %s (%s)" % (
        os.path.relpath(found["file"], settings.repo_root), found["range"]["start"]["line"] + 1,
        " ".join(found["message"].split()), found.get("rule", "syntax"))
                  for found in report["generalDiagnostics"]
                  if found["severity"] == "error" and is_under(found["file"], settings.type_sources))
