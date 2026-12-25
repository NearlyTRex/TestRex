# Imports
import collections
import functools
import os

# Local imports
from pytest_testrex import dependencies, imports

###########################################################
# Architecture rules
#
# What may depend on what, over the files under architecture_sources in every
# language TestRex reads. A component is a directory directly under a source
# root, or a file there. Each rule's findings are held to its baseline, like
# the library rules.
#
# A loop is counted by the dependencies inside it, not as one finding: a count
# of loops would stay the same while a tangle swallowed another directory, and
# would not fall until the last dependency holding it together was cut.
###########################################################

ARCHITECTURE_RULES = ("file-cycles", "component-cycles", "layers", "god-modules")

# How to fix what each rule finds, told once under its findings
FIXES = {
    "file-cycles": (
        "To fix: cut one dependency of each loop. Move what both files need into a third that neither imports back, "
        "or in C++ forward-declare the type in the header and include it in the .cpp."),
    "component-cycles": (
        "To fix: decide which component is the lower one and remove its dependencies on the higher. Move the shared code "
        "down, or have the higher one pass in what the lower needs. The dependencies made in fewest places come first."),
    "layers": (
        "To fix: move the code to the layer that may use it, or pass in what it needs from above. Change the layers in "
        "[tool.testrex] only when the design itself changed."),
    "god-modules": (
        "To fix: split the file by responsibility, so that each part needs only some of the dependencies."),
}


# "a.py:3", a dependency's place as a path from the repository root
def place(settings, dependency):
    return "%s:%d" % (os.path.relpath(dependency.source, settings.repo_root), dependency.line)


# What each node depends on, from (source, target) pairs
def as_graph(pairs):
    graph = collections.defaultdict(set)
    for source, target in pairs:
        graph[source].add(target)
        graph.setdefault(target, set())
    return dict(graph)


# {(source, target): the way back from target to source} for each pair inside a loop
def looping_pairs(pairs):
    graph = as_graph(pairs)
    found = {}
    for group in imports.cyclic_groups(graph):
        members = set(group)
        for source in group:
            for target in sorted(graph[source] & members):
                found[source, target] = imports.path_between(graph, members, target, source)
    return found


# Each dependency between two files of a loop. Python's loops are the import-cycles
# standard's, which knows which imports run at import time
def file_cycles(settings, _, found):
    lines = {(dependency.source, dependency.target): dependency for dependency in found
             if not dependency.source.endswith(".py")}
    return ["%s: depends on %s, which leads back: %s" % (
        place(settings, lines[pair]), os.path.relpath(pair[1], settings.repo_root),
        " -> ".join(os.path.relpath(path, settings.repo_root) for path in way_back))
            for pair, way_back in looping_pairs(lines).items()]


# The component a file belongs to, as a path from the repository root: the directory it is in
# directly under its source root, or the file itself without its extension, so a header and its
# source are one. The innermost root counts when one is inside another
def component_of(settings, path):
    roots = [root for root in settings.architecture_sources if path.startswith(root + os.sep)]
    if not roots:
        return os.path.splitext(os.path.relpath(path, settings.repo_root))[0]
    root = max(roots, key = len)
    first = os.path.relpath(path, root).split(os.sep)[0]
    name = first if os.path.isdir(os.path.join(root, first)) else os.path.splitext(first)[0]
    return os.path.relpath(os.path.join(root, name), settings.repo_root)


# Each dependency between two components of a loop, those made in the fewest places first
def component_cycles(settings, _, found):
    places = collections.defaultdict(list)
    for dependency in found:
        pair = component_of(settings, dependency.source), component_of(settings, dependency.target)
        if pair[0] != pair[1]:
            places[pair].append(dependency)
    looping = looping_pairs(places)
    return ["%s: %s depends on %s in %d place(s), which leads back: %s" % (
        place(settings, places[pair][0]), *pair, len(places[pair]), " -> ".join(looping[pair]))
            for pair in sorted(looping, key = lambda pair: (len(places[pair]), pair))]


