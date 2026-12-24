# Imports
import functools
import os
import re
import subprocess
import typing

###########################################################
# What this branch changed
#
# A rule held to a baseline fails with every finding it counts, most of them
# older than the branch. The files the branch changed say where to look first,
# and some rules hold only what it changed. A pull request in GitHub Actions is
# checked out as its merge with the base, so there the merge's first parent says
# what changed, once the checkout fetched it. Without history nothing is known.
###########################################################

# Where a branch may have left from, tried in order
MAIN_REFS = ("origin/HEAD", "origin/main", "origin/master", "main", "master")

# What GitHub Actions names a pull request's base branch in, empty outside one
PULL_REQUEST_BASE = "GITHUB_BASE_REF"

# A rule that holds only what changed, where that can't be told
UNKNOWN = "no main branch to compare with, so nothing says what changed"
UNFETCHED = (
    "this pull request's base commit was not fetched, so nothing says what changed. To fix: check out with "
    "fetch-depth: 2, as NearlyTRex/Workflows' python-ci does")

# The lines a hunk of a diff leaves in the new file: its first, and how many when not one
HUNK = re.compile(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@")


# The files changed since the branch left base, as paths from the repository root
class Changed(typing.NamedTuple):
    base: str
    files: frozenset

    # Whether a finding, "path: what" or "path:line: what", is in a changed file, or names a
    # directory or a file without its extension that one belongs to
    def holds(self, finding):
        path = finding.split(":", 1)[0].replace("\\", "/")
        return any(name == path or name.startswith((path + "/", path + ".")) for name in self.files)


# The output of a git command in a directory, or None when it fails or git is not there
def git(directory, *arguments):
    try:
        result = subprocess.run(
            ["git", "-C", directory, "-c", "core.quotepath=off", *arguments],
            capture_output = True, encoding = "utf-8", errors = "replace", check = False)
    except OSError:
        return None
    return result.stdout if result.returncode == 0 else None


# (the base's name, the commit the branch left it at), or None when unknown
@functools.lru_cache(maxsize = None)
def start(repo_root):
    base = os.environ.get(PULL_REQUEST_BASE)
    if base and git(repo_root, "rev-parse", "--verify", "--quiet", "HEAD^2") is not None:
        return base, "HEAD^1"
    for name in MAIN_REFS:
        commit = git(repo_root, "merge-base", name, "HEAD")
        if commit is not None:
            return name, commit.strip()
    return None


# Why what changed is unknown, and whether that is a fault: in a pull request something must have
def why_unknown():
    return (UNFETCHED, True) if os.environ.get(PULL_REQUEST_BASE) else (UNKNOWN, False)


# The files git neither tracks nor ignores
def new_files(repo_root):
    return list(filter(None, (git(repo_root, "ls-files", "--others", "--exclude-standard", "-z") or "").split("\0")))


# What differs from where the branch left the main one: commits, edits and new files; None when unknown
@functools.lru_cache(maxsize = None)
def changed(repo_root):
    found = start(repo_root)
    if found is None:
        return None
    base, commit = found
    tracked = git(repo_root, "diff", "--name-only", "--no-renames", "--relative", "-z", commit) or ""
    return Changed(base, frozenset(filter(None, tracked.split("\0"))).union(new_files(repo_root)))


# The number of lines in a file
def line_count(path):
    with open(path, "rb") as handle:
        return sum(1 for _ in handle)


# {path: the lines the branch wrote or edited} for every file it left; one git paired with the
# file it was renamed from has only its edited lines, and a new one has them all
def changed_lines(repo_root):
    found = start(repo_root)
    if found is None:
        return None
    text = git(repo_root, "diff", "-U0", "--no-ext-diff", "--no-color", "--relative", "-M", found[1]) or ""
    lines, current = {}, set()
    for line in text.splitlines():
        if line.startswith("+++ "):
            # git ends a name that holds a space with a tab
            current = lines.setdefault(line[len("+++ b/"):].rstrip("\t"), set())
        elif hunk := HUNK.match(line):
            first = int(hunk[1])
            current.update(range(first, first + int(hunk[2] or 1)))
    lines.update({path: set(range(1, line_count(os.path.join(repo_root, path)) + 1)) for path in new_files(repo_root)
                  if os.path.isfile(os.path.join(repo_root, path))})
    return lines


# The text a file had where the branch left the main one, or None when it wasn't there
def text_before(repo_root, path):
    found = start(repo_root)
    return git(repo_root, "show", "%s:./%s" % (found[1], path)) if found else None
