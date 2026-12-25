# Third-party imports
import pytest

# Local imports
from pytest_testrex.suite import layout_rules

###########################################################
# The rules over where tests are
###########################################################

def test_a_module_without_tests_is_told_where_they_go(surveyed):
    survey = surveyed({"src/shop.py": "PRICE = 1\n", "Tests/unit/test_a.py": ""})

    with pytest.raises(AssertionError, match = r"no tests; expected one of .*Tests/unit/src/test_shop\.py"):
        layout_rules.LayoutRules().test_every_source_module_has_tests("src/shop.py", survey)
