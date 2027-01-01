"""
Extraction of the inheritance relations between the classes of a project.
"""

import ast
from typing import Dict, List, Optional

from impact_analyzer.models import Class, Relation, RelationType
from impact_analyzer.parser.definitions import get_start_line
from impact_analyzer.parser.files import ParsedFile
from impact_analyzer.parser.imports import ImportedName


def get_dotted_name(node: ast.expr) -> Optional[str]:
    """
    Get the name of a class or a function as written in the code.

    Type parameters are left out: ``Repo[Order]`` becomes ``Repo``.

    Args:
        node: Expression that refers to the class or the function.

    Returns:
        The name, e.g. ``Base`` or ``repo.Base``, or None if the expression is not a plain
        name, e.g. a function call.
    """
    if isinstance(node, ast.Subscript):
        return get_dotted_name(node.value)

    if isinstance(node, ast.Name):
        return node.id

    if isinstance(node, ast.Attribute):
        parent = get_dotted_name(node.value)
        return f"{parent}.{node.attr}" if parent else None

    return None


def extract_inheritance(
    parsed_files: List[ParsedFile],
    classes: List[Class],
    imports: Dict[str, Dict[str, ImportedName]],
) -> List[Relation]:
    """
    Extract the inheritance relations of all parsed files.

    A base class is searched for next to the class itself, then in its module and then among
    the imported names. Base classes that are not found in the project, such as those from
    external libraries, are left out. So are classes defined inside functions.

    Args:
        parsed_files: Parsed files of the project.
        classes: Classes extracted from the same files.
        imports: Resolved imports of the same files, by module name.

    Returns:
        ``INHERITS`` relations from the ID of a class to the ID of its base class.
    """
    class_ids = {cls.id for cls in classes}
    by_position = {(cls.file, cls.start_line): cls for cls in classes}
    relations = []

    for p_file in parsed_files:
        for node in ast.walk(p_file.tree):
            if not isinstance(node, ast.ClassDef):
                continue

            cls = by_position.get((p_file.file.id, get_start_line(node)))
            if cls is None:
                continue

            for base in node.bases:
                name = get_dotted_name(base)
                if name is None:
                    continue

                first, dot, rest = name.partition(".")
                imported = imports[p_file.module].get(first)
                candidates = [
                    f"{cls.id.rpartition('.')[0]}.{name}",
                    f"{p_file.module}.{name}",
                ]
                if imported:
                    candidates.append(f"{imported.target}{dot}{rest}")

                target = next((c for c in candidates if c in class_ids), None)
                if target:
                    relations.append(Relation(RelationType.INHERITS, cls.id, target))

    return relations
