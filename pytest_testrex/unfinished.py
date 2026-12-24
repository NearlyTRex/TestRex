# Imports
import ast
import re

# Local imports
from pytest_testrex.code_units import syntax_tree, written_sources
from pytest_testrex.discovery import FUNCTION_DEFS, SCRIPT_LANGUAGES, callee_name, descendants, parsed
from pytest_testrex.standards import comments_and_docstrings, dotted_name
from pytest_testrex.statement_coverage import read_source

###########################################################
# Unfinished work
#
# Code that says it isn't done: a TODO, a comment standing where code was left
# out, a function with no body, and one that only says it isn't implemented.
# Each passes every test that doesn't reach it, and a coverage floor too when
# the stub itself is run.
###########################################################

# A marker opens its comment or is followed by what is left to do; prose may name one
MARKER = re.compile(r"^[\s#/*!-]*(TODO|FIXME|XXX|HACK)\b|\b(TODO|FIXME|XXX|HACK)(?=\(\w|:)", re.MULTILINE)

# What stands in for code: an edit pasted without its context, or a promise of code to come
STAND_IN = re.compile("|".join([
    r"\brest of (the |this )?[\w ]+ (is |are |stays? |remains? )?(unchanged|the same|as before|omitted)\b",
    r"\.\.\. ?(the )?(rest|existing|remaining|previous|other)\b", r"\bexisting (code|logic|methods?|implementation) here\b",
    r"\b(code|logic|implementation) goes here\b", r"\byour (code|logic) here\b", r"\bomitted for brevity\b",
    r"\bnot yet implemented\b", r"\bnot implemented yet\b", r"\bimplement (this|me) later\b",
    r"\bplaceholder (implementation|for now)\b", r"\bstub(bed out)? for now\b",
    r"\bin a real (implementation|application|app|system|project)\b",
]), re.IGNORECASE)

NOT_IMPLEMENTED = re.compile(r"\b(?:not (?:yet )?implemented|unimplemented)\b", re.IGNORECASE)

# The decorators of a function that only declares what another must do
DECLARING = ("abstractmethod", "hookspec")

# What stops a program with a message, by the node type and the function called
FAILING_CALLS = {"call_expression": ("assert", "abort"), "function_call": ("error", "assert")}


# (line, what) for each comment that says something is missing
def comment_problems(comments):
    return [(line + text.count("\n", 0, found.end()), "says %r" % found.group().strip(" \t\n#/*!-")) for line, text in comments
            for found in [MARKER.search(text) or STAND_IN.search(text)] if found]


# Whether a statement does nothing: pass, ... or a docstring
def does_nothing(statement):
    return isinstance(statement, ast.Pass) or isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant)


# {function: the class whose body holds it} for a Python tree's methods
def methods(tree):
    return {child: node for node in ast.walk(tree) if isinstance(node, ast.ClassDef) for child in node.body
            if isinstance(child, FUNCTION_DEFS)}


# Whether a function's decorator or class explains a body that isn't there: an abstract method, an
# overload or a hook, or a method that overrides one or belongs to a protocol
def may_be_empty(function, owner):
    return bool(function.decorator_list) or owner is not None and bool(owner.bases)


# Whether a function is written elsewhere: an abstract method's subclass, or a pytest hook's plugin
def is_abstract(function):
    return any((dotted_name(decorator, {}) or "").rpartition(".")[2] in DECLARING for decorator in function.decorator_list)


# Whether a raise is of NotImplementedError
def raises_not_implemented(node):
    raised = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
    return dotted_name(raised, {}) == "NotImplementedError"


# (line, what) for each function in a Python tree that isn't written
def python_stubs(tree):
    owners = methods(tree)
    found = []
    for function in ast.walk(tree):
        if not isinstance(function, FUNCTION_DEFS):
            continue
        if all(does_nothing(statement) for statement in function.body) and not may_be_empty(function, owners.get(function)):
            found.append((function.lineno, "%s has no body" % function.name))
        if not is_abstract(function):
            found.extend((node.lineno, "%s raises NotImplementedError" % function.name)
                         for node in ast.walk(function) if isinstance(node, ast.Raise) and raises_not_implemented(node))
    return found


# Whether a node throws, or calls something that stops the program
def fails(node, language):
    if node.type == "throw_statement":
        return True
    return node.type in FAILING_CALLS and callee_name(node, SCRIPT_LANGUAGES[language]) in FAILING_CALLS[node.type]


# (line, what) for each failure in another language that says it isn't implemented
def script_stubs(path):
    language = "lua" if path.endswith(".lua") else "javascript"
    return [(node.start_point[0] + 1, "says %r" % found.group()) for node in descendants(syntax_tree(path))
            if fails(node, language) for found in [NOT_IMPLEMENTED.search(node.text.decode())] if found]


# (line, what) for everything unfinished in a file, each once
def problems(path):
    if path.endswith(".py"):
        tree = parsed(path)
        return sorted(set(comment_problems(comments_and_docstrings(read_source(path), tree)) + python_stubs(tree)))
    comments = [(node.start_point[0] + 1, node.text.decode()) for node in descendants(syntax_tree(path)) if node.type == "comment"]
    return sorted(set(comment_problems(comments) + script_stubs(path)))


# Everything unfinished under design_sources, as "path:line: what"
def unfinished(settings):
    return ["%s:%d: %s" % (settings.relative(path), line, what)
            for path in written_sources(settings.design_sources) for line, what in problems(path)]
