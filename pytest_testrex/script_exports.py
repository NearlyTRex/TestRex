# Imports
import collections
import fnmatch
import os
import re
import typing

# Local imports
from pytest_testrex import js_modules
from pytest_testrex.code_units import MINIFIED, field_text, syntax_tree, written_sources
from pytest_testrex.dead_code import is_called_elsewhere, is_test, repository_files, text_of
from pytest_testrex.discovery import SCRIPT_LANGUAGES, callee_name, descendants
from pytest_testrex.parsers import get_parser

###########################################################
# Exports nothing imports
#
# What a JavaScript or TypeScript module under design_sources exports and no
# script or page in the repository imports, the tests among them: a function
# exported to be tested is used. Both ways of writing modules are read, and a
# module loaded whole counts as wholly used unless the file only names its parts. So does
# one named in a string by a script that loads a computed name.
#
# A script in js_entries is loaded by something else, such as a page, a bundler
# or a framework, so what it exports, or passes on from another, is used.
###########################################################

# A use of everything a module exports
EVERYTHING = "*"

# The name of what `export default` exports, and of a CommonJS module that is one value
DEFAULT = "default"
WHOLE = "module.exports"

# The script inside a page; a browser ends it at a closing tag with anything after the name
PAGE_SCRIPT = re.compile(r"<script\b[^>]*>(.*?)</script\b[^>]*>", re.DOTALL | re.IGNORECASE)
PAGES = (".html", ".htm")

DECLARED_NAMES = ("identifier", "shorthand_property_identifier_pattern")


# What one script exports, {name: line}, what it uses, {(module, name)}, the modules it passes
# everything on from, and the files it names in strings when it loads one by a computed name
class Module(typing.NamedTuple):
    exports: dict
    uses: set
    passed_on: set
    files_named: set


# A script nothing was read from yet
def empty_module():
    return Module({}, set(), set(), set())


###########################################################
# Reading one script
###########################################################

# The names a variable's pattern gives: x, or a and c in {a, b: c}
def pattern_names(node):
    if node.type in DECLARED_NAMES:
        return [node.text.decode()]
    if node.type == "pair_pattern":
        return pattern_names(node.child_by_field_name("value"))
    if node.type in ("assignment_pattern", "object_assignment_pattern"):
        return pattern_names(node.child_by_field_name("left"))
    return [name for child in node.named_children for name in pattern_names(child)] if node.type.endswith("_pattern") else []


# The names a declaration after `export` gives
def declaration_names(node):
    if node.type == "ambient_declaration":
        return [name for child in node.named_children for name in declaration_names(child)]
    name = field_text(node, "name")
    if name is not None:
        return [name]
    return [name for child in node.named_children if child.type == "variable_declarator"
            for name in pattern_names(child.child_by_field_name("name"))]


# (name, name outside) of each {a as b} under a node
def specifiers(node):
    return [(field_text(found, "name"), field_text(found, "alias") or field_text(found, "name"))
            for found in descendants(node) if found.type in ("import_specifier", "export_specifier")]


# Read one export statement into a module
def read_export(node, module):
    line = node.start_point[0] + 1
    source = node.child_by_field_name("source")
    declaration = node.child_by_field_name("declaration")
    kinds = {child.type for child in node.children}
    if "default" in kinds:
        module.exports[DEFAULT] = line
    if "=" in kinds:
        module.exports[WHOLE] = line
    if declaration is not None and "default" not in kinds:
        module.exports.update(dict.fromkeys(declaration_names(declaration), line))
    if "namespace_export" in kinds:
        module.exports[node.named_children[0].named_children[0].text.decode()] = line
        module.uses.add((js_modules.string_text(source), EVERYTHING))
    if "*" in kinds:
        module.passed_on.add(js_modules.string_text(source))
    pairs = specifiers(node)
    module.exports.update({outer: line for _, outer in pairs})
    if source is not None:
        module.uses.update((js_modules.string_text(source), inner) for inner, _ in pairs)


# The object literal's own names, or the whole module's for any other value
def value_names(node):
    if node.type != "object":
        return [WHOLE]
    return [field_text(child, "key") or field_text(child, "name") or child.text.decode()
            for child in node.named_children if child.type in ("pair", "method_definition", "shorthand_property_identifier")]


# Read `module.exports = ...`, `module.exports.name = ...` or `exports.name = ...` into a module
def read_assignment(node, module):
    target = field_text(node, "left") or ""
    names = []
    if target == WHOLE:
        names = value_names(node.child_by_field_name("right"))
    elif match := re.fullmatch(r"(?:module\.)?exports\.([\w$]+)", target):
        names = [match[1]]
    module.exports.update(dict.fromkeys(names, node.start_point[0] + 1))


# The parts of a whole module a script names through the variable holding it; everything, when
# it is used in any other way
def parts_named(root, variable):
    found = set()
    for node in descendants(root):
        if node.type not in ("identifier", "shorthand_property_identifier") or node.text.decode() != variable:
            continue
        parent = node.parent
        if parent.type in ("namespace_import", "variable_declarator", "import_clause") and parent.child_by_field_name("value") != node:
            continue
        if parent.type != "member_expression" or parent.child_by_field_name("object") != node:
            return {EVERYTHING}
        found.add(field_text(parent, "property"))
    return found


