# Third-party imports
import pytest

# Local imports
from pytest_testrex import class_parts, settings


###########################################################
# Class parts
###########################################################

# What the rule finds in a tree of files under src
@pytest.fixture
def misplaced(write_file, tmp_path):
    def find(files):
        for relative, text in files.items():
            write_file("src/" + relative, text)
        return class_parts.misplaced_parts(settings.from_table({"design_sources": ["src"]}, str(tmp_path)))
    return find


PART = "class Files:\n    pass\n"
WHOLE = "from game import files\n\nclass Game(files.Files):\n    pass\n"


def test_a_package_made_of_a_class_and_its_parts_is_what_is_wanted(misplaced):
    assert misplaced({
        "other.py": "", "game/__init__.py": "from game.game import Game\nfrom game.files import Files\n",
        "game/files.py": PART, "game/game.py": WHOLE, "game/helpers.py": ""}) == []


def test_parts_loose_among_other_modules_are_found(misplaced):
    assert misplaced({"files.py": PART, "game.py": WHOLE, "a.py": "", "b.py": ""}) == [
        "src/files.py:1: Files is only a part of Game, but src isn't a package of their own"]


def test_a_part_outside_the_package_of_its_class_is_found(misplaced):
    assert misplaced({"files.py": PART, "game/game.py": WHOLE}) == [
        "src/files.py:1: Files is only a part of Game, but isn't in its package, src/game"]


def test_each_part_of_a_chain_is_found(misplaced):
    found = misplaced({
        "files.py": PART, "store.py": "from files import Files\n\nclass Store(Files):\n    pass\n",
        "game.py": "from store import Store\n\nclass Game(Store):\n    pass\n", "a.py": "", "b.py": "", "c.py": ""})

    assert [line.split(",")[0] for line in found] == [
        "src/files.py:1: Files is only a part of Store", "src/store.py:3: Store is only a part of Game"]


@pytest.mark.parametrize("others", [
    {"other.py": "from files import Files\n\nclass Other(Files):\n    pass\n"},
    {"other.py": "import files\n\nmade = files.Files()\n"},
    {"other.py": PART},
], ids = ["inherited twice", "named elsewhere", "defined twice"])
def test_a_class_of_its_own_may_be_anywhere(misplaced, others):
    assert misplaced(dict({"files.py": PART, "game.py": WHOLE, "a.py": "", "b.py": ""}, **others)) == []


def test_classes_in_one_file_are_not_parts(misplaced):
    assert misplaced({"game.py": PART + "\nclass Game(Files):\n    pass\n", "a.py": "", "b.py": ""}) == []


def test_a_base_made_by_a_call_and_other_languages_are_passed_over(misplaced):
    assert misplaced({"game.py": "class Game(make()):\n    pass\n", "a.js": "class A extends B {}\n"}) == []
