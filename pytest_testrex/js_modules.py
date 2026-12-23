# Imports
import json
import os
import re

# Local imports
from pytest_testrex.discovery import SCRIPT_LANGUAGES, callee_name, descendants
from pytest_testrex.parsers import get_parser

###########################################################
# JavaScript and TypeScript modules
#
# Which modules a script imports, and which file each name stands for: relative
# names, the js_aliases setting, and the paths and baseUrl of the nearest
# tsconfig.json or jsconfig.json, with what it extends. Any other name is a
# package. `import type` is erased before anything runs, so, like a Python
# import under TYPE_CHECKING, it makes no dependency.
###########################################################

EXTENSIONS = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts")
GRAMMARS = {".ts": "typescript", ".mts": "typescript", ".cts": "typescript", ".tsx": "tsx"}

# TypeScript imports a module by the name it compiles to, so ./a.js may be a.ts
COMPILED_FROM = {".js": (".ts", ".tsx"), ".jsx": (".tsx",), ".mjs": (".mts",), ".cjs": (".cts",)}
CONFIG_NAMES = ("tsconfig.json", "jsconfig.json")

# A string, kept, or a comment or trailing comma, which a tsconfig may hold and JSON may not
STRING_OR_COMMENT = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', re.DOTALL)
STRING_OR_COMMA = re.compile(r'"(?:\\.|[^"\\])*"|,(?=\s*[}\]])')

IMPORT_STATEMENTS = ("import_statement", "import_require_clause", "export_statement")
LOADERS = ("require", "import")


# The text of a string literal node
def string_text(node):
    return node.text.decode().strip("\"'`")


# The string an import, export or loading call names its module by, or None
def module_string(node):
    if node.type in IMPORT_STATEMENTS:
        if any(child.type == "type" for child in node.children):
            return None
        return next((child for child in node.children if child.type == "string"), None)
    if node.type == "call_expression" and callee_name(node, SCRIPT_LANGUAGES["javascript"]) in LOADERS:
        first = next(iter(node.child_by_field_name("arguments").named_children), None)
        return first if first is not None and first.type == "string" else None
    return None


# (name, line) of each module a script imports, re-exports or requires by a literal name
def imported_modules(path, source):
    parser = get_parser(GRAMMARS.get(os.path.splitext(path)[1], "javascript"))
    return [(string_text(found), node.start_point[0] + 1) for node in descendants(parser.parse(source.encode()).root_node)
            for found in [module_string(node)] if found is not None]


# The table in a tsconfig.json, which allows comments and trailing commas
def read_config(path):
    with open(path, "r", encoding = "utf-8") as handle:
        text = handle.read()
    for pattern in (STRING_OR_COMMENT, STRING_OR_COMMA):
        text = pattern.sub(lambda match: match.group() if match.group().startswith('"') else "", text)
    try:
        return json.loads(text)
    except ValueError as error:
        raise ValueError("%s does not parse, so its path aliases are unknown: %s" % (path, error)) from error


# {pattern: absolute targets} a config gives, over those of the configs it extends. Its
# baseUrl is the pattern "*", tried when no other matches. A config from a package has no aliases here
def config_aliases(path, seen = ()):
    if path in seen or not os.path.isfile(path):
        return {}
    directory, table = os.path.dirname(path), read_config(path)
    extended = table.get("extends", [])
    found = {}
    for name in [extended] if isinstance(extended, str) else extended:
        if name.startswith("."):
            base = os.path.join(directory, name)
            found.update(config_aliases(os.path.normpath(base if base.endswith(".json") else base + ".json"), seen + (path,)))
    options = table.get("compilerOptions", {})
    root = os.path.join(directory, options.get("baseUrl", "."))
    if "baseUrl" in options:
        found["*"] = [os.path.join(root, "*")]
    found.update({pattern: [os.path.join(root, target) for target in targets]
                  for pattern, targets in options.get("paths", {}).items()})
    return found


# What a name puts in a pattern's *, "" when the pattern has none, or None when it doesn't match
def matched(pattern, name):
    before, star, after = pattern.partition("*")
    if not star:
        return "" if name == pattern else None
    fits = len(name) >= len(before) + len(after) and name.startswith(before) and name.endswith(after)
    return name[len(before):len(name) - len(after)] if fits else None


# Finds the paths a script's module name may stand for
class Aliases:

    # Ready to look names up: js_aliases is {prefix: absolute path}, and configs are
    # searched for from a script's directory up to repo_root
    def __init__(self, js_aliases, repo_root):
        self.js_aliases = js_aliases
        self.repo_root = repo_root
        self.configs = {}

    # The aliases that hold for scripts in a directory, from the nearest config
    def config_for(self, directory):
        if directory not in self.configs:
            path = next((os.path.join(directory, name) for name in CONFIG_NAMES
                         if os.path.isfile(os.path.join(directory, name))), None)
            if path:
                self.configs[directory] = config_aliases(path)
            elif directory in (self.repo_root, os.path.dirname(directory)):
                self.configs[directory] = {}
            else:
                self.configs[directory] = self.config_for(os.path.dirname(directory))
        return self.configs[directory]

    # The paths a name may stand for before extensions, the most specific alias first
    def bases(self, path, name):
        if name.startswith("."):
            return [os.path.join(os.path.dirname(path), name)]
        prefixes = sorted((prefix for prefix in self.js_aliases if name.startswith(prefix)), key = len, reverse = True)
        found = [os.path.join(self.js_aliases[prefix], name[len(prefix):].lstrip("/")) for prefix in prefixes]
        aliases = self.config_for(os.path.dirname(path))
        for pattern in sorted(aliases, key = lambda pattern: len(pattern.partition("*")[0]), reverse = True):
            middle = matched(pattern, name)
            if middle is not None:
                found += [target.replace("*", middle) for target in aliases[pattern]]
        return found

    # Every file a name may stand for: as written, as the TypeScript it was compiled from, with an
    # extension added, or as a directory's index
    def candidates(self, path, name):
        for base in self.bases(path, name):
            stem, extension = os.path.splitext(base)
            yield base
            yield from (stem + source for source in COMPILED_FROM.get(extension, ()))
            yield from (base + ending for ending in EXTENSIONS)
            yield from (os.path.join(base, "index" + ending) for ending in EXTENSIONS)
