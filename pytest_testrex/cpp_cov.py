"""C and C++ coverage for pytest suites, read from an lcov tracefile the build wrote.

A compiled test runs in the repository's build, not under pytest, so this plugin
measures nothing itself: the build runs its instrumented tests and exports their
coverage as an lcov tracefile, such as llvm-cov export -format=lcov or lcov
--capture writes, and when the session ends that tracefile is measured against
the sources named by --cpp-cov-source.

A line, and a function, counts as run when the tracefile gives it a count above
zero. Functions that start on the same line count as one, run when any of them
ran: llvm-cov lists each instantiation of a template as a function of its own. With --cpp-cov-branch each arm of each branch counts too. An
implementation file under the sources that the tracefile does not hold, and
that defines a function, was built into no test program, and is an error
rather than a file at 0%. One that defines none, holding only declarations,
constants or macros whose bodies live in a header, has no code of its own for
the tracefile to hold. Sources are read with tree-sitter-cpp, which the cpp
extra installs: pip install "pytest-testrex[cpp]".

Enable with --cpp-cov-lcov and at least one of:
    --cpp-cov-lcov PATH     the tracefile, relative to rootdir; repeatable, the
                            counts of several adding up
    --cpp-cov-source PATH   source file or directory (searched for C and C++
                            sources and headers); repeatable; relative to rootdir
    --cpp-cov-report        print the report (sources default to rootdir)
    --cpp-cov-fail-under N  fail the run below N percent (implies the report)

Narrow or change what is measured with:
    --cpp-cov-exclude GLOB  leave out sources whose path (relative to rootdir)
                            matches, e.g. platform adapters; repeatable
    --cpp-cov-branch        also count each arm of each branch
"""

import os

import pytest

from pytest_testrex import parsers, statement_coverage
from pytest_testrex.discovery import descendants
from pytest_testrex.statement_coverage import describe_statement, is_excluded, is_worker

PREFIX = "cpp-cov"
TITLE = "C++ coverage"

# Files a build compiles, which a tracefile must hold, and the headers it holds when code in them ran
IMPLEMENTATION_EXTENSIONS = (".c", ".cc", ".cpp", ".cxx")
HEADER_EXTENSIONS = (".h", ".hh", ".hpp", ".hxx", ".inl")

# The syntax that puts code of its own in a source
CODE_NODES = {"function_definition", "lambda_expression"}

# A tracefile holds a line for every line of every source it covers, so a whole engine's runs past
# the size of any one source; past this it is not one a build wrote
MAX_TRACEFILE_BYTES = 256 * 1024 * 1024


class TracefileError(statement_coverage.SourceError):
    """A tracefile that can't be read, or a source it should hold and doesn't."""


###########################################################
# Tracefiles
###########################################################


def empty_record():
    """The counts of one source: {line: count}, {name: (line, count)} and {arm: taken}."""
    return {"lines": {}, "functions": {}, "branches": {}}


def function_line(value):
    """(line, name) from an FN record, which may carry the function's last line as well."""
    parts = value.split(",", 2)
    if len(parts) == 3 and parts[1].isdigit():
        return int(parts[0]), parts[2]
    line, name = value.split(",", 1)
    return int(line), name


def add_line(record, value):
    """A DA entry: a line and its count, with an optional checksum after."""
    line, count = value.split(",")[:2]
    record["lines"][int(line)] = record["lines"].get(int(line), 0) + int(count)


def add_function(record, value):
    """An FN entry: where a function starts."""
    line, name = function_line(value)
    record["functions"].setdefault(name, [line, 0])[0] = line


def add_function_count(record, value):
    """An FNDA entry: how often a function was called."""
    count, name = value.split(",", 1)
    record["functions"].setdefault(name, [0, 0])[1] += int(count)


def add_branch(record, value):
    """A BRDA entry: one arm of a branch, and whether it was taken; "-" means its line never ran."""
    line, block, branch, taken = value.split(",")
    arm = (int(line), block, branch)
    record["branches"][arm] = record["branches"].get(arm, False) or taken not in ("-", "0")


# The tracefile entries that carry counts; the rest (TN, LF, LH, FNF, ...) only summarise them
ENTRIES = {"DA": add_line, "FN": add_function, "FNDA": add_function_count, "BRDA": add_branch}


def add_entry(records, record, root, number, raw):
    """Add one tracefile line to the records; the record later lines add to, or None outside one."""
    kind, _, value = raw.strip().partition(":")
    if kind == "SF":
        return records.setdefault(os.path.realpath(os.path.join(root, value)), empty_record())
    if kind == "end_of_record":
        return None
    if record is not None and kind in ENTRIES:
        try:
            ENTRIES[kind](record, value)
        except ValueError as error:
            raise TracefileError(f"line {number} is not a valid {kind} entry: {raw!r}") from error
    return record


def parse_tracefile(text, root, records=None):
    """{real path: record} from a tracefile's text, adding to records; relative paths are under root."""
    records = {} if records is None else records
    record = None
    for number, raw in enumerate(text.splitlines(), 1):
        record = add_entry(records, record, root, number, raw)
    return records


