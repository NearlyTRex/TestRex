"""The C++ coverage plugin in process: lcov tracefiles, measuring, the report and the hooks."""

import os
from types import SimpleNamespace

import pytest

from pytest_testrex import cpp_cov, parsers, statement_coverage

SOURCE = "int Pick(bool flag) {\n    if (flag) {\n        return 1;\n    }\n    return 2;\n}\nint Unused() { return 3; }\n"

TRACEFILE = """SF:src/pick.cpp
FN:1,_Z4Pickb
FN:7,7,_Z6Unusedv
FNDA:1,_Z4Pickb
FNDA:0,_Z6Unusedv
FNF:2
FNH:1
DA:1,1
DA:2,1
DA:3,0
DA:4,0,checksum
DA:5,1
DA:7,0
BRDA:2,0,0,0
BRDA:2,0,1,1
BRDA:2,e1,2,-
LF:6
LH:3
end_of_record
"""


def write_sample(tmp_path, tracefile=TRACEFILE):
    """A source under src/ and a tracefile for it at the root."""
    (tmp_path / "src").mkdir(exist_ok=True)
    (tmp_path / "src" / "pick.cpp").write_text(SOURCE, encoding="utf-8")
    (tmp_path / "pick.lcov").write_text(tracefile, encoding="utf-8")
    return tmp_path / "src" / "pick.cpp"


# --- tracefiles ---------------------------------------------------------

def test_a_tracefile_gives_each_source_its_lines_functions_and_branch_arms(tmp_path):
    records = cpp_cov.parse_tracefile(TRACEFILE, str(tmp_path))
    record = records[os.path.realpath(tmp_path / "src" / "pick.cpp")]

    assert record["lines"] == {1: 1, 2: 1, 3: 0, 4: 0, 5: 1, 7: 0}
    assert record["functions"] == {"_Z4Pickb": [1, 1], "_Z6Unusedv": [7, 0]}
    assert record["branches"] == {(2, "0", "0"): False, (2, "0", "1"): True, (2, "e1", "2"): False}


def test_counts_from_several_records_of_one_source_add_up(tmp_path):
    second = "SF:src/pick.cpp\nDA:3,2\nFNDA:4,_Z6Unusedv\nBRDA:2,0,0,1\nend_of_record\n"

    records = cpp_cov.parse_tracefile(TRACEFILE + second, str(tmp_path))
    record = records[os.path.realpath(tmp_path / "src" / "pick.cpp")]

    assert (record["lines"][3], record["functions"]["_Z6Unusedv"], record["branches"][(2, "0", "0")]) == (2, [7, 4], True)


def test_a_count_before_its_function_line_keeps_both(tmp_path):
    records = cpp_cov.parse_tracefile("SF:/abs/a.cpp\nFNDA:2,f\nFN:9,f\nend_of_record\n", str(tmp_path))

    assert records[os.path.realpath("/abs/a.cpp")]["functions"] == {"f": [9, 2]}


def test_entries_outside_a_record_and_unknown_kinds_are_passed_over(tmp_path):
    records = cpp_cov.parse_tracefile("TN:\nDA:1,1\nSF:a.cpp\nVER:2\nnot an entry\nend_of_record\nDA:2,0\n", str(tmp_path))

    assert records == {os.path.realpath(tmp_path / "a.cpp"): cpp_cov.empty_record()}


@pytest.mark.parametrize("entry", ["DA:x,1", "FN:nine", "FNDA:many,f", "BRDA:1,0,0"])
def test_a_malformed_entry_is_refused_with_its_line(tmp_path, entry):
    with pytest.raises(cpp_cov.TracefileError, match=f"^line 2 is not a valid {entry.split(':')[0]} entry"):
        cpp_cov.parse_tracefile(f"SF:a.cpp\n{entry}\nend_of_record\n", str(tmp_path))


def test_a_tracefile_may_be_larger_than_a_source_but_not_without_limit(tmp_path, monkeypatch):
    (tmp_path / "big.lcov").write_text("SF:a.cpp\nDA:1,1\nend_of_record\n", encoding="utf-8")
    monkeypatch.setattr(statement_coverage, "MAX_SOURCE_BYTES", 10)

    assert list(cpp_cov.read_tracefiles(["big.lcov"], str(tmp_path))) == [os.path.realpath(tmp_path / "a.cpp")]
    monkeypatch.setattr(cpp_cov, "MAX_TRACEFILE_BYTES", 10)
    with pytest.raises(cpp_cov.TracefileError, match="^larger than 10 bytes; not a tracefile$"):
        cpp_cov.read_tracefiles(["big.lcov"], str(tmp_path))


