"""
Extraction of the classes and functions defined in parsed Python files.
"""

import ast
from typing import List, Tuple

from impact_analyzer.models import Class, Function, Relation, RelationType
from impact_analyzer.parser.files import ParsedFile


def get_start_line(node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """
    Get the first line of a definition, including its decorators.

    Args:
        node: Definition of a class or a function.

    Returns:
        Line of the first decorator, or of the definition itself if it has none.
    """
    return node.decorator_list[0].lineno if node.decorator_list else node.lineno


def _map_class_node(parent: str, file: str, node: ast.ClassDef) -> Class:
    """
    Convert a class definition to its graph model.

    Args:
        parent: ID prefix: the module, followed by the outer classes if there are any.
        file: ID of the file that contains the class.
        node: Definition of the class.

    Returns:
        Graph model of the class.
    """
    return Class(
        id=f"{parent}.{node.name}",
        name=node.name,
        file=file,
        start_line=get_start_line(node),
        end_line=node.end_lineno,
    )


def _map_func_node(
    parent: str, file: str, node: ast.FunctionDef | ast.AsyncFunctionDef
) -> Function:
    """
    Convert a function or method definition to its graph model.

    Args:
        parent: ID prefix: the module, followed by the outer classes if there are any.
        file: ID of the file that contains the function.
        node: Definition of the function.

    Returns:
        Graph model of the function.
    """
    return Function(
        id=f"{parent}.{node.name}",
        name=node.name,
        file=file,
        start_line=get_start_line(node),
        end_line=node.end_lineno,
    )


def _extract(parent: str, file: str, node: ast.AST) -> Tuple[List[Class], List[Function]]:
    """
    Collect the definitions found under a node.

    Blocks such as ``if`` and ``try`` are searched too, because they do not change the ID.
    Function bodies are not searched: whatever is inside belongs to the outer function.

    Args:
        parent: ID prefix for the definitions directly under ``node``.
        file: ID of the file that contains the node.
        node: Node to search.

    Returns:
        A pair with the classes and the functions, in source order.
    """
    classes = []
    functions = []

    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(_map_func_node(parent, file, child))
            continue

        child_parent = parent
        if isinstance(child, ast.ClassDef):
            model = _map_class_node(parent, file, child)
            classes.append(model)
            child_parent = model.id
        elif not isinstance(child, (ast.stmt, ast.excepthandler, ast.match_case)):
            continue

        inner_classes, inner_functions = _extract(child_parent, file, child)
        classes.extend(inner_classes)
        functions.extend(inner_functions)

    return classes, functions


def extract_definitions(files: List[ParsedFile]) -> Tuple[List[Class], List[Function]]:
    """
    Extract the classes, methods and functions of all parsed files.

    An ID consists of the module, the class and the name, e.g. ``shop.repo.OrderRepo.save``.

    Args:
        files: Parsed files of the project.

    Returns:
        A pair with the classes and the functions. Methods are among the functions.
    """
    classes = []
    functions = []

    for parsed in files:
        file_classes, file_functions = _extract(parsed.module, parsed.file.id, parsed.tree)
        classes.extend(file_classes)
        functions.extend(file_functions)

    return classes, functions


def extract_containment(classes: List[Class], functions: List[Function]) -> List[Relation]:
    """
    Connect the classes and functions with the file or the class that contains them.

    Args:
        classes: Classes of the project.
        functions: Functions and methods of the project.

    Returns:
        ``CONTAINS`` relations. The source is the ID of the outer class for methods and nested
        classes, and the ID of the file for everything else.
    """
    class_files = {(cls.id, cls.file) for cls in classes}
    pairs = {}

    for definition in [*classes, *functions]:
        parent = definition.id.rpartition(".")[0]
        in_class = (parent, definition.file) in class_files
        pairs[(parent if in_class else definition.file, definition.id)] = None

    return [Relation(RelationType.CONTAINS, source, target) for source, target in pairs]
