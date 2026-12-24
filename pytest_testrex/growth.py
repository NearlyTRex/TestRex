# Imports
import collections
import os
import tempfile
import typing

# Local imports
from pytest_testrex import branch, code_units
from pytest_testrex.dependencies import EXTENSIONS
from pytest_testrex.library import is_under
from pytest_testrex.statement_coverage import read_source

###########################################################
# Growth
#
# A baseline counts the functions, classes and modules over a limit, not by how
# much, so one already over could grow for ever. This compares the files a branch
# changed with what they were: whatever is over a limit may only shrink.
#
# Sizes are matched by name, largest first: in the same file, then in the other
# changed files, so code moved from one to another is not new. A name the branch
# dropped may answer for one it added, so neither is code that was renamed.
###########################################################

FIX = (
    "To fix: put the new code in a function, class or module of its own and call it from here. Code over a limit may only "
    "shrink, whatever the baseline allows. Don't raise the limit.")

# How each measure is told, given a size
WORDING = {
    "complexity": "has a complexity of %d",
    "lines": "is %d lines",
    "nesting": "is nested %d deep",
    "parameters": "takes %d parameters",
    "methods": "has %d methods",
    "module": "is %d lines",
}


# One thing's size by one measure, and where it is
class Size(typing.NamedTuple):
    measure: str
    name: str
    value: int
    place: str


# {measure: limit} for those a file is held to: the design rules', and the long-functions and
# long-modules standards'. A function's length is a design rule's but in Python
def limits_for(settings, path):
    limits = {}
    in_library = is_under(path, settings.library_targets) and path.endswith(".py")
    in_design = is_under(path, settings.design_sources)
    if in_design:
        limits.update(complexity = settings.max_complexity, parameters = settings.max_parameters, methods = settings.max_methods)
    if in_library and "long-functions" in settings.standards or in_design and not path.endswith(".py"):
        limits.update(lines = settings.max_function_lines, nesting = settings.max_nesting)
    if in_library and "long-modules" in settings.standards:
        limits["module"] = settings.max_module_lines
    return limits


# Every size in a file, read from where it lies but placed at name
def sizes(path, name):
    functions, classes = code_units.units(path)
    found = [Size(measure, function.name, getattr(function, measure), "%s:%d" % (name, function.line))
             for function in functions for measure in ("complexity", "lines", "nesting", "parameters")]
    found += [Size("methods", kind.name, kind.methods, "%s:%d" % (name, kind.line)) for kind in classes]
    return found + [Size("module", os.path.basename(name), len(read_source(path).splitlines()), name)]


# The sizes in the changed files as the branch found them
def sizes_before(settings, names):
    found = []
    with tempfile.TemporaryDirectory() as directory:
        for number, name in enumerate(names):
            text = branch.text_before(settings.repo_root, name)
            if text is None:
                continue
            path = os.path.join(directory, "%d%s" % (number, os.path.splitext(name)[1]))
            with open(path, "w", encoding = "utf-8") as handle:
                handle.write(text)
            try:
                found += sizes(path, name)
            except SyntaxError:
                # What didn't parse then has no sizes to compare with
                continue
    return found


# {(measure, name): sizes, the largest first}
def by_name(found):
    named = collections.defaultdict(list)
    for size in sorted(found, key = lambda size: -size.value):
        named[size.measure, size.name].append(size)
    return named


# The file a size is in
def file_of(size):
    return size.place.split(":")[0]


# [(size, the one of its name it was before or None)], each before used once: one in the same file
# if there is any, else one that nothing left in its own file claimed. Both are the largest first
def matched(sizes_now, known):
    left, old = list(known), [None] * len(sizes_now)
    for is_match in (lambda size, other: file_of(size) == file_of(other), lambda size, other: True):
        for index, size in enumerate(sizes_now):
            found = next((other for other in left if is_match(size, other)), None) if old[index] is None else None
            if found:
                old[index] = found
                left.remove(found)
    return list(zip(sizes_now, old, strict = True))


# The smallest thing at least as large whose name is gone, now spent, or None
def renamed_from(size, gone):
    larger = [old for old in gone if old.measure == size.measure and old.value >= size.value]
    if not larger:
        return None
    old = min(larger, key = lambda old: old.value)
    gone.remove(old)
    return old


# One size over its limit that grew, or was over it from the start
def told(size, old, limit):
    return "%s: %s %s, %s, at most %d" % (
        size.place, size.name, WORDING[size.measure] % size.value,
        "and is new" if old is None else "up from %d" % old.value, limit)


# Everything over a limit in the changed files that is larger than the branch found it
def grown(settings, changed):
    names = sorted(name for name in changed.files if name.endswith(EXTENSIONS)
                   and not name.endswith(code_units.MINIFIED))
    limits = {name: limits_for(settings, os.path.join(settings.repo_root, name)) for name in names}
    now = [size for name in names if limits[name] and os.path.isfile(os.path.join(settings.repo_root, name))
           for size in sizes(os.path.join(settings.repo_root, name), name)]
    named, before = by_name(now), by_name(sizes_before(settings, names))
    gone = [size for key, found in before.items() if key not in named for size in found]
    found = []
    for (measure, name), ranked in named.items():
        over = [size for size in ranked if size.value > limits[file_of(size)].get(measure, size.value)]
        known = before.get((measure, name), [])
        for size, old in matched(over, known):
            old = old if known else renamed_from(size, gone)
            if old is None or size.value > old.value:
                found.append(told(size, old, limits[file_of(size)][measure]))
    return sorted(found)


# Whether anything is held to a limit
def is_on(settings):
    return bool(settings.design_sources or settings.library_targets and {"long-functions", "long-modules"} & set(settings.standards))