def test_reading_names_the_tracefile_it_cannot_read_or_parse(tmp_path):
    (tmp_path / "bad.lcov").write_text("SF:a.cpp\nDA:x\n", encoding="utf-8")

    with pytest.raises(cpp_cov.TracefileError, match="^gone.lcov: cannot read the tracefile"):
        cpp_cov.read_tracefiles(["gone.lcov"], str(tmp_path))
    with pytest.raises(cpp_cov.TracefileError, match="^bad.lcov: line 2 is not a valid DA entry"):
        cpp_cov.read_tracefiles(["bad.lcov"], str(tmp_path))

# --- measuring ----------------------------------------------------------


def test_lines_and_functions_are_measured_and_missed_ones_named_with_their_source(tmp_path):
    write_sample(tmp_path)

    results = cpp_cov.measure(str(tmp_path), [str(tmp_path / "src")], tracefiles=["pick.lcov"])

    assert results == {os.path.join("src", "pick.cpp"): {
        "statements": 8, "covered": 4, "missed": [(3, 3), (4, 4), (7, 7), (7, 7)],
        "missed_source": ["return 1;", "}", "int Unused() { return 3; }", "never called: int Unused() { return 3; }"]}}


def test_the_instantiations_of_a_template_count_as_one_function_at_its_line():
    record = cpp_cov.empty_record()
    record["functions"] = {"_Z3LogIiEvT_": [5, 0], "_Z3LogIPKcEvT_": [5, 3], "_Z4Lostv": [9, 0]}

    result = cpp_cov.measure_record(record, ["one"] * 9)

    assert (result["statements"], result["covered"], result["missed"]) == (2, 1, [(9, 9)])


def test_branch_mode_counts_each_arm(tmp_path):
    write_sample(tmp_path)

    result = cpp_cov.measure(str(tmp_path), [str(tmp_path)], branch=True, tracefiles=["pick.lcov"])["src/pick.cpp"]

    assert (result["statements"], result["covered"]) == (11, 5)
    assert result["missed_source"][:2] == ["branch 0.0 not taken: if (flag) {", "branch e1.2 not taken: if (flag) {"]


def test_a_source_that_is_gone_is_reported_by_its_line_numbers(tmp_path):
    (tmp_path / "pick.lcov").write_text("SF:/nowhere/gone.h\nDA:4,0\nFN:9,f\nFNDA:0,f\nend_of_record\n", encoding="utf-8")
    records = cpp_cov.read_tracefiles(["pick.lcov"], str(tmp_path))

    result = cpp_cov.measure_record(records[os.path.realpath("/nowhere/gone.h")], cpp_cov.source_lines("/nowhere/gone.h"))

    assert result["missed_source"] == ["line 4", "never called: line 9"]


@pytest.mark.parametrize("text, expected", [
    ("int Lost() { return 1; }\n", True),
    ("const auto lost = [] { return 1; };\n", True),
    ('#include "a.h"\nnamespace a {\nconst int kLimit = 3;\nMAKE_ENUM_CONVERTERS_IMPL(Kind);\n}\n', False),
    ("MAKE_ENUM_CONVERTERS_IMPL(Kind)\nint After() { return 2; }\n", True),
])
def test_code_of_its_own_is_a_function_or_lambda_definition(tmp_path, text, expected):
    (tmp_path / "a.cpp").write_text(text, encoding="utf-8")

    assert cpp_cov.holds_code(str(tmp_path / "a.cpp")) is expected


def test_an_implementation_file_without_code_of_its_own_is_passed_over(tmp_path):
    write_sample(tmp_path)
    (tmp_path / "src" / "constants.cpp").write_text('#include "pick.h"\nconst int kLimit = 3;\n', encoding="utf-8")

    results = cpp_cov.measure(str(tmp_path), [str(tmp_path / "src")], tracefiles=["pick.lcov"])

    assert list(results) == [os.path.join("src", "pick.cpp")]


def test_an_implementation_file_the_tracefile_lacks_is_an_error_and_a_header_is_passed_over(tmp_path):
    write_sample(tmp_path)
    (tmp_path / "src" / "pick.h").write_text("int Pick(bool flag);\n", encoding="utf-8")
    (tmp_path / "src" / "lost.cpp").write_text("int Lost() { return 1; }\n", encoding="utf-8")

    with pytest.raises(cpp_cov.TracefileError, match=r"^src/lost.cpp: not in the tracefile, so no test program"):
        cpp_cov.measure(str(tmp_path), [str(tmp_path / "src")], tracefiles=["pick.lcov"])
    assert list(cpp_cov.measure(str(tmp_path), [str(tmp_path / "src")], exclude=["src/lost.cpp"],
                                tracefiles=["pick.lcov"])) == [os.path.join("src", "pick.cpp")]

# --- plugin hooks -------------------------------------------------------


