# Third-party imports
import pytest

# Local imports
from pytest_testrex.suite import quality_rules

###########################################################
# The rules over what tests check
###########################################################

HELPER = "def shared(value):\n    total = value + 1\n    return total * 2\n"


def test_a_copied_helper_is_told_with_the_files_it_is_in(surveyed):
    survey = surveyed({"Tests/unit/test_a.py": HELPER, "Tests/unit/test_b.py": HELPER})

    with pytest.raises(AssertionError, match = r"shared.*test_a\.py.*test_b\.py"):
        quality_rules.QualityRules().test_no_helper_is_copied_between_files(survey)
