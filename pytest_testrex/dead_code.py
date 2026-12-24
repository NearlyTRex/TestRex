# Imports
import ast
import collections
import fnmatch
import functools
import os
import re
import typing

# Local imports
from pytest_testrex import branch, js_modules
from pytest_testrex.code_units import CLASSES, FUNCTIONS, field_text, function_name, syntax_tree, written_sources
from pytest_testrex.dependencies import C_EXTENSIONS, EXTENSIONS, INCLUDE, without_comments
from pytest_testrex.discovery import FUNCTION_DEFS, descendants, is_ignored, parsed, script_language
from pytest_testrex.statement_coverage import SKIPPED_DIRS

###########################################################
# Dead code
#
# A function, method, class or Python constant whose name nothing else in the
# repository mentions. Only names are compared, so a name in a string, a config
# or another language is a use, and two things of one name keep each other
# alive: what is reported is dead, and some of what is dead is not reported. The
# tests are no use: code only they call is code nobody needs.
#
# Code that something outside the repository calls by name, such as a
# framework's hooks, goes in dead_code_allowed. A decorated Python function and
# a C++ override are taken to be called through what they are given to.
###########################################################

# Files besides the sources that may name something in them
TEXT_EXTENSIONS = (
    ".toml", ".cfg", ".ini", ".json", ".yml", ".yaml", ".sh", ".ps1", ".cmake", ".txt", ".html", ".xml", ".in")

WORD = re.compile(r"[A-Za-z_$][\w$]*")
LUA_STRING_OR_COMMENT = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|--\[\[.*?\]\]|--[^\n]*', re.DOTALL)

# Decorators that leave a function to be called by its own name
PLAIN_DECORATORS = {"staticmethod", "classmethod", "property"}

# Names the language itself calls
CALLED_BY_LANGUAGE = {"main", "constructor", "anonymous"}


# One name given to something: its line, and how often its own body uses it, as recursion does
class Definition(typing.NamedTuple):
    name: str
    line: int
    own_uses: int


# Every word in a text, counted
def words(text):
    return collections.Counter(WORD.findall(text))


# The names one Python node uses: what it reads, imports or says in a string
def names_used(node):
    if isinstance(node, ast.Name):
        return [node.id] if isinstance(node.ctx, ast.Load) else []
    if isinstance(node, ast.Attribute):
        return [node.attr]
    if isinstance(node, ast.alias):
        return node.name.split(".")
    return WORD.findall(node.value) if isinstance(node, ast.Constant) and isinstance(node.value, str) else []


# How often a Python tree uses each name, a docstring using none
def python_uses(tree):
    nodes = list(ast.walk(tree))
    documentation = {id(node.value) for node in nodes if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)}
    return collections.Counter(name for node in nodes if id(node) not in documentation for name in names_used(node))


# Whether nothing but its own name leads to a Python function or class
def is_plain(node):
    return all(isinstance(decorator, ast.Name) and decorator.id in PLAIN_DECORATORS for decorator in node.decorator_list)


# The functions, methods, classes and module-level constants a Python file defines
def python_definitions(tree):
    found = [Definition(node.name, node.lineno, python_uses(node)[node.name]) for node in ast.walk(tree)
             if isinstance(node, FUNCTION_DEFS + (ast.ClassDef,)) and is_plain(node)]
    return found + [Definition(target.id, node.lineno, 0) for node in tree.body if isinstance(node, ast.Assign)
                    for target in node.targets if isinstance(target, ast.Name)]


# A source's text without its comments, or the C and C++ headers it includes: Unit.h is no use of Unit
def code_text(path, text):
    if path.endswith(".lua"):
        return LUA_STRING_OR_COMMENT.sub(lambda match: match.group() if match.group()[0] in "\"'" else "", text)
    if path.endswith(C_EXTENSIONS):
        return INCLUDE.sub("", without_comments(text))
    return without_comments(text) if path.endswith(js_modules.EXTENSIONS) else text


# The last part of a name such as Unit::attack or module.attack
def last_part(name):
    return re.split(r"[.:]+", name)[-1]


