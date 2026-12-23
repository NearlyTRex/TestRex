# Imports
import ast
import os
import re
import typing

# Local imports
from pytest_testrex import imports, js_modules
from pytest_testrex.discovery import SCRIPT_LANGUAGES, callee_name, descendants, parsed
from pytest_testrex.parsers import get_parser
from pytest_testrex.statement_coverage import find_sources, read_source

###########################################################
# Dependencies between source files
#
# One graph over Python, JavaScript, TypeScript, Lua, C and C++: which file under
# architecture_sources names which other, and on which line. A name that
# resolves to no file there belongs to someone else, a library or the
# standard one, and makes no dependency.
#
# A Python import inside a function counts, unlike in imports.py: that module
# asks what runs while importing, this one what the code depends on. An import
# under `if TYPE_CHECKING:` never runs, so it doesn't.
###########################################################

C_EXTENSIONS = (".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx")
LUA_EXTENSIONS = SCRIPT_LANGUAGES["lua"].extensions
EXTENSIONS = (".py",) + C_EXTENSIONS + js_modules.EXTENSIONS + LUA_EXTENSIONS

# A string or character literal, kept so a /* inside one opens nothing, or a comment, dropped
LITERAL_OR_COMMENT = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|//[^\n]*|/\*.*?\*/', re.DOTALL)
INCLUDE = re.compile(r'^[ \t]*#[ \t]*(?:include|include_next|import)[ \t]*[<"]([^>"\n]+)[>"]', re.MULTILINE)


# One file naming another, and the line it does so on
class Dependency(typing.NamedTuple):
    source: str
    target: str
    line: int


# The sources without their comments, every line where it was
def without_comments(source):
    return LITERAL_OR_COMMENT.sub(
        lambda match: match.group() if match.group()[0] in "\"'" else "\n" * match.group().count("\n"), source)


# (name, line) of each header a C or C++ source includes
def included_headers(source):
    text = without_comments(source)
    return [(match.group(1), text.count("\n", 0, match.start(1)) + 1) for match in INCLUDE.finditer(text)]


# (name, line) of the literal string a call is given as its first argument, or nothing when it is computed
def literal_argument(call):
    arguments = call.child_by_field_name("arguments").named_children
    if not arguments or arguments[0].type != "string":
        return []
    return [(arguments[0].text.decode().strip("\"'[]"), call.start_point[0] + 1)]


# (name, line) of each module a Lua source requires by a literal name
def lua_modules(source):
    return [found for node in descendants(get_parser("lua").parse(source.encode()).root_node)
            if node.type == "function_call" and callee_name(node, SCRIPT_LANGUAGES["lua"]) == "require"
            for found in literal_argument(node)]


# Every import statement in a tree but those under `if TYPE_CHECKING:`
def runtime_imports(tree):
    found, pending = [], [tree]
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            found.append(node)
        elif isinstance(node, ast.If) and imports.is_type_checking(node.test):
            pending.extend(node.orelse)
        else:
            pending.extend(ast.iter_child_nodes(node))
    return found


# The directories a name may be relative to: each source root's own, and every one above it in the repository
def search_directories(sources, repo_root):
    found = []
    for source in sources:
        directory = source if os.path.isdir(source) else os.path.dirname(source)
        while directory not in found:
            found.append(directory)
            if directory == repo_root:
                break
            directory = os.path.dirname(directory)
    return found


# Finds which file under architecture_sources each name in a source stands for
class Resolver:

    # Ready to resolve names among the files, searching the directories in order
    def __init__(self, files, directories, aliases):
        self.aliases = aliases
        self.files = frozenset(files)
        self.directories = directories
        self.modules = {imports.module_name(path): path for path in files if path.endswith(".py")}

    # The first path that is one of the files, or None
    def first_known(self, candidates):
        return next((path for path in map(os.path.normpath, candidates) if path in self.files), None)

    # The header an include names: beside the source, else from a search directory
    def header(self, path, name):
        return self.first_known(os.path.join(directory, name) for directory in [os.path.dirname(path), *self.directories])

    # The file a JavaScript or TypeScript module name stands for
    def script(self, path, name):
        return self.first_known(self.aliases.candidates(path, name))

    # The file a Lua module name stands for, a.b being a/b.lua or a/b/init.lua
    def lua_module(self, _, name):
        relative = name.replace(".", os.sep)
        return self.first_known(os.path.join(directory, relative + ending) for directory in self.directories
                                for ending in (".lua", os.sep + "init.lua"))

    # (file, line) for each module a Python file takes something from
    def python_targets(self, path):
        name = imports.module_name(path)
        package = name if os.path.basename(path) == "__init__.py" else name.rpartition(".")[0]
        return [(self.modules.get(module), node.lineno) for node in runtime_imports(parsed(path))
                for module, taken in imports.loaded_modules(node, package, self.modules) if taken]

    # (file or None, line) for each name a file depends on
    def targets(self, path):
        if path.endswith(".py"):
            return self.python_targets(path)
        source = read_source(path)
        if path.endswith(C_EXTENSIONS):
            names, resolve = included_headers(source), self.header
        elif path.endswith(js_modules.EXTENSIONS):
            names, resolve = js_modules.imported_modules(path, source), self.script
        else:
            names, resolve = lua_modules(source), self.lua_module
        return [(resolve(path, name), line) for name, line in names]


# The files under architecture_sources, and each dependency of one on another once, at its first line
def read_dependencies(sources, repo_root, js_aliases = None):
    files = find_sources(sources, EXTENSIONS)
    resolver = Resolver(files, search_directories(sources, repo_root), js_modules.Aliases(js_aliases or {}, repo_root))
    first_lines = {}
    for path in files:
        for target, line in resolver.targets(path):
            if target is not None and target != path:
                first_lines[path, target] = min(line, first_lines.get((path, target), line))
    return files, [Dependency(source, target, line) for (source, target), line in sorted(first_lines.items())]
