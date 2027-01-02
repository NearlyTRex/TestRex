# Imports
import os
import subprocess
import sys
import types

# Third-party imports
import pytest

# Local imports
from pytest_testrex import launch_guard

# A program nothing installs, which system_program adds
TOOL = ["sys-tool"]

CONFIGURED = "[tool.testrex]\nsuites = ['unit']\nintegration_suites = []\n"


# A directory on PATH that is not the tests' own, as the system's are, with a program in it that
# says it ran
@pytest.fixture
def system_program(tmp_path, monkeypatch):
    def add(name = "sys-tool"):
        program = tmp_path / "system" / name
        program.parent.mkdir(exist_ok = True)
        program.write_text(f"#!{sys.executable}\nprint('ran')\n", encoding = "utf-8")
        program.chmod(0o755)
        return str(program)
    monkeypatch.setenv("PATH", str(tmp_path / "system"), prepend = os.pathsep)
    return add


# Runs a command as a test that declares some programs would; what was refused
@pytest.fixture
def refused_by(tmp_path):
    def run(start, *declared):
        watch = launch_guard.Watch(set(declared), [str(tmp_path / "own")])
        launch_guard._watches.append(watch)
        try:
            start()
        except launch_guard.UndeclaredProgramError:
            return list(watch.refused)
        finally:
            launch_guard._watches.remove(watch)
        return []
    return run


def check(*args, **kwargs):
    return lambda: launch_guard.check_launch(*args, **kwargs)


###########################################################
# What needs declaring
###########################################################

def test_a_program_is_refused_unless_declared_by_either_of_its_names(system_program, refused_by, tmp_path):
    program = system_program()
    os.symlink(program, tmp_path / "system" / "tool-alias")

    assert refused_by(check(["sys-tool"])) == ["sys-tool"]
    assert refused_by(check([program])) == ["sys-tool"]
    assert refused_by(check([b"sys-tool"])) == ["sys-tool"]
    assert refused_by(check(["sys-tool"]), "sys-tool") == []
    assert refused_by(check(["tool-alias"]), "sys-tool") == []
    assert refused_by(check(["tool-alias"]), "other") == ["tool-alias"]


def test_a_program_is_looked_for_where_the_command_would_find_it(system_program, refused_by, tmp_path):
    system_program()

    assert refused_by(check(["sys-tool"], env = {"PATH": str(tmp_path)})) == []
    assert refused_by(check(["./sys-tool"], cwd = str(tmp_path / "system"))) == ["sys-tool"]
    assert refused_by(check(["./sys-tool"])) == []


def test_the_tests_own_programs_and_this_interpreter_need_no_declaring(refused_by, tmp_path):
    fake = tmp_path / "own" / "sys-tool"
    fake.parent.mkdir()
    fake.write_text("fake", encoding = "utf-8")
    beside = os.path.join(os.path.dirname(sys.executable), "pytest")

    assert [refused_by(check([program])) for program in (fake, sys.executable, beside)] == [[], [], []]


@pytest.mark.parametrize("command, expected", [
    ("sys-tool --all | sort", ["sys-tool"]),
    ("A=1 sys-tool", ["sys-tool"]),
    ("echo hi", []),
    ("", []),
    ("echo 'unfinished", []),
])
def test_a_shell_string_is_held_to_its_first_program(system_program, refused_by, command, expected):
    system_program()
    system_program("echo")

    assert refused_by(check(command, shell = True)) == expected


def test_what_the_standard_library_can_do_without_is_let_through(system_program, refused_by, monkeypatch):
    system_program()
    monkeypatch.setattr(launch_guard, "PROBING_MODULES", {__name__})

    assert refused_by(check(TOOL)) == []


def test_nothing_is_refused_outside_a_test(system_program, monkeypatch):
    system_program()
    with monkeypatch.context() as patched:
        patched.setattr(launch_guard, "_watches", [])

        assert launch_guard.check_launch(TOOL) is None


###########################################################
# Launches
###########################################################

# The launches as this session found them, guarded anew
@pytest.fixture
def fresh_guard(monkeypatch):
    saved = dict(launch_guard._unguarded)
    monkeypatch.setattr(launch_guard, "_unguarded", {})
    monkeypatch.setattr(saved["popen"], "__init__", saved["start"])
    monkeypatch.setattr(os, "system", saved["system"])
    return saved


@pytest.mark.usefixtures("fresh_guard")
def test_every_way_of_starting_a_program_is_checked(system_program, refused_by):
    program = system_program()
    assert launch_guard.guard_launches()
    assert not launch_guard.guard_launches()

    assert refused_by(lambda: subprocess.run(TOOL, check = True)) == ["sys-tool"]
    assert refused_by(lambda: subprocess.run(TOOL[0], shell = True, check = True)) == ["sys-tool"]
    assert refused_by(lambda: subprocess.run([sys.executable], executable = program, check = True)) == ["sys-tool"]
    assert refused_by(lambda: os.system("sys-tool")) == ["sys-tool"]


