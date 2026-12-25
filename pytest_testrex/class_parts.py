# Imports
import ast
import collections
import os
import typing

# Local imports
from pytest_testrex.code_units import written_sources
from pytest_testrex.dead_code import names_used
from pytest_testrex.discovery import parsed

###########################################################
# Class parts
#
# A class too large for one file is split into mixins, each a base class that
# holds one of its subjects. Such a part is only ever used by the class it is
# part of, so it is told by that: one class inherits it, and nothing else names
# it. Loose in a directory of other things, the parts read as modules of their
# own, so they and their class belong in a package that is mostly them.
#
# Only Python is read. A base several classes share, or that other code names,
# is a class in its own right and may be anywhere.
###########################################################


# One class: the file and line it is in, and the names of its bases
class Definition(typing.NamedTuple):
    path: str
    line: int
    name: str
    bases: tuple


# The last part of a base as written: Base for base.Base, or None for a call or a subscript
def base_name(node):
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else None


# Every class at the top of a file
def definitions(path):
    return [Definition(path, node.lineno, node.name, tuple(filter(None, map(base_name, node.bases))))
            for node in parsed(path).body if isinstance(node, ast.ClassDef)]


# {name: the files that name it}, but for each package's __init__.py, which only hands names on
def named_in(paths):
    found = collections.defaultdict(set)
    for path in paths:
        if os.path.basename(path) == "__init__.py":
            continue
        for name in {name for node in ast.walk(parsed(path)) for name in names_used(node)}:
            found[name].add(path)
    return found


# (part, the class it is part of) for each class only one other, in another file, inherits or names
def parts(paths):
    classes = [found for path in paths for found in definitions(path)]
    defined = collections.Counter(found.name for found in classes)
    heirs = collections.defaultdict(list)
    for found in classes:
        for base in found.bases:
            heirs[base].append(found)
    named = named_in(paths)
    return [(found, heirs[found.name][0]) for found in classes
            if defined[found.name] == 1 and len(heirs[found.name]) == 1 and heirs[found.name][0].path != found.path
            and named[found.name] <= {found.path, heirs[found.name][0].path}]


# Whether at most half of the modules in a directory are in split
def is_mostly_others(directory, split):
    modules = {os.path.join(directory, name) for name in os.listdir(directory)
               if name.endswith(".py") and name != "__init__.py"}
    return len(modules & split) * 2 <= len(modules)


# Each part that isn't in a package made for the class it is part of
def misplaced_parts(settings):
    found = parts([path for path in written_sources(settings.design_sources) if path.endswith(".py")])
    split = {member.path for pair in found for member in pair}
    problems = []
    for part, whole in found:
        directory = os.path.dirname(whole.path)
        where = "%s:%d: %s is only a part of %s" % (
            os.path.relpath(part.path, settings.repo_root), part.line, part.name, whole.name)
        if os.path.dirname(part.path) != directory:
            problems.append("%s, but isn't in its package, %s" % (where, os.path.relpath(directory, settings.repo_root)))
        elif is_mostly_others(directory, split):
            problems.append("%s, but %s isn't a package of their own" % (where, os.path.relpath(directory, settings.repo_root)))
    return problems
