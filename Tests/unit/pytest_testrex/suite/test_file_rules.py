# Third-party imports
import pytest

# Local imports
from pytest_testrex.suite import file_rules

###########################################################
# The rules over the test files as files
###########################################################

def test_too_few_test_files_say_how_many_there_are(surveyed):
    survey = surveyed({"Tests/unit/test_a.py": ""}, min_test_files = 2)

    with pytest.raises(AssertionError, match = r"found 1 test files under .*, fewer than min_test_files \(2\)"):
        file_rules.FileRules().test_test_files_were_discovered(survey)


def test_a_test_file_outside_the_suites_is_named(surveyed):
    survey = surveyed({"Tests/unit/test_a.py": "", "Tests/test_stray.py": ""})

    with pytest.raises(AssertionError, match = r"outside the suites \['unit'\]: \['test_stray.py'\]"):
        file_rules.FileRules().test_every_test_file_lives_in_a_suite(survey)
