"""
Extraction of the classes and functions defined in parsed Python files.
"""

import ast
from collections import Counter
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


def _create_id(parent: str, name: str, used: Counter) -> str:
    """
    Create a unique ID of a class or a function.

    Args:
        parent: ID prefix: the module, followed by the outer classes if there are any.
        name: Name of the class or the function.
        used: How many times each full name was already used. It is updated here.

    Returns:
        The full name, e.g. ``shop.repo.OrderRepo``. Every next definition with the same full
        name, such as the setter of a property, also gets its number, e.g. ``shop.Order.price#2``.
    """
    full_name = f"{parent}.{name}"
    used[full_name] += 1
    number = used[full_name]
    return full_name if number == 1 else f"{full_name}#{number}"


def _is_overload(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """
    Check whether a function is only a signature for type checkers, marked with ``@overload``.
    """
    return any(
        (isinstance(decorator, ast.Name) and decorator.id == "overload")
        or (isinstance(decorator, ast.Attribute) and decorator.attr == "overload")
        for decorator in node.decorator_list
    )


def _map_class_node(class_id: str, file: str, node: ast.ClassDef) -> Class:
    """
    Convert a class definition to its graph model.

    Args:
        class_id: ID of the class.
        file: ID of the file that contains the class.
        node: Definition of the class.

    Returns:
        Graph model of the class.
    """
    return Class(
        id=class_id,
        name=node.name,
        file=file,
        start_line=get_start_line(node),
        end_line=node.end_lineno,
    )


def _map_func_node(
    function_id: str, file: str, node: ast.FunctionDef | ast.AsyncFunctionDef
) -> Function:
    """
    Convert a function or method definition to its graph model.

    Args:
        function_id: ID of the function.
        file: ID of the file that contains the function.
        node: Definition of the function.

    Returns:
        Graph model of the function.
    """
    return Function(
        id=function_id,
        name=node.name,
        file=file,
        start_line=get_start_line(node),
        end_line=node.end_lineno,
    )


def _extract(
    parent: str, file: str, node: ast.AST, used: Counter
) -> Tuple[List[Class], List[Function]]:
    """
    Collect the definitions found under a node.

    Blocks such as ``if`` and ``try`` are searched too, because they do not change the ID.
    Function bodies are not searched: whatever is inside belongs to the outer function.
    Signatures marked with ``@overload`` are left out.

    Args:
        parent: ID prefix for the definitions directly under ``node``.
        file: ID of the file that contains the node.
        node: Node to search.
        used: How many times each full name was already used.

    Returns:
        A pair with the classes and the functions, in source order.
    """
    classes = []
    functions = []

    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not _is_overload(child):
                function_id = _create_id(parent, child.name, used)
                functions.append(_map_func_node(function_id, file, child))
            continue

        child_parent = parent
        if isinstance(child, ast.ClassDef):
            model = _map_class_node(_create_id(parent, child.name, used), file, child)
            classes.append(model)
            child_parent = model.id
        elif not isinstance(child, (ast.stmt, ast.excepthandler, ast.match_case)):
            continue

        inner_classes, inner_functions = _extract(child_parent, file, child, used)
        classes.extend(inner_classes)
        functions.extend(inner_functions)

    return classes, functions


def extract_definitions(files: List[ParsedFile]) -> Tuple[List[Class], List[Function]]:
    """
    Extract the classes, methods and functions of all parsed files.

    An ID consists of the module, the class and the name, e.g. ``shop.repo.OrderRepo.save``.
    If several definitions have the same full name, the first one keeps it and the others also
    get their number, e.g. ``shop.repo.OrderRepo.save#2``.

    Args:
        files: Parsed files of the project.

    Returns:
        A pair with the classes and the functions. Methods are among the functions.
    """
    classes = []
    functions = []
    used = Counter()

    for parsed in files:
        file_classes, file_functions = _extract(parsed.module, parsed.file.id, parsed.tree, used)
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
    relations = []

    for definition in [*classes, *functions]:
        parent = definition.id.rpartition(".")[0]
        in_class = (parent, definition.file) in class_files
        source = parent if in_class else definition.file
        relations.append(Relation(RelationType.CONTAINS, source, definition.id))

    return relations