def read_tracefiles(paths, root):
    """{real path: record} from every tracefile, each relative to root."""
    records = {}
    for path in paths:
        full = os.path.join(root, path)
        try:
            text = statement_coverage.read_source(full, TracefileError, MAX_TRACEFILE_BYTES, "a tracefile")
        except OSError as error:
            raise TracefileError(f"{path}: cannot read the tracefile ({error.strerror})") from error
        try:
            parse_tracefile(text, root, records)
        except TracefileError as error:
            raise TracefileError(f"{path}: {error}") from error
    return records

###########################################################
# Measuring
###########################################################


def source_lines(path):
    """The lines of a source, for the report; none for one that can't be read."""
    try:
        return statement_coverage.read_source(path).split("\n")
    except OSError:
        return []


def describe_line(lines, line, prefix=""):
    """A source line for the report, or its number when the source is gone."""
    if 0 < line <= len(lines):
        return prefix + describe_statement(lines, (line, line))
    return f"{prefix}line {line}"


def function_lines(record):
    """{line: called} for the functions a record names, counting those that start on one line once:
    llvm-cov lists each instantiation of a template apart, at its definition's line."""
    called = {}
    for line, count in record["functions"].values():
        called[line] = called.get(line, False) or count > 0
    return called


def measure_record(record, lines, branch=False):
    """Lines, functions and, with branch, branch arms run and missed in one source's record."""
    functions = function_lines(record)
    missed = [(line, describe_line(lines, line)) for line, count in record["lines"].items() if count == 0]
    missed += [(line, describe_line(lines, line, "never called: ")) for line, called in functions.items() if not called]
    total = len(record["lines"]) + len(functions)
    if branch:
        total += len(record["branches"])
        missed += [(line, describe_line(lines, line, f"branch {block}.{arm} not taken: "))
                   for (line, block, arm), taken in record["branches"].items() if not taken]
    missed.sort(key=lambda item: item[0])
    return {"statements": total, "covered": total - len(missed), "missed": [(line, line) for line, _ in missed],
            "missed_source": [text for _, text in missed]}


def holds_code(path):
    """Whether a source defines a function or a lambda, and so has code a test must run.

    tree-sitter recovers from what it can't parse, as a macro the preprocessor would expand."""
    tree = parsers.get_parser("cpp").parse(statement_coverage.read_source(path, TracefileError).encode())
    return any(node.type in CODE_NODES for node in descendants(tree.root_node))


def measure(root, sources, branch=False, exclude=(), tracefiles=()):
    """Measure every source under sources, bar those matching an exclude glob, against the
    tracefiles; keys are paths relative to root. An implementation file with code of its
    own that the tracefiles don't hold is an error."""
    records = read_tracefiles(tracefiles, root)
    results = {}
    for source in statement_coverage.find_sources(sources, IMPLEMENTATION_EXTENSIONS + HEADER_EXTENSIONS):
        name = os.path.relpath(source, root)
        if is_excluded(name, exclude):
            continue
        record = records.get(os.path.realpath(source))
        if record is None:
            if source.endswith(IMPLEMENTATION_EXTENSIONS) and holds_code(source):
                raise TracefileError(f"{name}: not in the tracefile, so no test program was built from it")
            continue
        results[name] = measure_record(record, source_lines(source), branch)
    return results

###########################################################
# Plugin
###########################################################


def pytest_addoption(parser):
    statement_coverage.add_options(
        parser, PREFIX, TITLE,
        "C or C++ source file or directory to measure, relative to rootdir (repeatable)",
        "also count each arm of each branch")
    parser.getgroup(TITLE).addoption(
        f"--{PREFIX}-lcov", action="append", default=[], metavar="PATH",
        help="the lcov tracefile the build wrote, relative to rootdir (repeatable)")


def pytest_configure(config):
    config.cpp_cov_tracefiles = ()
    tracefiles = config.getoption(f"--{PREFIX}-lcov")
    if is_worker(config) or not (tracefiles or statement_coverage.is_enabled(config, PREFIX)):
        return
    if not tracefiles:
        raise pytest.UsageError(f"C++ coverage reads a tracefile the build wrote; name it with --{PREFIX}-lcov")
    statement_coverage.get_sources(config, PREFIX)
    try:
        parsers.get_parser("cpp")
    except parsers.ParserMissing as error:
        raise pytest.UsageError(str(error)) from error
    config.cpp_cov_tracefiles = tuple(tracefiles)


def pytest_sessionfinish(session):
    tracefiles = getattr(session.config, "cpp_cov_tracefiles", ())
    if tracefiles:
        statement_coverage.finish(session, PREFIX, lambda root, sources, branch, exclude: measure(
            root, sources, branch, exclude, tracefiles))


def pytest_terminal_summary(terminalreporter, config):
    statement_coverage.summarize(terminalreporter, config, PREFIX, TITLE, "Source")
