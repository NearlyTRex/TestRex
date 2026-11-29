# Imports
import ast
import dataclasses
import fnmatch
import functools
import os

# Local imports
from pytest_testrex import parsers

###########################################################
# The suites under test
#
# The meta suite reads every file under the suites and holds it to one
# standard. It only parses; nothing here imports a test.
###########################################################

FUNCTION_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)

# Directories no suite file is looked for in
SKIPPED_DIRS = {"__pycache__", "node_modules"}


# Whether path is one of the ignored directories or inside one
def is_ignored(path, ignored_dirs):
    return any(path == directory or path.startswith(directory + os.sep) for directory in ignored_dirs)


# Every test_*.py under the suites, or with test_modules_only off every .py
def discover_python_files(suite_dirs, test_modules_only, ignored_dirs = ()):
    found = []
    for suite_dir in suite_dirs:
        for root, dirs, files in os.walk(suite_dir):
            dirs[:] = [name for name in dirs if name != "__pycache__" and not is_ignored(os.path.join(root, name), ignored_dirs)]
            for name in files:
                if name.endswith(".py") and (not test_modules_only or name.startswith("test_")):
                    found.append(os.path.join(root, name))
    return sorted(found)


# The syntax tree of a file, parsed once and reused by every rule
@functools.lru_cache(maxsize = None)
def parsed(path):
    with open(path, "r", encoding = "utf-8") as handle:
        return ast.parse(handle.read())


# A function pytest collects as a test
def is_test_function(node):
    return isinstance(node, FUNCTION_DEFS) and node.name.startswith("test_")


# A class pytest collects tests from
def is_test_class(node):
    return isinstance(node, ast.ClassDef) and node.name.startswith("Test")


# Every test pytest would collect from this module's own definitions: module
# level, or a method of a Test class
def collected_tests(tree):
    found = [node for node in tree.body if is_test_function(node)]
    for node in tree.body:
        if is_test_class(node):
            found.extend(member for member in node.body if is_test_function(member))
    return found


# Whether a module defines tests, including a Test class that only inherits them
def defines_tests(tree):
    return any(is_test_function(node) or is_test_class(node) for node in tree.body)


# Every parameter a function names, positional or keyword
def parameter_names(function):
    arguments = function.args
    return [argument.arg for argument in arguments.posonlyargs + arguments.args + arguments.kwonlyargs]


# Whether a function is decorated as a pytest fixture
def is_fixture(function):
    return any("fixture" in ast.unparse(decorator) for decorator in function.decorator_list)

###########################################################
# Checks
#
# What makes a test fail when its expectation is not met: an assert, a mock's
# or recorder's assert_*, pytest.fail, a pytest.raises / warns block, or a
# call to a helper that itself makes checks. Helpers are often imported by
# name from a *_helpers.py beside the test, so those are followed too.
###########################################################

# A with pytest.raises(...) or pytest.warns(...) block, which fails when nothing is raised
def is_raises_block(node):
    return isinstance(node, ast.With) and any(
        any(word in ast.unparse(item.context_expr) for word in ("raises", "warns"))
        for item in node.items)


# A call that fails the test when its expectation is unmet: assert*, pytest.fail or a known checker
def is_check_call(node, checkers = frozenset()):
    if not isinstance(node, ast.Call):
        return False
    name = ast.unparse(node.func)
    last = name.rsplit(".", maxsplit = 1)[-1]
    return last.startswith("assert") or name.endswith("pytest.fail") or last in checkers


# Checks reachable in statements without entering a node of a type in stop_at.
# A try/finally with no handler runs its body straight through, so it is not a branch.
def checks_in(statements, stop_at = (), checkers = frozenset()):
    found = []

    def visit(node):
        if isinstance(node, stop_at) and not (isinstance(node, ast.Try) and not node.handlers):
            return
        if isinstance(node, ast.Assert) or is_check_call(node, checkers) or is_raises_block(node):
            found.append(node)
        for child in ast.iter_child_nodes(node):
            visit(child)
    for statement in statements:
        visit(statement)
    return found


# Where a module imported by name from path lives: beside it, in a directory
# above it within tests_dir, or at the top of tests_dir
def find_helper_module(path, module_name, tests_dir):
    directory = os.path.dirname(path)
    while True:
        candidate = os.path.join(directory, module_name.replace(".", os.sep) + ".py")
        if os.path.isfile(candidate):
            return candidate
        if directory == tests_dir or not directory.startswith(tests_dir):
            return None
        directory = os.path.dirname(directory)


# Names of the functions defined in tree that make checks, directly or through
# another such function, given the checker names it can already see
def local_checkers(tree, known = frozenset()):
    functions = [node for node in ast.walk(tree) if isinstance(node, FUNCTION_DEFS) and not node.name.startswith("test_")]
    checkers = set()
    while True:
        visible = frozenset(known | checkers)
        found = {function.name for function in functions if checks_in(function.body, (), visible)}
        if found <= checkers:
            return frozenset(checkers)
        checkers |= found