# Whether a C++ function overrides one it inherits, and so is called through that one
def is_override(node):
    declarator = node.child_by_field_name("declarator")
    return declarator is not None and any(child.type == "virtual_specifier" for child in descendants(declarator))


# The functions, methods and classes a file in another language defines
def script_definitions(path):
    found = []
    for node in descendants(syntax_tree(path)):
        body = node.child_by_field_name("body")
        if body is None or node.type not in FUNCTIONS | CLASSES or is_override(node):
            continue
        name = last_part(function_name(node) if node.type in FUNCTIONS else field_text(node, "name") or "anonymous")
        # A destructor or an operator is called without its name
        if WORD.fullmatch(name):
            said = words(code_text(path, body.text.decode()))[name]
            found.append(Definition(name, node.start_point[0] + 1, said - declared(body)[name] if said else 0))
    return found


# The name a node only declares, not uses, or None: a C++ declaration's, or a class or function's own
def declared_name(node):
    if node.type == "function_declarator":
        return last_part(node.child_by_field_name("declarator").text.decode())
    if node.type in CLASSES and node.child_by_field_name("body") is not None:
        return field_text(node, "name")
    if node.type in FUNCTIONS and node.child_by_field_name("declarator") is None:
        return last_part(function_name(node))
    return None


# How often each name is only declared under a node
def declared(root):
    return collections.Counter(filter(None, map(declared_name, descendants(root))))


# The text of a file, whatever in it is not UTF-8 replaced
def text_of(path):
    with open(path, "r", encoding = "utf-8", errors = "replace") as handle:
        return handle.read()


# Every file of the repository, but those git ignores where it can say
def repository_files(repo_root):
    listed = branch.git(repo_root, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
    if listed is not None:
        return [path for path in (os.path.join(repo_root, name) for name in listed.split("\0") if name) if os.path.isfile(path)]
    found = []
    for root, dirs, files in os.walk(repo_root):
        dirs[:] = [name for name in dirs if name not in SKIPPED_DIRS]
        found.extend(os.path.join(root, name) for name in files)
    return found


# Whether a file is a test, or lies among them
def is_test(settings, path):
    return is_ignored(path, (settings.tests_dir,)) or script_language(os.path.basename(path), settings.script_test_patterns) is not None


# How often each file uses each name
def uses_in(path):
    if path.endswith(".py"):
        try:
            return python_uses(parsed(path))
        except SyntaxError:
            return words(text_of(path))
    return words(code_text(path, text_of(path)))


# How often the repository outside its tests uses each name
def all_uses(settings, sources):
    others = [path for path in repository_files(settings.repo_root) if path.endswith(EXTENSIONS + TEXT_EXTENSIONS)]
    found = collections.Counter()
    for path in {*sources, *others}:
        if not is_test(settings, path):
            found.update(uses_in(path))
    for path in sources:
        if not path.endswith(".py"):
            found.subtract(declared(syntax_tree(path)))
    return found


# Whether a name is called by something the repository doesn't hold
def is_called_elsewhere(settings, name):
    return name in CALLED_BY_LANGUAGE or name.startswith("__") and name.endswith("__") or any(
        fnmatch.fnmatchcase(name, pattern) for pattern in settings.dead_code_allowed)


# Each definition under design_sources that nothing but itself and the tests names
@functools.lru_cache(maxsize = None)
def dead_code(settings):
    sources = [path for path in written_sources(settings.design_sources) if not is_test(settings, path)]
    defined = {path: python_definitions(parsed(path)) if path.endswith(".py") else script_definitions(path) for path in sources}
    uses = all_uses(settings, sources)
    for found in defined.values():
        for definition in found:
            uses[definition.name] -= definition.own_uses
    return ["%s:%d: nothing uses %s outside the tests" % (os.path.relpath(path, settings.repo_root), found.line, found.name)
            for path in sources for found in defined[path]
            if uses[found.name] <= 0 and not is_called_elsewhere(settings, found.name)]
