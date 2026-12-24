# Third-party imports
import pytest

# Local imports
from pytest_testrex import architecture, branch, design, growth, library

###########################################################
# The meta suite's rules over code in every language
#
# What may depend on what, and how the code is written, each held to its
# baseline count. TestRex, in suite.py, takes these with the rules over the tests.
###########################################################

# The checks, parametrized by the plugin over the architecture and design rules
class CodeRules:

    ###########################################################
    # Architecture
    #
    # What may depend on what, across the languages, each rule held to its baseline count.
    ###########################################################

    def test_every_architecture_source_holds_code(self, testrex_survey):
        settings = testrex_survey.settings
        if not settings.architecture_sources:
            pytest.skip("no architecture_sources in [tool.testrex]")
        empty = architecture.empty_sources(settings)

        assert empty == [], f"architecture_sources with no source file, so nothing there is checked: {empty}"

    def test_the_architecture_holds_to_the_rule(self, architecture_rule, testrex_survey):
        settings = testrex_survey.settings
        off = architecture.why_off(settings, architecture_rule)
        if off:
            pytest.skip(off)
        problem = library.ratchet(
            architecture_rule, architecture.findings(settings, architecture_rule),
            settings.baseline.get(architecture_rule, 0), architecture.FIXES[architecture_rule],
            branch.changed(settings.repo_root))

        assert problem is None, problem

    ###########################################################
    # Design
    ###########################################################

    def test_every_design_source_holds_code(self, testrex_survey):
        settings = testrex_survey.settings
        if not settings.design_sources + settings.type_sources + settings.js_type_sources + settings.dependency_sources:
            pytest.skip("no design_sources, type_sources, js_type_sources or dependency_sources in [tool.testrex]")
        empty = design.empty_sources(settings)

        assert empty == [], (
            f"design_sources, type_sources, js_type_sources or dependency_sources with no source file, so nothing there is checked: {empty}")

    def test_the_design_holds_to_the_rule(self, design_rule, testrex_survey):
        settings = testrex_survey.settings
        off = design.why_off(settings, design_rule)
        if off:
            pytest.skip(off)
        problem = library.ratchet(
            design_rule, design.findings(settings, design_rule), settings.baseline.get(design_rule, 0),
            design.FIXES[design_rule], branch.changed(settings.repo_root))

        assert problem is None, problem

    # A baseline counts what is over a limit; this keeps each of those from getting worse
    def test_code_over_a_limit_does_not_grow(self, testrex_survey):
        settings = testrex_survey.settings
        if not growth.is_on(settings):
            pytest.skip("no design_sources, and no long-functions or long-modules in standards, in [tool.testrex]")
        changed = branch.changed(settings.repo_root)
        if changed is None:
            reason, is_fault = branch.why_unknown()
            assert not is_fault, reason
            pytest.skip(reason)
        found = growth.grown(settings, changed)

        assert found == [], "\n".join([f"larger than on {changed.base}:", *found, growth.FIX])
