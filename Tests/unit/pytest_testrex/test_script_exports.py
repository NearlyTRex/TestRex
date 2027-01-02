# Third-party imports
import pytest

# Local imports
from pytest_testrex import branch, script_exports, settings


# The exports reported unused among some files, as "file name"
@pytest.fixture
def unused(write_file, tmp_path, monkeypatch):
    monkeypatch.setattr(branch, "git", lambda *arguments: None)

    def find(files, **table):
        for relative, text in files.items():
            write_file(relative, text)
        loaded = settings.from_table(dict({"design_sources": ["src"]}, **table), str(tmp_path))
        return [finding.partition(":")[0].removeprefix("src/") + " " + finding.split()[-1]
                for finding in script_exports.unused_exports(loaded)]
    return find


@pytest.mark.requires_binary("git")
def test_a_finding_says_where_it_is(write_file, tmp_path):
    write_file("src/a.js", "\nexport function f() {}\n")

    assert script_exports.unused_exports(settings.from_table({"design_sources": ["src"]}, str(tmp_path))) == [
        "src/a.js:2: nothing imports f"]


@pytest.mark.parametrize("text, names", [
    ("export const a = 1, {b, c: d, e = 1, ...f} = x, [g] = y;", "a b d e f g"),
    ("export function a() {}\nexport class B {}", "a B"),
    ("const a = 1; export {a as b, a};", "b a"),
    ("export default class A {}", "default"),
    ("export * as a from './gone.js';", "a"),
    ("export {a as b} from './gone.js';", "b"),
    ("const a = 1; module.exports = {a, b: 1, c() {}, ...d};", "a b c"),
    ("module.exports = function () {};", "module.exports"),
    ("module.exports.a = 1; exports.b = 2; other.c = 3;", "a b"),
])
def test_every_way_to_export_is_read(unused, text, names):
    assert unused({"src/a.js": text}) == ["a.js " + name for name in names.split()]


@pytest.mark.parametrize("text, names", [
    ("export type A = 1; export interface B {} export enum C {D}", "A B C"),
    ("export declare const a: number; export abstract class B {}", "a B"),
    ("const a = 1; export = a;", "module.exports"),
])
def test_what_typescript_adds_is_read(unused, text, names):
    assert unused({"src/a.ts": text}) == ["a.ts " + name for name in names.split()]


@pytest.mark.parametrize("use, left", [
    ("import {a} from './m.js';", "b default"),
    ("import {a as z, b} from './m';", "default"),
    ("import d from './m.js';", "a b"),
    ("import d, * as m from './m.js'; m.a();", "b"),
    ("import * as m from './m.js'; go(m);", ""),
    ("import './m.js';", "a b default"),
    ("export {a} from './m.js';", "b default"),
    ("export * as m from './m.js';", ""),
    ("const {a, b: z} = require('./m.js');", "default"),
    ("const {a, ...rest} = require('./m.js');", ""),
    ("const m = require('./m.js'); m.a; m['b'];", ""),
    ("const m = require('./m.js'); m.a; x.m;", "b default"),
    ("require('./m.js').a();", "b default"),
    ("go(require('./m.js'));", ""),
    ("go('./m.js');", "a b default"),
    ("const {a} = await import('./m.js');", "b default"),
    ("(await import('./m.js')).b;", "a default"),
    ("import('./m.js').then(go);", ""),
    ("import {a} from 'package';", "a b default"),
    ("const SCRIPT = path.join(ROOT, 'src/m.js'); require(SCRIPT);", ""),
    ("const SCRIPT = path.join(ROOT, 'src/n.js'); require(SCRIPT);", "a b default"),
])
def test_every_way_to_import_counts_as_use(unused, use, left):
    files = {"src/m.js": "export const a = 1;\nexport const b = 2;\nexport default a;\n", "app/use.js": use.replace("./m", "../src/m")}

    assert unused(files) == ["m.js " + name for name in left.split()]


def test_typescript_uses_types_and_the_old_import(unused):
    files = {"src/m.ts": "export type A = 1;\nexport type B = 2;\n", "src/n.ts": "export const a = 1;\n",
             "app/use.ts": "import type {A} from 'src/m';\nimport n = require('src/n');\n"}

    assert unused(files, js_aliases = {"src/": "src"}) == ["m.ts B"]


def test_a_name_is_followed_through_the_modules_that_pass_it_on(unused):
    files = {"src/index.js": "export * from './m.js';\nexport * from './n.js';\n", "src/m.js": "export * from './index.js';\nexport const a = 1, b = 2;\n",
             "src/n.js": "export const c = 3;\n", "app/use.js": "import {a, c} from '../src/index.js';\n"}

    assert unused(files) == ["m.js b"]


def test_the_default_of_a_commonjs_module_is_all_of_it(unused):
    assert unused({"src/m.js": "exports.a = 1;\n", "app/use.mjs": "import m from '../src/m.js';\n"}) == []


@pytest.mark.parametrize("use", ["const go = require('../src/m.js');\ngo();\n", "import go from '../src/m.js';\n", "require('../src/m.js').part;\n"])
def test_a_module_that_is_one_value_is_used_however_it_is_loaded(unused, use):
    assert unused({"src/m.js": "module.exports = go;\n", "app/use.js": use}) == []


def test_a_test_and_a_page_are_uses(unused):
    files = {"src/m.js": "export const a = 1, b = 2, c = 3;\n", "Tests/unit/m.test.js": "import {a} from '../../src/m.js';\n",
             "page.html": "<script src='x.js'></script><SCRIPT type='module'>\nimport {b} from '/src/m.js';\n</SCRIPT\t\n bar>\n"}

    assert unused(files, js_aliases = {"/": "."}) == ["m.js c"]


def test_what_an_entry_exports_or_passes_on_is_used(unused):
    files = {"src/index.js": "export * from './m.js';\nexport default 1;\n", "src/m.js": "export const a = 1;\n", "src/n.js": "export const b = 1;\n"}

    assert unused(files, js_entries = ["src/index.*"]) == ["n.js b"]
    assert unused(files, js_entries = ["src/index.*"], dead_code_allowed = ["b"]) == []


def test_nothing_is_read_without_scripts_to_hold(unused):
    assert unused({"src/a.py": "", "src/a.min.js": "export const a = 1;", "Tests/a.test.js": "export const a = 1;"},
                  design_sources = ["src", "Tests"]) == []
