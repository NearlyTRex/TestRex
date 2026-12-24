# Imports
import ast
import fnmatch
import importlib.metadata
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib

# Local imports
from pytest_testrex import js_modules, tools
from pytest_testrex.dependencies import search_directories
from pytest_testrex.discovery import parsed
from pytest_testrex.standards import dotted_name, imported_names
from pytest_testrex.statement_coverage import find_sources, read_source

###########################################################
# Packages
#
# What the repository depends on that others publish. The code under
# dependency_sources may import only what is declared, and what is declared
# must be used; and when there is an approved_dependencies list, only what a
# person put on it may be declared. An invented package name fails before
# anything installs it, which matters since someone may have registered it.
###########################################################

NODE_MODULES = frozenset("""
    assert async_hooks buffer child_process cluster console constants crypto dgram diagnostics_channel dns domain events fs
    http http2 https inspector module net os path perf_hooks process punycode querystring readline repl stream
    string_decoder sys timers tls trace_events tty url util v8 vm wasi worker_threads zlib
    """.split())
PACKAGE_JSON = "package.json"

# deptry's code for a package declared and never imported
UNUSED = "DEP002"
NODE_TABLES = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")

# Directories that hold other people's files, or built ones
SKIPPED = frozenset({"node_modules", "venv", "site-packages", "build", "dist", "__pycache__"})
REQUIREMENTS = re.compile(r"^requirements[\w.-]*\.(in|txt)$")
NAME = re.compile(r"[A-Za-z0-9](?:[\w.-]*[A-Za-z0-9])?")


# The extras that hold tools for working on the package, whose use its code doesn't show
DEVELOPMENT = ("dev", "test", "tests", "lint", "docs")


# The repository's pyproject.toml, as a table
def project_table(settings):
    return tomllib.loads(read_source(os.path.join(settings.repo_root, "pyproject.toml")))


# The options deptry needs here, which add to the repository's [tool.deptry]
def deptry_options(settings):
    table = project_table(settings)
    configured = table.get("tool", {}).get("deptry", {})
    options = [option for name in first_party(settings, configured) for option in ("--known-first-party", name)]
    extras = [name for name in table.get("project", {}).get("optional-dependencies", {}) if name in DEVELOPMENT]
    if extras and "optional_dependencies_dev_groups" not in configured:
        options += ["--optional-dependencies-dev-groups", ",".join(extras)]
    return options


# The modules the repository itself has, which deptry would look for among the installed packages:
# those a source may import, and those [tool.deptry] names
def first_party(settings, configured):
    found = {os.path.splitext(name)[0] for directory in search_directories(settings.dependency_sources, settings.repo_root)
             for name in os.listdir(directory) if name.endswith(".py") or os.path.isdir(os.path.join(directory, name))}
    return sorted(found.union(configured.get("known_first_party", [])))


# The literal text an expression starts with, "" when it is computed
def leading_text(node):
    while isinstance(node, ast.BinOp):
        node = node.left
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""


# The modules a tree loads by name when they are first used, which deptry reads only at the top level
def loaded_by_name(tree):
    names = imported_names(tree)
    return {leading_text(call.args[0]).partition(".")[0] for call in ast.walk(tree)
            if isinstance(call, ast.Call) and call.args and dotted_name(call.func, names) == "importlib.import_module"} - {""}


# The packages whose modules the sources load by name, as requirement_name writes them
def packages_loaded(settings):
    providers = importlib.metadata.packages_distributions()
    return {requirement_name(package) for path in find_sources(settings.dependency_sources, (".py",))
            for module in loaded_by_name(parsed(path)) for package in providers.get(module, []) + [module]}


# What deptry finds in the Python there: a package imported but not declared, declared but not
# imported, or declared only for development. The repository's [tool.deptry] is read as usual
def python_problems(settings):
    if not find_sources(settings.dependency_sources, (".py",)):
        return []
    tools.find_tool("deptry", "deps")
    with tempfile.TemporaryDirectory() as directory:
        output = os.path.join(directory, "deptry.json")
        # Through this Python, whose installed packages say which modules each one provides
        finished = subprocess.run(
            [sys.executable, "-m", "deptry", *map(settings.relative, settings.dependency_sources), "--json-output", output,
             *deptry_options(settings)],
            cwd = settings.repo_root, capture_output = True, text = True, check = False)
        text = read_source(output) if os.path.isfile(output) else ""
    loaded = packages_loaded(settings)
    return [deptry_problem(found) for found in tools.read_report("deptry", text, finished)
            if found["error"]["code"] != UNUSED or requirement_name(found["module"]) not in loaded]


