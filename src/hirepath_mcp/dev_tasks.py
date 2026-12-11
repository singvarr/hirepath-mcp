"""Developer task entry points, registered in pyproject.toml under [project.scripts].

Run them with uv, e.g. ``uv run lint``. Extra arguments are passed through to the
underlying tool, e.g. ``uv run test -k search`` or ``uv run format --check``.
"""

import subprocess
import sys

# Explicit paths so stray folders in the project root (e.g. a local venv's Lib/) are skipped.
CODE_PATHS = ["src", "tests", "migrations", "dev"]


def _run(*cmd: str) -> None:
    """Run a command with any extra CLI args appended, and exit with its return code."""
    sys.exit(subprocess.call([*cmd, *sys.argv[1:]]))


def lint() -> None:
    _run("flake8", *CODE_PATHS)


def typecheck() -> None:
    # Packages to check are configured in [tool.mypy].
    _run("mypy")


def format() -> None:
    _run("black", *CODE_PATHS)


def test() -> None:
    _run("pytest")
