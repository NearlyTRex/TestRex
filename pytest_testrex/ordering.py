# Imports
import random
import subprocess

# Third-party imports
import pytest

# Local imports
from pytest_testrex import suite
from pytest_testrex.plugin import get_settings

###########################################################
# Test order
#
# With the shuffle setting, or --testrex-shuffle, the tests run in an order no
# one chose, so one that needs another to run before it fails. The order comes
# from the commit: the same code always runs the same way, here and in CI, and
# the next commit tries another. --testrex-repeat runs each test several times,
# to catch one that passes only the first time, or only sometimes.
###########################################################

SEED_KEY = pytest.StashKey()
OFF = "off"


def pytest_addoption(parser):
    group = parser.getgroup("testrex")
    group.addoption("--testrex-shuffle", metavar = "SEED",
                    help = "Run the tests in the order this seed gives; 'off' keeps the order they are written in")
    group.addoption("--testrex-repeat", type = int, default = 1, metavar = "N", help = "Run each test N times")


# The commit checked out at a directory, or a fixed word outside a repository
def commit(directory):
    finished = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd = directory, capture_output = True, text = True, check = False)
    return finished.stdout.strip() or "testrex"


# The seed to order this run by, or None to leave the tests as they are written
def seed_for(config):
    given = config.getoption("testrex_shuffle")
    if given is not None:
        return None if given == OFF else given
    loaded = get_settings(config)
    return commit(loaded.repo_root) if loaded is not None and loaded.shuffle else None


@pytest.hookimpl(trylast = True)
def pytest_configure(config):
    if config.getoption("testrex_repeat") < 1:
        raise pytest.UsageError("--testrex-repeat must be at least 1")
    config.stash[SEED_KEY] = seed_for(config)


def pytest_report_header(config):
    seed = config.stash[SEED_KEY]
    return None if seed is None else "testrex order: --testrex-shuffle=%s runs the tests in this order again" % seed


# The items in the order a seed gives. A module's tests stay together, and a class's within it,
# so a fixture they share is still made once
def shuffled(items, seed):
    order = random.Random(seed)
    modules = {}
    for item in items:
        module, _, rest = item.nodeid.partition("::")
        modules.setdefault(module, {}).setdefault(rest.partition("[")[0].rpartition("::")[0], []).append(item)
    found = []
    for module in order.sample(sorted(modules), len(modules)):
        for group in order.sample(sorted(modules[module]), len(modules[module])):
            found += order.sample(modules[module][group], len(modules[module][group]))
    return found


# Last, so nothing sorts them again
@pytest.hookimpl(trylast = True)
def pytest_collection_modifyitems(config, items):
    if config.stash[SEED_KEY] is not None:
        items[:] = shuffled(items, config.stash[SEED_KEY])


# The meta suite only reads files, so it runs once
@pytest.hookimpl(trylast = True)
def pytest_generate_tests(metafunc):
    count = metafunc.config.getoption("testrex_repeat")
    if count > 1 and not (metafunc.cls is not None and issubclass(metafunc.cls, suite.TestRex)):
        metafunc.fixturenames.append("testrex_repetition")
        metafunc.parametrize("testrex_repetition", range(count), ids = ["run%d" % (number + 1) for number in range(count)])
