# Imports
import subprocess


# The function behind a pytest fixture, to call it outside a test session
def unwrap(fixture):
    return getattr(fixture, "__wrapped__", None) or fixture.__pytest_wrapped__.obj


# Run git in a directory, with an identity to commit under
def git(directory, *arguments):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *arguments], cwd = directory, check = True, capture_output = True)
