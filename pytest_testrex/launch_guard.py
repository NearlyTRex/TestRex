# Imports
import contextlib
import functools
import inspect
import os
import shutil
import subprocess
import sys
import tempfile
import traceback

# Third-party imports
import pytest

# Local imports
from pytest_testrex import seal, suite
from pytest_testrex.requirements import accepted

###########################################################
# The launch guard
#
# A test that starts a program it does not declare passes on a machine that has
# the program and fails on one that does not. The meta suite sees only what a
# test file starts itself; this sees what the code under test starts, however
# deep. An undeclared program is refused, and fails the test even when the code
# under test handles the error. Covers subprocess and os.system, while a test and
# its fixtures are set up and run. Teardown is left out, as a shared fixture's
# falls to whichever test is last.
###########################################################

# What sh runs by itself
SHELL_BUILTINS = {
    ".", ":", "[", "alias", "bg", "cd", "command", "echo", "eval", "exec", "exit", "export", "false", "fg", "hash",
    "jobs", "kill", "printf", "pwd", "read", "set", "test", "times", "trap", "true", "type", "ulimit", "umask",
    "unset", "wait"}

# Standard library modules that look things up with a program when there is one, and do without it otherwise
PROBING_MODULES = {"ctypes.util", "platform", "uuid"}

# The running tests' watches, innermost last (pytester nests a session inside a test)
_watches = []

_unguarded = {}


# Raised instead of starting a program the test does not declare
class UndeclaredProgramError(RuntimeError):
    pass


# One test being set up or run: the programs it may start, where its own files are, the repository's
# first, and {program: where it was started} for the ones refused
class Watch:
    def __init__(self, declared, own_dirs):
        self.declared = declared
        self.own_dirs = own_dirs
        self.refused = {}


# Whether a path is in one of some directories
def is_within(path, directories):
    return any(path.startswith(directory.rstrip(os.sep) + os.sep) for directory in directories)


# Where a program would be started from, or None when it is not there to start
def find_program(program, env = None, cwd = None):
    if os.path.dirname(program):
        path = os.path.join(cwd or os.getcwd(), program)
        return path if os.path.isfile(path) else None
    return shutil.which(program, path = (os.environ if env is None else env).get("PATH"))


# Whether the standard library is starting a program it can do without
def is_library_probe():
    frame = inspect.currentframe()
    while frame:
        if frame.f_globals.get("__name__") in PROBING_MODULES:
            return True
        frame = frame.f_back
    return False


# The line of the repository's own code that is starting a program, or an empty string
def find_launch_line(repo_root):
    guards = {os.path.realpath(path) for path in (__file__, seal.__file__)}
    for frame in reversed(traceback.extract_stack()):
        path = os.path.realpath(frame.filename)
        if is_within(path, [repo_root]) and not is_within(path, [sys.prefix]) and path not in guards:
            return "%s:%s" % (os.path.relpath(path, repo_root), frame.lineno)
    return ""


# The program a command starts that a test would have to declare, or None: this interpreter and what is
# installed beside it, the test's own files and programs that are not there need no declaring
def find_undeclared(watch, program, env = None, cwd = None):
    path = find_program(program, env, cwd)
    if path is None or is_library_probe():
        return None
    name, real_path = os.path.basename(program), os.path.realpath(path)
    if {name, os.path.basename(real_path)} & watch.declared or os.path.realpath(sys.executable) == real_path:
        return None
    if os.path.dirname(os.path.abspath(path)) == os.path.dirname(sys.executable) or is_within(real_path, watch.own_dirs):
        return None
    return name


# Refuse a command whose program the running test does not declare
def check_launch(args, shell = False, env = None, cwd = None):
    if not _watches:
        return
    try:
        program = seal.get_program(args, shell = shell)
    except ValueError:
        # A shell string only the shell can say what is wrong with
        return
    if not program or (shell and program in SHELL_BUILTINS):
        return
    name = find_undeclared(_watches[-1], program, env, cwd)
    if name:
        _watches[-1].refused.setdefault(name, find_launch_line(_watches[-1].own_dirs[0]))
        raise UndeclaredProgramError("the test started %s, which it does not declare" % name)


# Check every launch through subprocess and os.system; False if they already are
def guard_launches():
    if _unguarded:
        return False
    popen = next(base for base in subprocess.Popen.__mro__ if base.__module__ == "subprocess")
    start, system = popen.__init__, os.system
    signature = inspect.signature(start)

    @functools.wraps(start)
    def guarded_start(self, *args, **kwargs):
        # A call that does not fit the signature is left for Popen to refuse
        with contextlib.suppress(TypeError):
            given = signature.bind(self, *args, **kwargs).arguments
            command = [given["executable"]] if given.get("executable") else given["args"]
            check_launch(command, bool(given.get("shell")), given.get("env"), given.get("cwd"))
        start(self, *args, **kwargs)

    @functools.wraps(system)
    def guarded_system(command):
        check_launch(command, shell = True)
        return system(command)

    _unguarded.update(popen = popen, start = start, system = system)
    popen.__init__ = guarded_start
    os.system = guarded_system
    return True


# Put subprocess and os.system back as they were
def unguard_launches():
    _unguarded["popen"].__init__ = _unguarded["start"]
    os.system = _unguarded["system"]
    _unguarded.clear()


# What a failing test says about the programs it was refused
def describe_refused(refused):
    started = ["%s, at %s" % (name, line) if line else name for name, line in sorted(refused.items())]
    return (
        "the test started programs it does not declare:\n  %s\n"
        "Replace what starts them with a fake, or declare them: @pytest.mark.requires_binary(%s)" % (
            "\n  ".join(started), ", ".join('"%s"' % name for name in sorted(refused))))


# Registered by the plugin when undeclared programs are refused
class LaunchGuard:
    def __init__(self, loaded):
        self.markers = loaded.requirement_markers[1:]
        # Left for the seal to refuse, which no marker lifts
        self.sealed_programs = loaded.sealed_programs
        # Read before any test can change them
        self.own_dirs = [os.path.realpath(path) for path in (loaded.repo_root, tempfile.gettempdir())]
        self.guarding = guard_launches()

    # Put the launches back, when this session guarded them
    def pytest_unconfigure(self):
        if self.guarding:
            unguard_launches()

    # Whether a test's launches are checked: not the meta suite's, which runs the linters, nor those of a
    # test with a marker of the repository's own, whose names need not be programs
    def is_checked(self, item):
        is_meta = isinstance(getattr(item, "cls", None), type) and issubclass(item.cls, suite.TestRex)
        return not is_meta and not any(item.get_closest_marker(marker) for marker in self.markers)

    # Run one phase of a test, failing it on the programs it was refused
    def watch(self, item):
        if not self.is_checked(item):
            return (yield)
        declared = accepted(name for mark in item.iter_markers("requires_binary") for name in mark.args)
        watch = Watch(declared | self.sealed_programs, self.own_dirs)
        _watches.append(watch)
        try:
            return (yield)
        finally:
            _watches.remove(watch)
            if watch.refused:
                pytest.fail(describe_refused(watch.refused), pytrace = False)

    @pytest.hookimpl(wrapper = True)
    def pytest_runtest_setup(self, item):
        return (yield from self.watch(item))

    @pytest.hookimpl(wrapper = True)
    def pytest_runtest_call(self, item):
        return (yield from self.watch(item))
