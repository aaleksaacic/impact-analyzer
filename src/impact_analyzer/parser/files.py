"""
Discovery and parsing of the Python files of a local project.
"""

import ast
import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

from impact_analyzer.models import File, FileError

LOGGER = logging.getLogger(__name__)

SKIPPABLE_DIRECTORIES = {
    ".eggs",
    ".git",
    ".idea",
    ".mypy_cache",
    ".nox",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "env",
    "node_modules",
    "site-packages",
    "venv",
}


@dataclass(frozen=True)
class ParsedFile:
    """
    A successfully parsed Python file.

    Attributes:
        file: Graph model of the file.
        module: Dotted module name, e.g. ``app.db``.
        tree: Syntax tree of the file.
    """

    file: File
    module: str
    tree: ast.Module


def _is_python_file(path: Path) -> bool:
    """
    Check whether a path has the ``.py`` extension.

    Args:
        path: Path to check.

    Returns:
        True if the extension is ``.py``, otherwise False.
    """
    return path.suffix == ".py"


def _get_module_name(file: Path, project_path: Path) -> str:
    """
    Build the dotted module name of a file from its path.

    A leading ``src`` directory is left out, and ``__init__.py`` stands for its package:
    ``src/app/db.py`` becomes ``app.db`` and ``src/app/__init__.py`` becomes ``app``.

    Args:
        file: Path of the Python file, inside ``project_path``.
        project_path: Root directory of the project.

    Returns:
        The dotted module name. For an ``__init__.py`` that belongs to no package, the name
        of the project directory.

    Raises:
        ValueError: If ``file`` is not inside ``project_path``.
    """
    relative = file.relative_to(project_path)
    parts = list(relative.parent.parts)

    if parts and parts[0] == "src":
        parts = parts[1:]
    if relative.stem != "__init__":
        parts.append(relative.stem)

    return ".".join(parts) or project_path.resolve().name


def _should_skip(directory: Path) -> bool:
    """
    Check whether a directory should be left out of the scan.

    Args:
        directory: Directory to check.

    Returns:
        True for a directory listed in ``SKIPPABLE_DIRECTORIES``, a virtual environment with
        any name, or a symbolic link, which could lead to an endless loop.
    """
    return (
        directory.name in SKIPPABLE_DIRECTORIES or
        directory.is_symlink() or
        (directory / "pyvenv.cfg").is_file()
    )


def _discover_files(path: Path) -> List[Path]:
    """
    Find all Python files in a directory and its subdirectories.

    Args:
        path: Directory to search.

    Returns:
        Paths of the Python files, always in the same order.

    Raises:
        OSError: If a directory cannot be read.
    """
    files = []

    for item in sorted(path.iterdir()):
        if item.is_dir():
            if _should_skip(item):
                LOGGER.debug(f"Skipping directory {item}")
                continue

            files.extend(_discover_files(item))

        if item.is_file() and _is_python_file(item):
            files.append(item)

    return files


def _parse_file(file: Path, project_path: Path) -> ParsedFile:
    """
    Read and parse one Python file.

    The file is read as bytes, so that Python itself detects its encoding.

    Args:
        file: Path of the Python file, inside ``project_path``.
        project_path: Root directory of the project.

    Returns:
        The parsed file with its module name and content hash.

    Raises:
        OSError: If the file cannot be read.
        SyntaxError: If the file is not valid Python or its encoding is wrong.
        ValueError: If the file contains null bytes (Python 3.11 only) or is not inside
            ``project_path``.
    """
    content = file.read_bytes()
    tree = ast.parse(content, filename=str(file))
    module = _get_module_name(file, project_path)

    return ParsedFile(
        file=File(
            id=file.relative_to(project_path).as_posix(),
            name=file.name,
            package=module if file.stem == "__init__" else module.rpartition(".")[0],
            content_hash=hashlib.sha256(content).hexdigest(),
        ),
        module=module,
        tree=tree,
    )


def parse_files(project_path: Path) -> Tuple[List[ParsedFile], List[FileError]]:
    """
    Find and parse all Python files of a project.

    Each file is parsed separately. A file that cannot be read or parsed is reported in the
    list of errors and does not stop the others.

    Args:
        project_path: Root directory of the project.

    Returns:
        A pair with the parsed files and the errors.

    Raises:
        NotADirectoryError: If ``project_path`` does not exist or is not a directory.
        OSError: If a directory in the project cannot be read.
    """
    if not project_path.is_dir():
        raise NotADirectoryError(f"Project directory not found: {project_path}")

    LOGGER.info(f"Discovering Python files in {project_path}")
    files = _discover_files(project_path)
    LOGGER.info(f"{len(files)} Python files discovered")

    parsed = []
    errors = []

    for file in files:
        try:
            parsed.append(_parse_file(file, project_path))
        except (OSError, SyntaxError, ValueError) as error:
            LOGGER.warning("Cannot parse %s: %s", file, error)
            errors.append(
                FileError(
                    file=file.relative_to(project_path).as_posix(),
                    line=getattr(error, "lineno", None),
                    message=getattr(error, "msg", None) or str(error),
                )
            )

    return parsed, errors
