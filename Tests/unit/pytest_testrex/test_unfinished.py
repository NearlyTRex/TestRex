# Third-party imports
import pytest

# Local imports
from pytest_testrex import settings, unfinished


###########################################################
# Unfinished work
###########################################################

# What is found in one source file, without its path
@pytest.fixture
def found_in(write_file, tmp_path):
    def find(name, text):
        write_file("src/" + name, text)
        loaded = settings.from_table({"design_sources": ["src"]}, str(tmp_path))
        return [found.removeprefix(f"src/{name}:") for found in unfinished.unfinished(loaded)]
    return find


@pytest.mark.parametrize("comment, said", [
    ("TODO handle dates", "TODO"), ("FIXME", "FIXME"), ("Sorted, XXX: by what?", "XXX"), ("Works. HACK(sam) for now", "HACK"),
    ("rest of the function unchanged", "rest of the function unchanged"), ("... existing code ...", "... existing"),
    ("your code here", "your code here"), ("Parsing logic goes here", "logic goes here"), ("Not yet implemented", "Not yet implemented"),
    ("In a real application this would retry", "In a real application"), ("Omitted for brevity", "Omitted for brevity"),
])
def test_a_comment_that_says_something_is_missing_is_found(found_in, comment, said):
    assert found_in("a.py", f"A = 1\n# {comment}\n") == [f"2: says {said!r}"]


@pytest.mark.parametrize("comment", [
    "Leaves out TODO and SKIP lines", "The rest of the file is its body", "Unchanged files are skipped", "A placeholder in the SQL",
    "Hackathon entries", "Returns NotImplemented for another type",
])
def test_prose_about_such_things_is_not(found_in, comment):
    assert found_in("a.py", f"# {comment}\nA = 1\n") == []


@pytest.mark.parametrize("name, text", [
    ("a.cpp", "int a;\n/* First.\n * TODO: the rest */\n"), ("a.js", "let a;\n\n// TODO\n"), ("a.ts", "let a: string;\n\n/* TODO */\n"),
    ("a.lua", "local a\n\n-- TODO\n"),
])
def test_every_languages_comments_are_read(found_in, name, text):
    assert found_in(name, text) == ["3: says 'TODO'"]


@pytest.mark.parametrize("name", ["a.js", "a.py"])
def test_a_string_is_not_a_comment(found_in, name):
    assert found_in(name, 'title = "TODO: buy milk"\n') == []


def test_a_docstring_is_read_at_the_line_that_says_it(found_in):
    assert found_in("a.py", 'def f():\n    """Do it.\n\n    TODO: more\n    """\n    return 1\n') == ["4: says 'TODO'"]


@pytest.mark.parametrize("body", ["pass", "...", '"""Later."""'])
def test_a_function_without_a_body_is_found(found_in, body):
    assert found_in("a.py", f"def f():\n    {body}\n") == ["1: f has no body"]


def test_a_method_without_a_body_is_found_unless_it_overrides_one(found_in):
    text = "class A:\n    def f(self):\n        pass\n\nclass B(A):\n    def f(self):\n        pass\n"

    assert found_in("a.py", text) == ["2: f has no body"]


def test_a_decorated_function_may_be_empty(found_in):
    assert found_in("a.py", "import typing\n@typing.overload\ndef f(): ...\n") == []


def test_what_raises_not_implemented_is_found_unless_it_is_abstract(found_in):
    text = """\
        import abc
        class A(abc.ABC):
            @abc.abstractmethod
            def f(self):
                raise NotImplementedError

            def g(self, a):
                if a:
                    raise NotImplementedError("g")
                raise ValueError(a)

            def h(self):
                try:
                    return 1
                except KeyError:
                    raise
        """

    assert found_in("a.py", text) == ["9: g raises NotImplementedError"]


@pytest.mark.parametrize("name, text", [
    ("a.cpp", 'void f() {\n  throw std::logic_error("Not implemented");\n}\n'),
    ("a.cc", 'void f() {\n  assert(false && "unimplemented");\n}\n'),
    ("a.js", 'function f() {\n  throw new Error("f is not yet implemented");\n}\n'),
    ("a.lua", 'function f()\n  error("not implemented")\nend\n'),
])
def test_a_failure_that_says_it_is_not_implemented_is_found(found_in, name, text):
    found = found_in(name, text)

    assert len(found) == 1
    assert found[0].startswith("2: says ")


def test_a_message_that_is_only_text_is_not(found_in):
    assert found_in("a.js", 'const NAMES = {501: "Not Implemented"};\nlog("not implemented");\n') == []
