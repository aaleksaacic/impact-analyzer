"""
Resolution of the calls between the functions of a project.
"""

import ast
from typing import Dict, Iterable, Iterator, List, Optional, Set, Tuple

from impact_analyzer.models import Class, Function, Relation, RelationType
from impact_analyzer.parser.definitions import get_start_line
from impact_analyzer.parser.files import ParsedFile
from impact_analyzer.parser.imports import ImportedName
from impact_analyzer.parser.inheritance import get_dotted_name

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda
Scope = Dict[str, bool]


def _get_body(node: FunctionNode) -> List[ast.AST]:
    """
    Get the body of a function or a lambda as a list of nodes.
    """
    return [node.body] if isinstance(node, ast.Lambda) else node.body


def _get_scope(func: FunctionNode) -> Scope:
    """
    Collect the names bound inside a function, without those bound in nested functions.

    Such names hide the definitions and imports of the module, so a call of a parameter named
    ``save`` is not a call of the function ``save``.

    Args:
        func: Function to search.

    Returns:
        The bound names. A name that is both imported and assigned counts as imported.
    """
    args = func.args
    params = [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]
    bound = {param.arg for param in params if param}
    imported = set()
    global_names = set()

    pending = list(_get_body(func))
    while pending:
        node = pending.pop()

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
            continue
        if isinstance(node, ast.Lambda):
            continue

        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            bound.add(node.id)
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name:
            bound.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            bound.add(node.rest)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            imported.update(a.asname or a.name.partition(".")[0] for a in node.names)
        elif isinstance(node, ast.Global):
            global_names.update(node.names)

        pending.extend(ast.iter_child_nodes(node))

    return {name: name in imported for name in (bound | imported) - global_names}


def _find_calls(nodes: Iterable[ast.AST], scope: Scope) -> Iterator[Tuple[ast.Call, Scope]]:
    """
    Find all calls in the given nodes, including those in nested functions.

    Args:
        nodes: Nodes to search.
        scope: Names bound in the functions around the nodes.

    Yields:
        Each call with the names bound at its place.
    """
    for node in nodes:
        if isinstance(node, ast.Call):
            yield node, scope

        if isinstance(node, FunctionNode):
            yield from _find_calls([*getattr(node, "decorator_list", []), node.args], scope)
            yield from _find_calls(_get_body(node), {**scope, **_get_scope(node)})
        else:
            yield from _find_calls(ast.iter_child_nodes(node), scope)


def _follow_reexport(target: str, imports: Dict[str, Dict[str, ImportedName]]) -> str:
    """
    Replace a name accessed through a module that only imports it with its definition.

    For example, ``shop.save`` becomes ``shop.repo.save`` if ``shop/__init__.py`` contains
    ``from .repo import save``.

    Args:
        target: Full dotted name.
        imports: Resolved imports of all project modules, by module name.

    Returns:
        The name of the definition, or ``target`` itself if it is not re-exported.
    """
    parts = target.split(".")

    for end in range(len(parts) - 1, 0, -1):
        module = ".".join(parts[:end])
        if module in imports:
            imported = imports[module].get(parts[end])
            return ".".join([imported.target, *parts[end + 1 :]]) if imported else target

    return target


def _resolve_call(
    call: ast.Call,
    scope: Scope,
    module: str,
    imports: Dict[str, Dict[str, ImportedName]],
    class_ids: Set[str],
    function_ids: Set[str],
) -> Optional[str]:
    """
    Find the project function that a call runs.

    Args:
        call: Call to resolve.
        scope: Names bound in the functions around the call.
        module: Module that contains the call.
        imports: Resolved imports of all project modules, by module name.
        class_ids: IDs of all classes of the project.
        function_ids: IDs of all functions of the project.

    Returns:
        ID of the called function, or of ``__init__`` if the call creates an object. None if
        the target is not found in the project or the class does not define ``__init__``.
    """
    name = get_dotted_name(call.func)
    if name is None:
        return None

    first, dot, rest = name.partition(".")
    if scope.get(first) is False:
        return None

    candidates = []
    if first not in scope:
        candidates.append(f"{module}.{name}")
    imported = imports[module].get(first)
    if imported:
        target = f"{imported.target}{dot}{rest}"
        candidates.extend([target, _follow_reexport(target, imports)])

    for candidate in candidates:
        if candidate in function_ids:
            return candidate
        if candidate in class_ids:
            init = f"{candidate}.__init__"
            return init if init in function_ids else None

    return None


def resolve_calls(
    parsed_files: List[ParsedFile],
    classes: List[Class],
    functions: List[Function],
    imports: Dict[str, Dict[str, ImportedName]],
) -> List[Relation]:
    """
    Resolve the calls made in the functions of all parsed files.

    Supported are calls by name, calls through a module and the creation of objects. Calls
    that are not found in the project are left out, and so are calls on objects, such as
    ``self.save()``, and calls outside functions. Calls in a nested function belong to the
    outer one.

    Args:
        parsed_files: Parsed files of the project.
        classes: Classes extracted from the same files.
        functions: Functions extracted from the same files.
        imports: Resolved imports of the same files, by module name.

    Returns:
        ``CALLS`` relations from the ID of a function to the ID of the function it calls, one
        for each pair, with the lines of all its calls.
    """
    class_ids = {cls.id for cls in classes}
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

            for call, scope in _find_calls(node.body, _get_scope(node)):
                target = _resolve_call(call, scope, p_file.module, imports, class_ids, function_ids)
                if target:
                    lines.setdefault((func.id, target), set()).add(call.lineno)

    return [
        Relation(RelationType.CALLS, source, target, tuple(sorted(call_lines)))
        for (source, target), call_lines in lines.items()
    ]