# What an import statement uses of its module
def imported_names(node, root):
    names = {name for name, _ in specifiers(node)}
    clause = next((child for child in node.named_children if child.type == "import_clause"), None)
    for child in clause.named_children if clause is not None else []:
        if child.type == "identifier":
            names.add(DEFAULT)
        elif child.type == "namespace_import":
            names |= parts_named(root, child.named_children[0].text.decode())
    return names


# What a require() or import() call uses of its module, by what the result is put in
def loaded_names(node, root):
    holder = node.parent
    if holder.type == "member_expression":
        # import() gives a promise, whose then() is handed the module
        return {EVERYTHING if node.text.startswith(b"import") else field_text(holder, "property")}
    if holder.type == "await_expression":
        holder = holder.parent
        if holder.type == "parenthesized_expression" and holder.parent.type == "member_expression":
            return {field_text(holder.parent, "property")}
    target = holder.child_by_field_name("name") if holder.type == "variable_declarator" else None
    if target is None:
        return {EVERYTHING}
    if target.type == "object_pattern":
        kept = [child for child in target.named_children if child.type != "comment"]
        if any(child.type == "rest_pattern" for child in kept):
            return {EVERYTHING}
        return {field_text(child, "key") or pattern_names(child)[0] for child in kept}
    return parts_named(root, target.text.decode())


# The file names in a script's strings
def files_in_strings(root):
    return {os.path.basename(js_modules.string_text(node)) for node in descendants(root) if node.type == "string"}


# Read what an import, export or loading call takes from another module into a module
def read_use(node, root, module):
    if node.type == "import_statement":
        source = node.child_by_field_name("source")
        # TypeScript's import x = require("y") keeps the name inside its clause
        names = imported_names(node, root) if source is not None else {EVERYTHING}
        source = source or next((found for found in descendants(node) if found.type == "string"), None)
    elif callee_name(node, SCRIPT_LANGUAGES["javascript"]) in js_modules.LOADERS:
        source = js_modules.module_string(node)
        names = loaded_names(node, root) if source is not None else set()
        if source is None:
            module.files_named.update(files_in_strings(root))
    else:
        return
    if source is not None:
        module.uses.update((js_modules.string_text(source), name) for name in names)


# What a script exports and uses, from its syntax tree
def read_module(root):
    module = empty_module()
    readers = {"export_statement": read_export, "assignment_expression": read_assignment}
    for node in descendants(root):
        if node.type in readers:
            readers[node.type](node, module)
        elif node.type in ("import_statement", "call_expression"):
            read_use(node, root, module)
    return module


# What the scripts written in a page use
def read_page(text):
    module = empty_module()
    for script in PAGE_SCRIPT.findall(text):
        found = read_module(get_parser("javascript").parse(script.encode()).root_node)
        module.uses.update(found.uses)
    return module


###########################################################
# Across the repository
###########################################################

# {path: Module} for every script and page in the repository and under the sources
def read_all(settings, sources):
    names = {*sources, *(path for path in repository_files(settings.repo_root) if not path.endswith(MINIFIED))}
    return {path: read_page(text_of(path)) if path.endswith(PAGES) else read_module(syntax_tree(path))
            for path in names if path.endswith(js_modules.EXTENSIONS + PAGES)}


# Marks what is used, following names through the modules that pass them on
class Uses:

    # Ready to mark uses in modules, {path: Module}
    def __init__(self, settings, modules):
        self.aliases = js_modules.Aliases(settings.js_aliases, settings.repo_root)
        self.modules = modules
        self.found = collections.defaultdict(set)

    # The module a name stands for in a file, or None for a package
    def resolve(self, path, name):
        found = (os.path.normpath(candidate) for candidate in self.aliases.candidates(path, name))
        return next((candidate for candidate in found if candidate in self.modules), None)

    # Mark one name of a module used, and what it passes that name on from
    def mark(self, path, name):
        if path is None or name in self.found[path]:
            return
        self.found[path].add(name)
        module = self.modules[path]
        if name == DEFAULT and DEFAULT not in module.exports:
            # Node gives a CommonJS module's whole table as its default
            self.found[path].add(EVERYTHING)
        elif name not in module.exports:
            for source in module.passed_on:
                self.mark(self.resolve(path, source), name)

    # Whether something uses a name a module exports. One that is a single value is used however it is loaded
    def has(self, path, name):
        return bool(self.found[path] if name == WHOLE else self.found[path] & {name, EVERYTHING})


# Each export under design_sources that nothing in the repository imports
def unused_exports(settings):
    sources = [path for path in written_sources(settings.design_sources)
               if path.endswith(js_modules.EXTENSIONS) and not is_test(settings, path)]
    if not sources:
        return []
    modules = read_all(settings, sources)
    uses = Uses(settings, modules)
    entries = {path for path in modules if any(fnmatch.fnmatchcase(settings.relative(path), glob) for glob in settings.js_entries)}
    for path, module in modules.items():
        for source, name in module.uses:
            uses.mark(uses.resolve(path, source), name)
    named = set().union(*(module.files_named for module in modules.values()))
    for path in entries.union(path for path in modules if os.path.basename(path) in named):
        uses.mark(path, EVERYTHING)
    return ["%s:%d: nothing imports %s" % (settings.relative(path), line, name)
            for path in sources for name, line in modules[path].exports.items()
            if not uses.has(path, name) and not is_called_elsewhere(settings, name)]
