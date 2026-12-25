# Third-party imports
import pytest

# Local imports
from pytest_testrex.suite import program_rules

###########################################################
# The rules over the programs tests run
###########################################################

def test_a_run_program_is_named_until_it_is_declared(write_file):
    text = "import subprocess\n\ndef test_runs():\n    subprocess.run(['make'], check = True)\n"
    declared = "import pytest\npytestmark = pytest.mark.requires_binary('make')\n" + text

    with pytest.raises(AssertionError, match = r"runs \['make'\] but never declares it"):
        program_rules.ProgramRules().test_programs_run_through_subprocess_are_declared(write_file("test_a.py", text))
    assert program_rules.ProgramRules().test_programs_run_through_subprocess_are_declared(
        write_file("test_b.py", declared)) is None
