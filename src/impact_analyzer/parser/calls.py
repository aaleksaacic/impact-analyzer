"""
Resolution of the calls between the functions of a project.
"""

import ast
from typing import Dict, List, Optional, Set, Tuple

from impact_analyzer.models import Class, Function, Relation, RelationType
from impact_analyzer.parser.definitions import get_start_line
from impact_analyzer.parser.files import ParsedFile
from impact_analyzer.parser.imports import ImportedName
from impact_analyzer.parser.type_resolver import Scope, TypeResolver, walk_scoped


def _is_super(node: ast.expr) -> bool:
    """
    Check whether an expression is a call of ``super``.
    """
    return (
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "super"
    )


def _resolve_super(call: ast.Call, name: str, scope: Scope, types: TypeResolver) -> Optional[str]:
    """
    Find the parent method that is called through ``super()``.

    Args:
        call: The call of ``super``, with or without arguments.
        name: Name of the called method.
        scope: Scope of the call.
        types: Resolver of names and types.

    Returns:
        ID of the method, or None if no parent in the project defines it.
    """
    if scope.owner is None:
        return None

    after = types.resolve_name(call.args[0], scope) if call.args else scope.owner
    return types.find_method(scope.owner, name, after=after) if after else None


def _resolve_call(
    call: ast.Call, scope: Scope, types: TypeResolver, function_ids: Set[str]
) -> Optional[str]:
    """
    Find the project function that a call runs.

    Args:
        call: Call to resolve.
        scope: Scope of the call.
        types: Resolver of names and types.
        function_ids: IDs of all functions of the project.

    Returns:
        ID of the called function, or of ``__init__`` if the call creates an object. None if
        the target cannot be determined or the class does not define ``__init__``.
    """
    func = call.func

    if isinstance(func, ast.Attribute):
        if _is_super(func.value):
            return _resolve_super(func.value, func.attr, scope, types)

        owner = types.infer_type(func.value, scope)
        if owner:
            return types.find_method(owner, func.attr)

    created = types.resolve_created_class(call, scope)
    target = f"{created}.__init__" if created else types.resolve_name(func, scope)
    return target if target in function_ids else None


def resolve_calls(
    parsed_files: List[ParsedFile],
    classes: List[Class],
    functions: List[Function],
    imports: Dict[str, Dict[str, ImportedName]],
    inheritance: List[Relation],
) -> List[Relation]:
    """
    Resolve the calls made in the functions of all parsed files.

    Supported are calls by name, calls through a module, the creation of objects and calls of
    methods through ``self``, ``super()``, variables and class fields. Calls whose target
    cannot be determined are left out, and so are calls outside functions. Calls in a nested
    function belong to the outer one.

    Args:
        parsed_files: Parsed files of the project.
        classes: Classes extracted from the same files.
        functions: Functions extracted from the same files.
        imports: Resolved imports of the same files, by module name.
        inheritance: ``INHERITS`` relations between the classes.

    Returns:
        ``CALLS`` relations from the ID of a function to the ID of the function it calls, one
        for each pair, with the lines of all its calls.
    """
    types = TypeResolver(parsed_files, classes, functions, imports, inheritance)
    function_ids = {func.id for func in functions}
    by_position = {(func.file, func.start_line): func for func in functions}
    lines: Dict[Tuple[str, str], Set[int]] = {}

    for p_file in parsed_files:
        for node in ast.walk(p_file.tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue

            func = by_position.get((p_file.file.id, get_start_line(node)))
            if func is None:
                continue

            function_scope = types.create_function_scope(node, func.id, p_file.module)
            for child, scope in walk_scoped(node.body, function_scope):
                if not isinstance(child, ast.Call):
                    continue

                target = _resolve_call(child, scope, types, function_ids)
                if target:
                    line = child.func.end_lineno
                    lines.setdefault((func.id, target), set()).add(line)

    return [
        Relation(RelationType.CALLS, source, target, tuple(sorted(call_lines)))
        for (source, target), call_lines in lines.items()
    ]