# One of deptry's findings, as "path:line: what (code)"
def deptry_problem(found):
    place, error = found["location"], found["error"]
    where = "%s:%d" % (os.path.normpath(place["file"]), place["line"]) if place["line"] else os.path.normpath(place["file"])
    return "%s: %s (%s)" % (where, error["message"], error["code"])


# The package a module name comes from, or None for one of Node's own, a URL or a subpath import
def node_package(name):
    if ":" in name or name.startswith("#"):
        return None
    parts = name.split("/")
    package = "/".join(parts[:2]) if name.startswith("@") else parts[0]
    return None if package in NODE_MODULES else package


# The packages in the nearest package.json that has the script, its own name among them
def declared_for(path, repo_root):
    directory = os.path.dirname(path)
    while not os.path.isfile(os.path.join(directory, PACKAGE_JSON)):
        if directory in (repo_root, os.path.dirname(directory)):
            return frozenset()
        directory = os.path.dirname(directory)
    table = json.loads(read_source(os.path.join(directory, PACKAGE_JSON)))
    return frozenset([table.get("name")]).union(*(table.get(name, {}) for name in NODE_TABLES))


# Each package a script imports that its package.json doesn't declare
def script_problems(settings):
    aliases = js_modules.Aliases(settings.js_aliases, settings.repo_root)
    found = []
    for path in find_sources(settings.dependency_sources, js_modules.EXTENSIONS):
        declared = declared_for(path, settings.repo_root)
        for name, line in js_modules.imported_modules(path, read_source(path)):
            local = name.startswith(("./", "../", "/")) or name in (".", "..") or any(map(os.path.isfile, aliases.candidates(path, name)))
            package = None if local else node_package(name)
            if package and package not in declared:
                found.append("%s:%d: '%s' imported but not in %s" % (settings.relative(path), line, package, PACKAGE_JSON))
    return found


# Every package used without being declared, or declared without being used
def undeclared(settings):
    return sorted(set(python_problems(settings) + script_problems(settings)))


# The name in one requirement, or all of it when it is a bare URL
def requirement_name(text):
    text = text.strip()
    name = NAME.match(text)
    if name is None or "://" in text.partition("@")[0]:
        return text
    return re.sub(r"[-_.]+", "-", name.group()).lower()


# The names in a requirements file. A lock's are someone else's choices, but for those named by a lock's source
def requirements_names(text):
    if "--hash=" in text:
        return []
    lines = [line.partition(" #")[0].strip() for line in text.splitlines()]
    return [requirement_name(line) for line in lines if line and not line.startswith(("#", "-", "."))]


# The names a pyproject.toml asks for, to run, to build and to develop
def pyproject_names(text):
    table = tomllib.loads(text)
    project = table.get("project", {})
    groups = [project.get("dependencies", []), table.get("build-system", {}).get("requires", []),
              *project.get("optional-dependencies", {}).values(), *table.get("dependency-groups", {}).values()]
    # A group may include another by a table instead of naming a package
    return [requirement_name(entry) for group in groups for entry in group if isinstance(entry, str)]


# The names in a file that declares packages, or none for any other file
def declared_names(name, path):
    if name == "pyproject.toml":
        return pyproject_names(read_source(path))
    if name == PACKAGE_JSON:
        table = json.loads(read_source(path))
        return [package for key in NODE_TABLES for package in table.get(key, {})]
    return requirements_names(read_source(path)) if REQUIREMENTS.match(name) else []


# (path, package) for each package any file in the repository declares
def declarations(settings):
    found = []
    for directory, folders, names in os.walk(settings.repo_root):
        folders[:] = sorted(name for name in folders if name not in SKIPPED and not name.startswith(".")
                            and os.path.join(directory, name) not in settings.ignored_dirs)
        found += [(settings.relative(path), package) for name in sorted(names) for path in [os.path.join(directory, name)]
                  for package in declared_names(name, path)]
    return found


# Every package declared that approved_dependencies doesn't name
def unapproved(settings):
    return sorted({"%s: %s is not in approved_dependencies" % (path, package) for path, package in declarations(settings)
                   if not any(fnmatch.fnmatchcase(package, pattern) for pattern in settings.approved_dependencies)})
