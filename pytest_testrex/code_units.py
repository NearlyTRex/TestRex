# Imports
import ast
import functools
import os
import typing

# Local imports
from pytest_testrex import js_modules
from pytest_testrex.dependencies import C_EXTENSIONS, EXTENSIONS
from pytest_testrex.discovery import FUNCTION_DEFS, definition_name, descendants, function_declarator, parsed
from pytest_testrex.parsers import get_parser
from pytest_testrex.standards import nesting_depth
from pytest_testrex.statement_coverage import find_sources, read_source

###########################################################
# Functions and classes
#
# How large and how branchy each function is, and how many methods each class
# has, measured the same way in Python, JavaScript, TypeScript, Lua, C and C++.
# A function inside another is measured by itself: its branches are not the
# outer one's, though its lines are.
#
# Complexity is one, and one more for each branch, loop, handler and and/or. A
# switch or match counts once however many cases it has: a flat one is long
# but not hard to follow.
###########################################################

PYTHON_BRANCHES = (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.Match)

# The node types that nest a level, and those that branch without nesting, in every other grammar
NESTING = frozenset({
    "if_statement", "for_statement", "for_range_loop", "for_in_statement", "while_statement", "do_statement",
    "repeat_statement", "switch_statement", "try_statement"})
BRANCHES = NESTING - {"try_statement"} | {
    "elseif_statement", "catch_clause", "conditional_expression", "ternary_expression"}
OPERATORS = frozenset({"&&", "||", "??", "and", "or"})
FUNCTIONS = frozenset({
    "function_definition", "lambda_expression", "function_declaration", "function_expression", "arrow_function",
    "method_definition", "generator_function", "generator_function_declaration"})
CLASSES = frozenset({"class_specifier", "struct_specifier", "class_declaration", "class", "abstract_class_declaration"})

# The ending of a script squeezed for the browser
MINIFIED = ".min.js"

# What gives a function without a name of its own one: the variable, property or key it is put in
NAMING_FIELDS = {"variable_declarator": "name", "pair": "key", "assignment_expression": "left", "init_declarator": "declarator"}


# One function: where it starts, its size, and how much it takes to follow and to call
class Function(typing.NamedTuple):
    name: str
    line: int
    lines: int
    complexity: int
    nesting: int
    parameters: int


# One class, and how many methods it declares
class Class(typing.NamedTuple):
    name: str
    line: int
    methods: int


# The files under some sources that a person wrote, so none that was minified
def written_sources(sources):
    return [path for path in find_sources(sources, EXTENSIONS) if not path.endswith(MINIFIED)]


# The grammar that reads a file which isn't Python
def grammar_of(path):
    extension = os.path.splitext(path)[1]
    if extension in C_EXTENSIONS:
        return "cpp"
    return "lua" if extension == ".lua" else js_modules.GRAMMARS.get(extension, "javascript")


# The syntax tree of a file which isn't Python, parsed once. Code the grammar can't read,
# such as a macro standing for syntax, spoils only the nodes around it
@functools.lru_cache(maxsize = None)
def syntax_tree(path):
    return get_parser(grammar_of(path)).parse(read_source(path).encode()).root_node


# The nodes in a Python function that are its own, not those of one inside it
def own_nodes(function):
    pending = list(ast.iter_child_nodes(function))
    while pending:
        node = pending.pop()
        yield node
        if not isinstance(node, FUNCTION_DEFS + (ast.Lambda, ast.ClassDef)):
            pending.extend(ast.iter_child_nodes(node))


# How many arguments a Python function takes, but for a method's self or cls
def python_parameters(function):
    taken = function.args
    names = [argument.arg for argument in taken.posonlyargs + taken.args]
    rest = len(taken.kwonlyargs) + sum(argument is not None for argument in (taken.vararg, taken.kwarg))
    return len(names[1:] if names[:1] in (["self"], ["cls"]) else names) + rest


