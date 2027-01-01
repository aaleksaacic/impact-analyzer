"""
Resolution of the names that parsed Python files import.
"""

import ast
import logging
from dataclasses import dataclass
from typing import Dict, List, Optional, Set

from impact_analyzer.models import Relation, RelationType
from impact_analyzer.parser.definitions import extract_definitions
from impact_analyzer.parser.files import ParsedFile

LOGGER = logging.getLogger(__name__)

MAX_IMPORT_STEPS = 20


@dataclass(frozen=True)
class ImportedName:
    """
    What an imported name points to.

    Attributes:
        target: Full dotted name, e.g. ``shop.repo.OrderRepo``.
        external: True if the target is not part of the project.
    """

    target: str
    external: bool


@dataclass(frozen=True)
class _Import:
    """
    An import as written in the code, with a relative module already made absolute.

    Attributes:
        module: Dotted name of the imported module.
        name: Name taken from the module, or None if the module itself is imported.
    """

    module: str
    name: Optional[str] = None

    @property
    def target(self) -> str:
        """
        Full dotted name of what is imported.
        """
        return ".".join(part for part in (self.module, self.name) if part)


def _strip_src(module: str) -> str:
    """
    Leave out a leading ``src``, as is done in the names of the project modules.

    Args:
        module: Absolute module name as written in an import.

    Returns:
        The module name without the leading ``src``.
    """
    return module.removeprefix("src.")


def _get_base_module(node: ast.ImportFrom, package: str) -> Optional[str]:
    """
    Get the absolute name of the module that a ``from`` import reads from.

    Args:
        node: The ``from`` import.
        package: Package of the file that contains the import.

    Returns:
        The absolute module name, or None if a relative import goes above the top package.
    """
    if node.level == 0:
        return "" if node.module == "src" else _strip_src(node.module)

    parts = package.split(".") if package else []
    parents = node.level - 1
    if parents > len(parts):
        return None

    parts = parts[: len(parts) - parents]
    if node.module:
        parts.append(node.module)

    return ".".join(parts)


def _collect_imports(parsed: ParsedFile) -> Dict[str, _Import]:
    """
    Collect the imports of one file, without following them.

    Imports inside functions and blocks are included. If a name is imported more than once,
    the outermost import wins, and among equals the first one, e.g. the one in ``try`` and not
    the one in ``except``.

    Args:
        parsed: File to search.

    Returns:
        The imports by the name used in the file.
    """
    imports = {}

    for node in ast.walk(parsed.tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    imports.setdefault(alias.asname, _Import(_strip_src(alias.name)))
                else:
                    top = alias.name.partition(".")[0]
                    imports.setdefault(top, _Import(top))

        elif isinstance(node, ast.ImportFrom):
            base = _get_base_module(node, parsed.file.package)
            if base is None:
                LOGGER.warning(
                    "Relative import above the top package: %s:%s", parsed.file.id, node.lineno
                )
                continue

            for alias in node.names:
                if alias.name == "*":
                    LOGGER.debug("Skipping star import: %s:%s", parsed.file.id, node.lineno)
                    continue

                imports.setdefault(alias.asname or alias.name, _Import(base, alias.name))

    return imports


def _follow(
    start: _Import,
    imports: Dict[str, Dict[str, _Import]],
    definitions: Set[str],
) -> _Import:
    """
    Follow an import through the modules that only pass the name on.

    Args:
        start: Import to follow.
        imports: Imports of all project modules, by module name.
        definitions: IDs of all classes and functions of the project.

    Returns:
        The last import in the chain, which points to the definition. If the chain is longer
        than ``MAX_IMPORT_STEPS``, e.g. because it is circular, ``start`` itself.
    """
    current = start

    for _ in range(MAX_IMPORT_STEPS + 1):
        if current.name is None or current.target in definitions:
            return current

        following = imports.get(current.module, {}).get(current.name)
        if following is None or following == current:
            return current

        current = following

    LOGGER.warning("Import chain is circular or too long: %s", start.target)
    return start


def resolve_imports(files: List[ParsedFile]) -> Dict[str, Dict[str, ImportedName]]:
    """
    Resolve the imported names of all parsed files.

    Names re-exported by another module, usually an ``__init__.py``, are followed to their
    definition. Star imports are left out.

    Args:
        files: Parsed files of the project.

    Returns:
        For each module, the names used in the file and what they point to. For example,
        ``from .repo import OrderRepo as Repo`` in ``shop.service`` gives
        ``{"shop.service": {"Repo": ImportedName("shop.repo.OrderRepo", external=False)}}``.
    """
    imports = {parsed.module: _collect_imports(parsed) for parsed in files}
    project_names = {module.partition(".")[0] for module in imports}
    project_names.add("src")

    classes, functions = extract_definitions(files)
    definitions = {definition.id for definition in [*classes, *functions]}

    resolved = {}
    for module, module_imports in imports.items():
        resolved[module] = {}
        for name, imported in module_imports.items():
            target = _follow(imported, imports, definitions).target
            resolved[module][name] = ImportedName(
                target=target,
                external=target.partition(".")[0] not in project_names,
            )

    return resolved


def extract_imports(files: List[ParsedFile]) -> List[Relation]:
    """
    Extract the import relations between the files of a project.

    Each import leads to the file it names, e.g. to an ``__init__.py`` and not to the file
    whose names it re-exports. Star imports are included, external modules are left out.

    Args:
        files: Parsed files of the project.

    Returns:
        ``IMPORTS`` relations from the ID of a file to the ID of the file it imports, one for
        each pair.
    """
    file_ids = {parsed.module: parsed.file.id for parsed in files}
    pairs = {}

    for parsed in files:
        for node in ast.walk(parsed.tree):
            targets = []
            if isinstance(node, ast.Import):
                targets = [file_ids.get(_strip_src(alias.name)) for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = _get_base_module(node, parsed.file.package)
                if base is None:
                    continue
                targets = [
                    file_ids.get(_Import(base, alias.name).target) or file_ids.get(base)
                    for alias in node.names
                ]

            for target in targets:
                if target and target != parsed.file.id:
                    pairs[(parsed.file.id, target)] = None

    return [Relation(RelationType.IMPORTS, source, target) for source, target in pairs]