# Every name a call in path can use to reach a checking helper
@functools.lru_cache(maxsize = None)
def checker_names(path, tests_dir, seen = frozenset()):
    tree = parsed(path)
    imported = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module and not node.level:
            helper = find_helper_module(path, node.module, tests_dir)
            if helper and helper not in seen:
                theirs = checker_names(helper, tests_dir, seen | {path})
                imported.update(alias.asname or alias.name for alias in node.names if alias.name in theirs)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                helper = find_helper_module(path, alias.name, tests_dir)
                if helper and helper not in seen:
                    imported.update(checker_names(helper, tests_dir, seen | {path}))
    return local_checkers(tree, frozenset(imported)) | frozenset(imported)

###########################################################
# Standalone JavaScript, Lua and C++ tests
#
# A *.test.js file runs under node --test and a *_spec.lua under busted, each
# collected as one pytest item. A GoogleTest file, *.test.cpp or *_test.cpp,
# is compiled and run by the repository's build, so it is read and never run
# here. The rules read them with tree-sitter: a test is a test(...) or it(...)
# call, or a TEST(Suite, Name) { ... } definition, and it checks something
# when it calls assert, assert.x, t.assert.x or expect, an EXPECT_ or ASSERT_
# macro, FAIL or ADD_FAILURE, or a function in the file that does.
###########################################################

# What running and reading one language's test files takes
@dataclasses.dataclass(frozen = True)
class ScriptLanguage:
    # The program and arguments that run one test file; empty for a language
    # the repository's build runs
    runner: tuple
    # Extensions of the sources its tests mirror and its linter reads
    extensions: tuple
    # Callees that define a test, and the suffix of one that defines a subtest
    test_callees: frozenset
    subtest_suffix: str
    # The grammar's names for a call, its callee field and a function literal
    call_type: str
    callee_field: str
    function_types: frozenset
    # Macros whose definition is a test, as GoogleTest's TEST(Suite, Name) { ... }
    test_macros: frozenset = frozenset()
    # Prefixes and names of the callees that check something; without them, the
    # assert and expect names of JavaScript and Lua
    check_prefixes: tuple = ()
    check_names: frozenset = frozenset()


SCRIPT_LANGUAGES = {
    "javascript": ScriptLanguage(
        runner = ("node", "--test", "--test-reporter=tap"),
        extensions = (".js", ".mjs", ".cjs"),
        test_callees = frozenset(
            name + modifier for name in ("test", "it") for modifier in ("", ".only", ".skip", ".todo")),
        subtest_suffix = ".test",
        call_type = "call_expression",
        callee_field = "function",
        function_types = frozenset({"arrow_function", "function_expression", "function", "generator_function"})),
    "lua": ScriptLanguage(
        runner = ("busted", "--output=TAP"),
        extensions = (".lua",),
        test_callees = frozenset({"it", "test", "spec"}),
        subtest_suffix = "",
        call_type = "function_call",
        callee_field = "name",
        function_types = frozenset({"function_definition"})),
    "cpp": ScriptLanguage(
        runner = (),
        extensions = (".cpp", ".cc", ".cxx", ".h", ".hpp"),
        test_callees = frozenset(),
        subtest_suffix = "",
        call_type = "call_expression",
        callee_field = "function",
        function_types = frozenset({"lambda_expression"}),
        test_macros = frozenset({"TEST", "TEST_F", "TEST_P", "TYPED_TEST", "TYPED_TEST_P"}),
        check_prefixes = ("EXPECT_", "ASSERT_"),
        check_names = frozenset({"FAIL", "ADD_FAILURE", "ADD_FAILURE_AT", "GTEST_FAIL", "GTEST_FAIL_AT"})),
}

# The grammars' names for a declared function, for a name bound to a value, and
# for the declarators C++ wraps a function's name in
DECLARATION_TYPES = ("function_declaration",)
BINDING_TYPES = ("variable_declarator", "assignment_statement", "init_declarator")
CPP_DEFINITION = "function_definition"
CPP_FUNCTION_DECLARATOR = "function_declarator"


# The language whose test file patterns a file name matches, or None
def script_language(name, patterns_by_language):
    return next((language for language, patterns in patterns_by_language.items()
                 if any(fnmatch.fnmatch(name, pattern) for pattern in patterns)), None)


# Every standalone test file under the suites, sorted
def discover_script_tests(suite_dirs, patterns_by_language, ignored_dirs = ()):
    found = []
    for suite_dir in suite_dirs:
        for root, dirs, files in os.walk(suite_dir):
            dirs[:] = [name for name in dirs if name not in SKIPPED_DIRS and not is_ignored(os.path.join(root, name), ignored_dirs)]
            found.extend(os.path.join(root, name) for name in files if script_language(name, patterns_by_language))
    return sorted(found)