# The names in each layer, the top one first
def layer_members(layers):
    return [[name.strip() for name in layer.split("|")] for layer in layers]


# (layer number from the top, name) of the innermost layer entry holding a file, or None
def layer_of(settings, path):
    relative = os.path.relpath(path, settings.repo_root)
    holding = [(len(name), number, name) for number, names in enumerate(layer_members(settings.layers))
               for name in names if relative.startswith(name + os.sep) or name in (relative, os.path.splitext(relative)[0])]
    return max(holding)[1:] if holding else None


# What is wrong with a dependency between two placed files, or None
def layer_problem(source, target):
    if source[0] == target[0] and source[1] != target[1]:
        return "%s and %s share a layer, so neither may depend on the other" % (source[1], target[1])
    if source[0] > target[0]:
        return "%s is below %s, so it may not depend on it" % (source[1], target[1])
    return None


# Each dependency that goes up or across the layers, each component in no layer, and each
# layer entry that holds no file, which would otherwise guard nothing
def layer_breaks(settings, files, found):
    placed = {path: layer_of(settings, path) for path in files}
    problems = []
    for dependency in found:
        source, target = placed[dependency.source], placed[dependency.target]
        problem = layer_problem(source, target) if source and target else None
        if problem:
            problems.append("%s: depends on %s; %s" % (
                place(settings, dependency), os.path.relpath(dependency.target, settings.repo_root), problem))
    missing = sorted({component_of(settings, path) for path, layer in placed.items() if layer is None})
    used = {layer[1] for layer in placed.values() if layer}
    unused = [name for names in layer_members(settings.layers) for name in names if name not in used]
    return (problems + ["%s: in no layer; add it to layers in [tool.testrex]" % name for name in missing]
            + ["%s: named in layers, but holds no source file" % name for name in unused])


# Whether a package's __init__.py depends on a file inside the package, which it is there to list
def lists_own_package(dependency):
    folder, name = os.path.split(dependency.source)
    return name == "__init__.py" and dependency.target.startswith(folder + os.sep)


# Each file that depends on too many others, or that many depend on while it depends on more than a few
def god_modules(settings, files, found):
    outgoing = collections.Counter(dependency.source for dependency in found if not lists_own_package(dependency))
    incoming = collections.Counter(dependency.target for dependency in found)
    problems = []
    for path in files:
        name, needs, users = os.path.relpath(path, settings.repo_root), outgoing[path], incoming[path]
        if needs > settings.max_dependencies:
            problems.append("%s: depends on %d files, at most %d" % (name, needs, settings.max_dependencies))
        elif users > settings.hub_dependents and needs > settings.max_hub_dependencies:
            problems.append("%s: %d files depend on it and it depends on %d; a file with over %d dependents may have at most %d" % (
                name, users, needs, settings.hub_dependents, settings.max_hub_dependencies))
    return problems


CHECKS = {
    "file-cycles": file_cycles,
    "component-cycles": component_cycles,
    "layers": layer_breaks,
    "god-modules": god_modules,
}


# The files under architecture_sources and their dependencies, read once for every rule
@functools.lru_cache(maxsize = None)
def read(settings):
    return dependencies.read_dependencies(settings.architecture_sources, settings.repo_root, settings.js_aliases)


# Why a rule is off for these settings, or None when it runs
def why_off(settings, rule):
    if not settings.architecture_sources:
        return "no architecture_sources in [tool.testrex]"
    if rule == "layers" and not settings.layers:
        return "no layers in [tool.testrex]"
    return None


# Everything a rule finds
def findings(settings, rule):
    return CHECKS[rule](settings, *read(settings))


# The architecture sources that hold no file in a language TestRex reads
def empty_sources(settings):
    files, _ = read(settings)
    return [os.path.relpath(source, settings.repo_root) for source in settings.architecture_sources
            if not any(path == source or path.startswith(source + os.sep) for path in files)]