# One more than the branches in a Python function, each and/or counting as one
def python_complexity(function):
    return 1 + sum(
        len(node.values) - 1 if isinstance(node, ast.BoolOp) else isinstance(node, PYTHON_BRANCHES)
        for node in own_nodes(function))


# The functions and classes of a Python file
def python_units(path):
    functions, classes = [], []
    for node in ast.walk(parsed(path)):
        if isinstance(node, FUNCTION_DEFS):
            functions.append(Function(
                node.name, node.lineno, (node.end_lineno or node.lineno) - node.lineno + 1, python_complexity(node),
                nesting_depth(node), python_parameters(node)))
        elif isinstance(node, ast.ClassDef):
            classes.append(Class(node.name, node.lineno, sum(isinstance(child, FUNCTION_DEFS) for child in node.body)))
    return functions, classes


# The text of a node's field, or None when it has none
def field_text(node, field):
    found = node.child_by_field_name(field)
    return found.text.decode() if found is not None else None


# A function's name as written, else that of what it is put in
def function_name(node):
    if node.type == "function_definition" and node.child_by_field_name("declarator") is not None:
        return definition_name(node) or "anonymous"
    parent = node.parent
    # Lua puts a function in a variable through a list of values
    if parent.type == "expression_list" and parent.parent.type == "assignment_statement":
        return parent.parent.named_children[0].text.decode()
    return field_text(node, "name") or field_text(parent, NAMING_FIELDS.get(parent.type, "name")) or "anonymous"


# How many parameters a function is written with
def parameter_count(node):
    holder = node
    if node.type != "lambda_expression" and node.child_by_field_name("declarator") is not None:
        holder = function_declarator(node)
    elif node.type == "lambda_expression":
        holder = node.child_by_field_name("declarator")
    listed = holder.child_by_field_name("parameters") if holder is not None else None
    if listed is None:
        # JavaScript's x => x names its one parameter without a list
        return int(node.child_by_field_name("parameter") is not None)
    return sum(child.type != "comment" and child.text != b"void" for child in listed.named_children)


# (complexity, nesting) of a function, leaving out the functions inside it. An else-if is
# an if inside an else, and no deeper than the first
def branching(function):
    complexity, deepest = 1, 0
    pending = [(child, 0) for child in function.children]
    while pending:
        node, depth = pending.pop()
        if node.type in FUNCTIONS:
            continue
        complexity += node.type in BRANCHES or node.type in OPERATORS and node.parent.type == "binary_expression"
        depth += node.type in NESTING and node.parent.type != "else_clause"
        deepest = max(deepest, depth)
        pending.extend((child, depth) for child in node.children)
    return complexity, deepest


# How many methods a class body declares, defined there or not
def method_count(body):
    found = 0
    for member in body.named_children:
        inner = member.named_children[-1] if member.type == "template_declaration" else member
        declarator = function_declarator(inner) if inner.child_by_field_name("declarator") is not None else None
        # A field that holds a function pointer wraps its name in parentheses
        found += inner.type == "method_definition" or (
            declarator is not None and declarator.child_by_field_name("declarator").type != "parenthesized_declarator")
    return found


# The functions and classes of a file in any other language
def script_units(path):
    functions, classes = [], []
    for node in descendants(syntax_tree(path)):
        line = node.start_point[0] + 1
        body = node.child_by_field_name("body")
        if body is None:
            continue
        if node.type in FUNCTIONS:
            functions.append(Function(
                function_name(node), line, node.end_point[0] + 2 - line, *branching(node), parameter_count(node)))
        elif node.type in CLASSES:
            classes.append(Class(field_text(node, "name") or "anonymous", line, method_count(body)))
    return functions, classes


# (functions, classes) of a file, read once for every rule
@functools.lru_cache(maxsize = None)
def units(path):
    return python_units(path) if path.endswith(".py") else script_units(path)
