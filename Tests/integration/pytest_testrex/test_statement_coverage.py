"""The coverage plugins under pytest-xdist: what each worker's tests ran, measured once by the controller."""

import os
import subprocess
import sys
import textwrap

import pytest

pytestmark = pytest.mark.integration

# Set for this run's own measuring, and not for the runs it starts
INHERITED = ("BASH_ENV", "SHELL_COV_TRACE_DIR", "NODE_V8_COVERAGE", "LUA_INIT", "PYTEST_ADDOPTS")

SHELL = 'if [ "$1" = first ]; then\n    echo first\nelse\n    echo second\nfi\n'
JAVASCRIPT = 'if (process.argv[2] === "first") {\n  console.log("first");\n} else {\n  console.log("second");\n}\n'
LUA = 'if arg[1] == "first" then\n    print("first")\nelse\n    print("second")\nend\n'

# (option prefix, program, script name, script), each script taking a different branch in each test
LANGUAGES = [
    pytest.param("shell-cov", "bash", "both.sh", SHELL, marks=pytest.mark.requires_binary("bash"), id="shell"),
    pytest.param("js-cov", "node", "both.js", JAVASCRIPT, marks=pytest.mark.requires_binary("node"), id="javascript"),
    pytest.param("lua-cov", "lua5.4", "both.lua", LUA, marks=pytest.mark.requires_binary("lua5.4"), id="lua"),
]


def run_in_two_workers(project, program, script, *args):
    """Run a project of two tests, one to a worker, each noting its worker and running half of the script."""
    for half in ("first", "second"):
        (project / f"test_{half}.py").write_text(textwrap.dedent(f"""\
            import os
            import pathlib
            import subprocess

            def test_{half}():
                pathlib.Path("{half}.worker").write_text(os.environ["PYTEST_XDIST_WORKER"])
                out = subprocess.run(["{program}", "{script}", "{half}"], capture_output=True, text=True, check=True)
                assert out.stdout == "{half}\\n"
            """))
    env = {name: value for name, value in os.environ.items()
           if name not in INHERITED and not name.startswith("PYTEST_XDIST")}
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "-n", "2", *args],
        cwd=project, env=env, capture_output=True, text=True, check=False)


@pytest.mark.parametrize("prefix, program, name, script", LANGUAGES)
def test_the_controller_measures_what_every_worker_ran(prefix, program, name, script, tmp_path):
    (tmp_path / name).write_text(script)

    result = run_in_two_workers(tmp_path, program, name, f"--{prefix}-source", name, f"--{prefix}-fail-under", "100")

    assert result.returncode == 0, result.stdout + result.stderr
    assert {(tmp_path / f"{half}.worker").read_text() for half in ("first", "second")} == {"gw0", "gw1"}
    assert result.stdout.count("Total: 100.0%") == 1
