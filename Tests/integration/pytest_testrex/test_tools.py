# Third-party imports
import pytest

# Local imports
from pytest_testrex import settings, tools

pytestmark = [pytest.mark.integration, pytest.mark.requires_binary("tsc")]


# The type errors in some files
@pytest.fixture
def errors(write_file, tmp_path):
    def find(files, **table):
        for relative, text in files.items():
            write_file(relative, text)
        return tools.script_type_errors(settings.from_table(dict({"js_type_sources": ["web"]}, **table), str(tmp_path)))
    return find


ADD = "/** @param {number} a */\nexport function add(a) { return a + 1; }\n"


def test_types_are_checked_across_plain_javascript(errors):
    found = errors({"web/add.js": ADD, "web/use.js": "import {add} from './add.js';\nadd('x');\nfunction g(q) { return q; }\ng(1);\n",
                    "web/page.js": "document.querySelector('a').remove();\n", "web/lib.min.js": "missing();\n"})

    assert found == [
        "web/page.js:1: Object is possibly 'null'. (TS2531)",
        "web/use.js:2: Argument of type 'string' is not assignable to parameter of type 'number'. (TS2345)"]


def test_the_repositorys_own_config_is_used_but_over_every_source(errors):
    config = '{"compilerOptions": {"strict": false, "module": "preserve", "paths": {"@/*": ["./web/*"]}}, "include": ["elsewhere"]}'

    assert errors({"tsconfig.json": config, "web/add.js": ADD, "web/use.ts": "import {add} from '@/add.js';\nadd('x');\nlet a: string = null;\n"}) == [
        "web/use.ts:2: Argument of type 'string' is not assignable to parameter of type 'number'. (TS2345)"]
