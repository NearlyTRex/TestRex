# Imports
import os

# Local imports
from pytest_testrex import code_units, dead_code, packages, tools, unfinished
from pytest_testrex.dependencies import EXTENSIONS
from pytest_testrex.statement_coverage import find_sources

###########################################################
# Design rules
#
# One standard for the code under design_sources in every language TestRex
# reads: how large and how branchy a function may be, how much a class may
# hold, what is written twice, what nothing uses and what isn't finished. Python
# under type_sources is held to its types too, and the packages the code uses
# to those declared and approved. Each rule's findings are held to its baseline, like
# the library rules.
###########################################################

DESIGN_RULES = (
    "complexity", "function-size", "parameters", "class-size", "duplication", "dead-code", "unfinished", "types",
    "dependencies", "approved-dependencies")

# The setting that turns on each rule design_sources doesn't
SOURCES = {"types": "type_sources", "dependencies": "dependency_sources", "approved-dependencies": "approved_dependencies"}

# How to fix what each rule finds, told once under its findings
FIXES = {
    "complexity": (
        "To fix: return early for the special cases, give each group of branches a function named for what it decides, "
        "or replace a chain of comparisons with a table."),
    "function-size": (
        "To fix: move each step into a function named for what it does. Return or continue early instead of nesting the "
        "rest under a condition."),
    "parameters": (
        "To fix: pass the values that travel together as one object, or split the function if they serve different jobs."),
    "class-size": (
        "To fix: find the methods that use the same few fields and move them, with those fields, to a class of their own."),
    "duplication": (
        "To fix: move the shared code into one function both places call, taking what differs as a parameter."),
    "dead-code": (
        "To fix: delete it, with its tests. If something outside this repository calls it by name, add the name to "
        "dead_code_allowed in [tool.testrex]."),
    "types": (
        "To fix: correct the code or its annotation, and check for None before use. Don't silence it with a comment or Any."),
    "unfinished": (
        "To fix: write the missing code. If it isn't wanted, delete the function or the comment. A method subclasses must "
        "write is an @abstractmethod."),
    "dependencies": (
        "To fix: use the standard library or a package already declared. If a new one is truly needed, declare it; delete "
        "a declared one nothing imports. A program only ever run by name goes in [tool.deptry.per_rule_ignores] DEP002."),
    "approved-dependencies": (
        "To fix: do without the package. If it is truly needed, stop and ask a maintainer, who can add it to "
        "approved_dependencies in [tool.testrex]."),
}


# "path:line", as a path from the repository root
def place(settings, path, line):
    return "%s:%d" % (os.path.relpath(path, settings.repo_root), line)


# Each source with one of its functions
def functions(settings):
    return [(path, function) for path in code_units.written_sources(settings.design_sources)
            for function in code_units.units(path)[0]]


# Each function with too many branches to follow
def complex_functions(settings):
    return ["%s: %s has a complexity of %d, at most %d" % (
        place(settings, path, function.line), function.name, function.complexity, settings.max_complexity)
            for path, function in functions(settings) if function.complexity > settings.max_complexity]


# Each function too long or too deeply nested. Python's are the long-functions standard's
def oversized_functions(settings):
    found = []
    for path, function in functions(settings):
        if path.endswith(".py"):
            continue
        where = "%s: %s" % (place(settings, path, function.line), function.name)
        if function.lines > settings.max_function_lines:
            found.append("%s is %d lines, at most %d" % (where, function.lines, settings.max_function_lines))
        if function.nesting > settings.max_nesting:
            found.append("%s is nested %d deep, at most %d" % (where, function.nesting, settings.max_nesting))
    return found


# Each function that takes too much
def many_parameters(settings):
    return ["%s: %s takes %d parameters, at most %d" % (
        place(settings, path, function.line), function.name, function.parameters, settings.max_parameters)
            for path, function in functions(settings) if function.parameters > settings.max_parameters]


# Each class with too many methods
def large_classes(settings):
    return ["%s: %s has %d methods, at most %d" % (
        place(settings, path, found.line), found.name, found.methods, settings.max_methods)
            for path in code_units.written_sources(settings.design_sources)
            for found in code_units.units(path)[1] if found.methods > settings.max_methods]


CHECKS = {
    "complexity": complex_functions,
    "function-size": oversized_functions,
    "parameters": many_parameters,
    "class-size": large_classes,
    "duplication": tools.duplicates,
    "dead-code": dead_code.dead_code,
    "unfinished": unfinished.unfinished,
    "types": tools.type_errors,
    "dependencies": packages.undeclared,
    "approved-dependencies": packages.unapproved,
}


# The setting that names the code a rule reads
def sources_setting(rule):
    return SOURCES.get(rule, "design_sources")


# Why a rule is off for these settings, or None when it runs
def why_off(settings, rule):
    name = sources_setting(rule)
    return None if getattr(settings, name) else "no %s in [tool.testrex]" % name


# Everything a rule finds
def findings(settings, rule):
    return CHECKS[rule](settings)


# The design and type sources that hold no file the rules read
def empty_sources(settings):
    named = [(source, EXTENSIONS) for source in settings.design_sources + settings.dependency_sources]
    named += [(source, (".py",)) for source in settings.type_sources]
    return [os.path.relpath(source, settings.repo_root) for source, extensions in named
            if not os.path.exists(source) or not find_sources([source], extensions)]