def make_config(tmp_path, lcov=(), source=(), report=False, floor=None, worker=False, branch=False, exclude=()):
    options = {"--cpp-cov-lcov": list(lcov), "--cpp-cov-source": list(source), "--cpp-cov-report": report,
               "--cpp-cov-fail-under": floor, "--cpp-cov-branch": branch, "--cpp-cov-exclude": list(exclude)}
    config = SimpleNamespace(rootpath=tmp_path, getoption=lambda name, default=None: options[name])
    if worker:
        config.workerinput = {}
    return config


def reported(config):
    """The lines the terminal summary writes."""
    lines = []
    reporter = SimpleNamespace(write_sep=lambda *a, **k: lines.append(a[1]), write_line=lines.append)
    cpp_cov.pytest_terminal_summary(reporter, config)
    return lines


def test_addoption_registers_all_options():
    added = []
    group = SimpleNamespace(addoption=lambda *a, **k: added.append(a[0]))
    cpp_cov.pytest_addoption(SimpleNamespace(getgroup=lambda name: group))

    assert added == ["--cpp-cov-source", "--cpp-cov-exclude", "--cpp-cov-report", "--cpp-cov-branch",
                     "--cpp-cov-fail-under", "--cpp-cov-lcov"]


@pytest.mark.parametrize("options", [{}, {"lcov": ["a.lcov"], "worker": True}])
def test_configure_is_inert_when_disabled_or_on_a_worker(tmp_path, options):
    config = make_config(tmp_path, **options)
    cpp_cov.pytest_configure(config)
    session = SimpleNamespace(config=config, exitstatus=0)

    cpp_cov.pytest_sessionfinish(session)

    assert (config.cpp_cov_tracefiles, session.exitstatus, reported(config)) == ((), 0, [])


def test_coverage_asked_for_without_a_tracefile_is_a_usage_error(tmp_path):
    with pytest.raises(pytest.UsageError, match="name it with --cpp-cov-lcov"):
        cpp_cov.pytest_configure(make_config(tmp_path, floor=100.0))


def test_configure_fails_clearly_when_the_grammar_is_missing(tmp_path, monkeypatch):
    def missing(language):
        raise parsers.ParserMissing(f"reading {language} needs tree-sitter-cpp")

    monkeypatch.setattr(parsers, "get_parser", missing)
    with pytest.raises(pytest.UsageError, match="needs tree-sitter-cpp"):
        cpp_cov.pytest_configure(make_config(tmp_path, lcov=["a.lcov"]))


def test_a_missing_source_is_a_usage_error(tmp_path):
    with pytest.raises(pytest.UsageError, match="does not exist"):
        cpp_cov.pytest_configure(make_config(tmp_path, lcov=["a.lcov"], source=["nope"]))


def test_session_finish_measures_gates_and_reports(tmp_path):
    write_sample(tmp_path)
    config = make_config(tmp_path, lcov=["pick.lcov"], source=["src"], floor=100.0, branch=True)
    cpp_cov.pytest_configure(config)
    session = SimpleNamespace(config=config, exitstatus=0)

    cpp_cov.pytest_sessionfinish(session)
    lines = reported(config)

    assert session.exitstatus == pytest.ExitCode.TESTS_FAILED
    assert lines[0] == "c++ coverage"
    assert lines[1].startswith("C++ coverage (branches count as statements)")
    assert "src/pick.cpp:7  never called: int Unused() { return 3; }" in lines[1]


def test_a_full_tracefile_meets_the_floor(tmp_path):
    write_sample(tmp_path, "SF:src/pick.cpp\nDA:1,1\nFN:1,f\nFNDA:1,f\nBRDA:2,0,0,3\nend_of_record\n")
    config = make_config(tmp_path, lcov=["pick.lcov"], source=["src"], floor=100.0, branch=True)
    cpp_cov.pytest_configure(config)
    session = SimpleNamespace(config=config, exitstatus=0)

    cpp_cov.pytest_sessionfinish(session)

    assert session.exitstatus == 0
    assert config.cpp_cov_results["src/pick.cpp"]["covered"] == 3


def test_a_source_left_out_of_the_build_fails_the_run_and_says_which(tmp_path):
    write_sample(tmp_path)
    (tmp_path / "src" / "lost.cpp").write_text("int Lost() { return 1; }\n", encoding="utf-8")
    config = make_config(tmp_path, lcov=["pick.lcov"], report=True)
    cpp_cov.pytest_configure(config)
    session = SimpleNamespace(config=config, exitstatus=0)

    cpp_cov.pytest_sessionfinish(session)
    lines = reported(config)

    assert session.exitstatus == pytest.ExitCode.TESTS_FAILED
    assert lines[1] == "Could not measure: src/lost.cpp: not in the tracefile, so no test program was built from it"
    assert "--cpp-cov-exclude" in lines[2]
