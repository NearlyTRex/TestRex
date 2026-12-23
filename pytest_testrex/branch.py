# Imports
import functools
import subprocess
import typing

###########################################################
# What this branch changed
#
# A rule held to a baseline fails with every finding it counts, most of them
# older than the branch. The files the branch changed say where to look first.
# In a checkout with no history of the main branch, as in CI, nothing is known,
# and the findings are listed as they are.
###########################################################

# Where a branch may have left from, tried in order
MAIN_REFS = ("origin/HEAD", "origin/main", "origin/master", "main", "master")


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
        result = subprocess.run(["git", "-C", directory, *arguments], capture_output = True, text = True, check = False)
    except OSError:
        return None
    return result.stdout if result.returncode == 0 else None


# What differs from where the branch left the main one: commits, edits and new files; None when unknown
@functools.lru_cache(maxsize = None)
def changed(repo_root):
    for base in MAIN_REFS:
        start = git(repo_root, "merge-base", base, "HEAD")
        if start is not None:
            tracked = git(repo_root, "diff", "--name-only", "--relative", "-z", start.strip()) or ""
            new = git(repo_root, "ls-files", "--others", "--exclude-standard", "-z") or ""
            return Changed(base, frozenset(filter(None, (tracked + new).split("\0"))))
    return None