@pytest.mark.usefixtures("fresh_guard")
def test_a_declared_program_runs_and_a_malformed_call_is_popens_to_refuse(system_program, refused_by, capfd):
    system_program()
    launch_guard.guard_launches()

    assert refused_by(lambda: subprocess.run(TOOL, check = True), "sys-tool") == []
    assert refused_by(lambda: os.system("sys-tool"), "sys-tool") == []
    assert capfd.readouterr().out == "ran\nran\n"
    with pytest.raises(TypeError, match = "no_such_option"):
        subprocess.run(TOOL, check = True, **{"no_such_option": 1})


def test_unguarding_restores_the_originals(fresh_guard):
    launch_guard.guard_launches()

    launch_guard.unguard_launches()

    assert (fresh_guard["popen"].__init__, os.system) == (fresh_guard["start"], fresh_guard["system"])


###########################################################
# Tests
###########################################################

# Runs a test file in a repository of its own, where the system program is not one of its files
@pytest.fixture
def run_tests(pytester, system_program, monkeypatch):
    system_program()
    monkeypatch.setattr(launch_guard, "tempfile", types.SimpleNamespace(gettempdir = lambda: str(pytester.path / "tmp")))

    def run(source, table = ""):
        pytester.makepyprojecttoml(CONFIGURED + table)
        pytester.makepyfile(shop = "import subprocess\ndef pack():\n    subprocess.run(['sys-tool'], check = True)\n", test_a = source)
        return pytester.runpytest("--basetemp", str(pytester.path / "base"))
    return run


def test_a_program_started_deep_in_the_code_fails_the_test_and_says_where(run_tests):
    result = run_tests("import shop\ndef test_pack():\n    shop.pack()\n")

    result.assert_outcomes(failed = 1)
    result.stdout.fnmatch_lines([
        "the test started programs it does not declare:", "  sys-tool, at shop.py:3", '*@pytest.mark.requires_binary("sys-tool")'])


def test_handling_the_refusal_does_not_hide_it(run_tests):
    result = run_tests("""
        import contextlib
        import pytest
        import shop

        def test_swallowed():
            with contextlib.suppress(Exception):
                shop.pack()

        def test_then_fails():
            with contextlib.suppress(Exception):
                shop.pack()
            assert False

        def test_then_skips():
            with contextlib.suppress(Exception):
                shop.pack()
            pytest.skip("no tool")
        """)

    result.assert_outcomes(failed = 3)


def test_a_fixture_is_held_to_what_its_test_declares_and_teardown_is_not(run_tests):
    result = run_tests("""
        import pytest
        import shop

        @pytest.fixture
        def packed():
            shop.pack()

        @pytest.fixture
        def unpacked():
            yield
            shop.pack()

        def test_undeclared(packed):
            assert True

        @pytest.mark.requires_binary("sys-tool")
        def test_declared(packed):
            assert True

        def test_cleans_up(unpacked):
            assert True
        """)

    result.assert_outcomes(passed = 2, errors = 1)


def test_a_program_the_test_writes_itself_may_run(run_tests):
    result = run_tests("""
        import subprocess
        import sys

        def test_fake(tmp_path):
            fake = tmp_path / "sys-tool"
            fake.write_text("#!%s\\nprint('fake')" % sys.executable)
            fake.chmod(0o755)
            assert subprocess.run([fake], capture_output = True, text = True).stdout == "fake\\n"
        """)

    result.assert_outcomes(passed = 1)


def test_a_repositorys_own_marker_vouches_for_its_tests(run_tests, pytester):
    pytester.makeconftest("def pytest_testrex_requirement_checkers(config):\n    return {'requires_tool': lambda names: []}\n")

    result = run_tests(
        "import pytest, shop\n@pytest.mark.requires_tool('Packer')\ndef test_pack():\n    shop.pack()\n",
        "requirement_markers = ['requires_tool']\n")

    result.assert_outcomes(passed = 1)


def test_a_sealed_program_is_left_for_the_seal_to_refuse(run_tests):
    result = run_tests("""
        import os
        import pytest
        from pytest_testrex.seal import SealedProgramError

        def test_sealed():
            with pytest.raises(SealedProgramError):
                os.system("sudo true")
        """, "sealed_programs = ['sudo']\n")

    result.assert_outcomes(passed = 1)


def test_the_guard_can_be_turned_off(run_tests):
    result = run_tests("import shop\ndef test_pack():\n    assert shop.pack() is None\n", "block_undeclared_programs = false\n")

    result.assert_outcomes(passed = 1)


def test_the_meta_suite_is_left_to_run_its_linters():
    guard = object.__new__(launch_guard.LaunchGuard)
    guard.markers = ()

    class Item:
        cls = type("TestRex", (launch_guard.suite.TestRex,), {})

    assert not guard.is_checked(Item())