# The syntax tree of a standalone test file, parsed once; ParserMissing when
# the language's grammar is not installed
@functools.lru_cache(maxsize = None)
def parsed_script(path, language):
    with open(path, "r", encoding = "utf-8") as handle:
        return parsers.parse(language, handle.read())


# Every node under root, depth first
def descendants(root):
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))


# A call's callee as dotted text, with Lua's obj:method as obj.method
def callee_name(call, syntax):
    return "".join(call.child_by_field_name(syntax.callee_field).text.decode().split()).replace(":", ".")


# Every call under root
def calls_in(root, syntax):
    return [node for node in descendants(root) if node.type == syntax.call_type]


# Whether a callee name is an assertion: one of the language's check names or
# prefixes, or else assert, assert.x, t.assert.x or expect
def is_assertion_name(name, syntax):
    if syntax.check_prefixes:
        return name.startswith(syntax.check_prefixes) or name in syntax.check_names
    parts = name.split(".")
    return parts[0] == "expect" or any(part.startswith("assert") for part in parts)


# Whether a call defines a test
def is_test_call(call, syntax):
    name = callee_name(call, syntax)
    return name in syntax.test_callees or bool(syntax.subtest_suffix) and name.endswith(syntax.subtest_suffix)


# The function declarator of a C++ definition, under any pointer or reference
# declarators; a reference declarator holds its declarator without naming the field
def function_declarator(definition):
    node = definition.child_by_field_name("declarator")
    while node is not None and node.type != CPP_FUNCTION_DECLARATOR:
        inner = node.child_by_field_name("declarator")
        node = inner if inner is not None else next(iter(node.named_children[-1:]), None)
    return node


# The name a C++ definition gives its function, the last part of a qualified one, or None
def definition_name(definition):
    declarator = function_declarator(definition)
    if declarator is None:
        return None
    return declarator.child_by_field_name("declarator").text.decode().replace(":", ".").split(".")[-1]


# (name, function) when a node declares a function or binds one to a name, else None
def named_function(node, syntax):
    if node.type in DECLARATION_TYPES:
        return node.child_by_field_name("name").text.decode().replace(":", "."), node
    if node.type == CPP_DEFINITION:
        name = definition_name(node)
        return None if name is None or name in syntax.test_macros else (name, node)
    if node.type not in BINDING_TYPES:
        return None
    # Lua's a, b = f, g gives its first name and value
    name = node.child_by_field_name("name") or node.child_by_field_name("declarator")
    value = node.child_by_field_name("value")
    if name is None or value is None or value.type not in syntax.function_types:
        return None
    return name.text.decode(), value


# (name, function) for each function the file declares or binds to a name
def script_functions(root, syntax):
    return [found for found in (named_function(node, syntax) for node in descendants(root)) if found is not None]


# Whether a function or callback makes a check, directly or through a checker
def makes_check(function, syntax, checkers):
    return any(is_assertion_name(name, syntax) or name in checkers
               for name in (callee_name(call, syntax) for call in calls_in(function, syntax)))


# Names of the functions in the file that make checks, directly or through one another
def script_checkers(root, syntax):
    functions = script_functions(root, syntax)
    checkers = set()
    while True:
        found = {name for name, function in functions if makes_check(function, syntax, checkers)}
        if found <= checkers:
            return frozenset(checkers)
        checkers |= found


# (label, body) for each test macro definition: Suite.Name and the line
def macro_tests(root, syntax):
    found = []
    for node in descendants(root):
        declarator = function_declarator(node) if node.type == CPP_DEFINITION else None
        if declarator is None or declarator.child_by_field_name("declarator").text.decode() not in syntax.test_macros:
            continue
        names = [child.text.decode() for child in declarator.child_by_field_name("parameters").named_children]
        found.append(("%s (line %d)" % (".".join(names), node.start_point[0] + 1), node.child_by_field_name("body")))
    return found


# (label, callback or None) for each test call: the name as written and the
# line; for a language whose tests are macro definitions, each definition
def script_tests(root, syntax):
    if syntax.test_macros:
        return macro_tests(root, syntax)
    found = []
    for call in calls_in(root, syntax):
        if is_test_call(call, syntax):
            arguments = call.child_by_field_name("arguments").named_children
            callbacks = [node for node in arguments if node.type in syntax.function_types]
            name = arguments[0].text.decode() if arguments and arguments[0] not in callbacks else "<unnamed>"
            found.append(("%s (line %d)" % (name, call.start_point[0] + 1), callbacks[-1] if callbacks else None))
    return found
