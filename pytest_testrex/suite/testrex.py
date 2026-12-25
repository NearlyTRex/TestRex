# Local imports
from pytest_testrex.suite.code_rules import CodeRules
from pytest_testrex.suite.file_rules import FileRules
from pytest_testrex.suite.layout_rules import LayoutRules
from pytest_testrex.suite.lint_rules import LintRules
from pytest_testrex.suite.program_rules import ProgramRules
from pytest_testrex.suite.quality_rules import QualityRules

###########################################################
# The meta suite
#
# A repository runs it by subclassing TestRex in a test module under one of
# its meta_dirs:
#
#     from pytest_testrex import suite
#
#     class TestRex(suite.TestRex):
#         """The suite's own rules, from pytest-testrex."""
#
# The plugin parametrizes each check over the files it reads, from the
# repository's [tool.testrex] settings. Nothing here imports a test.
###########################################################


class TestRex(FileRules, QualityRules, LayoutRules, ProgramRules, LintRules, CodeRules):
    """Every rule, parametrized over the repository's tests by the plugin."""
