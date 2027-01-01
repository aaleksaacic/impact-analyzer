"""
Entry point of the parser.
"""

import logging
from pathlib import Path

from impact_analyzer.models import ScanResult
from impact_analyzer.parser.calls import resolve_calls
from impact_analyzer.parser.definitions import extract_containment, extract_definitions
from impact_analyzer.parser.files import parse_files
from impact_analyzer.parser.imports import extract_imports, resolve_imports
from impact_analyzer.parser.inheritance import extract_inheritance

LOGGER = logging.getLogger(__name__)


def scan_project(project_path: Path) -> ScanResult:
    """
    Parse all Python files of a project and extract its code graph.

    Args:
        project_path: Root directory of the project.

    Returns:
        The files, classes, functions and relations of the project, the calls that could not
        be connected, and the files that could not be parsed.

    Raises:
        NotADirectoryError: If ``project_path`` does not exist or is not a directory.
        OSError: If a directory in the project cannot be read.
    """
    parsed_files, errors = parse_files(project_path)
    classes, functions = extract_definitions(parsed_files)
    imports = resolve_imports(parsed_files)
    inheritance = extract_inheritance(parsed_files, classes, imports)
    calls, unresolved_calls = resolve_calls(parsed_files, classes, functions, imports, inheritance)

    LOGGER.info(
        "%s classes, %s functions, %s calls and %s unresolved calls found",
        len(classes),
        len(functions),
        len(calls),
        len(unresolved_calls),
    )

    return ScanResult(
        files=[parsed.file for parsed in parsed_files],
        classes=classes,
        functions=functions,
        relations=[
            *extract_containment(classes, functions),
            *extract_imports(parsed_files),
            *inheritance,
            *calls,
        ],
        unresolved_calls=unresolved_calls,
        errors=errors,
    )
