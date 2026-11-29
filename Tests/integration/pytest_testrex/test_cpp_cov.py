"""The C++ coverage plugin against real clang: a tracefile llvm-cov exports, measured, and pytest gating on it."""

import os
import subprocess
import textwrap

import pytest

from pytest_testrex import cpp_cov

pytestmark = [pytest.mark.integration, pytest.mark.requires_binary("clang++", "llvm-profdata", "llvm-cov")]

PICK = """\
int Pick(bool flag) {
    if (flag) {
        return 1;
    }
    return 2;
}

int Unused() { return 3; }
"""

MAIN = """\
int Pick(bool flag);

int main(int argc, char **) { return Pick(argc > 1) - 2; }
"""


def export_tracefile(tmp_path):
    """Build src/ instrumented, run it once, and export its coverage as tmp_path/coverage.lcov."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "pick.cpp").write_text(PICK, encoding="utf-8")
    (src / "main.cpp").write_text(MAIN, encoding="utf-8")
    program, profile = tmp_path / "pick", tmp_path / "pick.profdata"
    steps = [
        ["clang++", "-fprofile-instr-generate", "-fcoverage-mapping", str(src / "pick.cpp"), str(src / "main.cpp"),
         "-o", str(program)],
        [str(program)],
        ["llvm-profdata", "merge", "-sparse", str(tmp_path / "pick.profraw"), "-o", str(profile)],
    ]
    for step in steps:
        subprocess.run(step, cwd=tmp_path, env=dict(os.environ, LLVM_PROFILE_FILE=str(tmp_path / "pick.profraw")),
                       check=True, capture_output=True)
    exported = subprocess.run(["llvm-cov", "export", "-format=lcov", f"-instr-profile={profile}", str(program)],
                              check=True, capture_output=True, text=True)
    (tmp_path / "coverage.lcov").write_text(exported.stdout, encoding="utf-8")


def test_the_lines_functions_and_branch_arms_no_run_reached_are_missed(tmp_path):
    export_tracefile(tmp_path)

    results = cpp_cov.measure(str(tmp_path), [str(tmp_path / "src")], branch=True, tracefiles=["coverage.lcov"])

    assert results["src/main.cpp"]["missed"] == []
    assert results["src/pick.cpp"]["missed_source"] == [
        "branch 0.0 not taken: if (flag) {", "return 1;", "}", "int Unused() { return 3; }",
        "never called: int Unused() { return 3; }"]


def test_a_run_below_the_floor_fails_and_reports_what_was_missed(tmp_path, pytester):
    export_tracefile(tmp_path)
    pytester.makepyfile(test_nothing="def test_nothing():\n    assert len('a') == 1\n")

    result = pytester.runpytest_subprocess(
        f"--rootdir={tmp_path}", f"--cpp-cov-lcov={tmp_path / 'coverage.lcov'}", f"--cpp-cov-source={tmp_path / 'src'}",
        "--cpp-cov-branch", "--cpp-cov-fail-under=100", "-p", "no:cacheprovider")

    assert result.ret == pytest.ExitCode.TESTS_FAILED
    result.stdout.fnmatch_lines(textwrap.dedent("""\
        *src/pick.cpp:8  never called: int Unused() { return 3; }*
        Floor: 100.0% (NOT MET)""").splitlines())
