"""
Resolution of names, variables and class fields to the classes and functions of a project.
"""

import ast
from dataclasses import dataclass, field, replace
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

from impact_analyzer.models import Class, Function, Relation, RelationType
from impact_analyzer.parser.definitions import get_start_line
from impact_analyzer.parser.files import ParsedFile
from impact_analyzer.parser.imports import ImportedName
from impact_analyzer.parser.inheritance import get_dotted_name

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda

IMPLICIT_CLASS_METHODS = {"__new__", "__init_subclass__", "__class_getitem__"}
UNION_TYPES = {"Optional", "Union"}
WRAPPER_TYPES = {"Annotated", "ClassVar", "Final"}


@dataclass(eq=False)
class Variable:
    """
    What is known about a variable or a class field.

    Attributes:
        values: Assigned expressions and the scopes they are evaluated in. The expression is
            None if the value is not known, e.g. for a loop variable.
        annotation: Type annotation and the scope it is evaluated in.
        is_param: True if the variable is a parameter of a function.
        is_imported: True if the name is imported inside the function.
        owner: ID of the class, if the variable is ``self`` or ``cls``.
        is_class: True if the variable is ``cls``, which holds the class and not an object.
    """

    values: List[Tuple[Optional[ast.expr], "Scope"]] = field(default_factory=list)
    annotation: Optional[Tuple[ast.expr, "Scope"]] = None
    is_param: bool = False
    is_imported: bool = False
    owner: Optional[str] = None
    is_class: bool = False


@dataclass(frozen=True, eq=False)
class Scope:
    """
    Names visible at one place in the code.

    Attributes:
        module: Module that contains the code.
        variables: Names bound in the functions around the code. They hide the names of the
            module.
        owner: ID of the class whose method contains the code.
    """

    module: str
    variables: Dict[str, Variable] = field(default_factory=dict)
    owner: Optional[str] = None


def _get_body(node: FunctionNode) -> List[ast.AST]:
    """
    Get the body of a function or a lambda as a list of nodes.
    """
    return [node.body] if isinstance(node, ast.Lambda) else node.body


def _walk_own(nodes: Iterable[ast.AST]) -> Iterator[ast.AST]:
    """
    Walk the nodes without entering nested functions and classes.

    Args:
        nodes: Nodes to walk, usually the body of a function, a class or a module.

    Yields:
        Each node, a parent always before its children. Nested definitions are included, but
        their content is not.
    """
    for node in nodes:
        yield node
        if not isinstance(node, (FunctionNode, ast.ClassDef)):
            yield from _walk_own(ast.iter_child_nodes(node))


def walk_scoped(nodes: Iterable[ast.AST], scope: Scope) -> Iterator[Tuple[ast.AST, Scope]]:
    """
    Walk the nodes, including the content of nested functions and classes.

    Args:
        nodes: Nodes to walk.
        scope: Scope of the nodes.

    Yields:
        Each node with its scope, a parent always before its children.
    """
    for node in nodes:
        yield node, scope

        if isinstance(node, FunctionNode):
            yield from walk_scoped([*getattr(node, "decorator_list", []), node.args], scope)
            yield from walk_scoped(_get_body(node), _create_scope(node, scope))
        elif isinstance(node, ast.ClassDef):
            yield from walk_scoped(ast.iter_child_nodes(node), replace(scope, owner=None))
        else:
            yield from walk_scoped(ast.iter_child_nodes(node), scope)


def _get_assignments(
    node: ast.AST,
) -> List[Tuple[ast.expr, Optional[ast.expr], Optional[ast.expr]]]:
    """
    Get the targets of an assignment with their value and annotation.

    Args:
        node: Any node.

    Returns:
        The target, value and annotation of each assignment. Empty if the node is not an
        assignment.
    """
    if isinstance(node, ast.Assign):
        return [(target, node.value, None) for target in node.targets]
    if isinstance(node, ast.AnnAssign):
        return [(node.target, node.value, node.annotation)]
    if isinstance(node, ast.NamedExpr):
        return [(node.target, node.value, None)]
    return []


def _collect_variables(
    nodes: Iterable[Tuple[ast.AST, Scope]],
    variables: Dict[str, Variable],
    owner: Optional[str] = None,
) -> None:
    """
    Collect the assigned variables, or the assigned fields of a class.

    Args:
        nodes: Nodes to search with their scopes, a parent always before its children.
        variables: Variables found so far, by name. The new ones are added here.
        owner: ID of the class whose fields are collected through ``self`` or ``cls``. None
            to collect plain variables.
    """
    handled = set()

    def add(
        target: ast.expr,
        value: Optional[ast.expr],
        annotation: Optional[ast.expr],
        scope: Scope,
    ) -> None:
        if owner is None:
            name = target.id if isinstance(target, ast.Name) else None
        else:
            name = None
            if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
                base = scope.variables.get(target.value.id)
                if base and base.owner == owner:
                    name = target.attr
        if name is None:
            return

        variable = variables.setdefault(name, Variable())
        if annotation:
            variable.annotation = (annotation, scope)
        if value or not annotation:
            variable.values.append((value, scope))

    for node, scope in nodes:
        for target, value, annotation in _get_assignments(node):
            if isinstance(target, (ast.Name, ast.Attribute)):
                handled.add(target)
                add(target, value, annotation, scope)

        if isinstance(node, (ast.Name, ast.Attribute)):
            if not isinstance(node.ctx, ast.Load) and node not in handled:
                add(node, None, None, scope)


def _mark_unknown(variables: Dict[str, Variable], names: Iterable[str], scope: Scope) -> None:
    """
    Record that the variables also get values that are not followed.
    """
    for name in names:
        variables.setdefault(name, Variable()).values.append((None, scope))


def _create_scope(func: FunctionNode, outer: Scope) -> Scope:
    """
    Create the scope of a function body.

    Args:
        func: Function that opens the scope.
        outer: Scope around the function.

    Returns:
        Scope with the names of the outer functions and the names bound in this one.
    """
    own: Dict[str, Variable] = {}
    scope = Scope(outer.module, {}, outer.owner)
    nodes = list(_walk_own(_get_body(func)))

    args = func.args
    for param in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
        annotation = (param.annotation, outer) if param.annotation else None
        own[param.arg] = Variable(annotation=annotation, is_param=True)
    for param in [args.vararg, args.kwarg]:
        if param:
            own[param.arg] = Variable(is_param=True)

    _collect_variables(((node, scope) for node in nodes), own)

    shared = set()
    for node in nodes:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            _mark_unknown(own, [node.name], scope)
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name:
            _mark_unknown(own, [node.name], scope)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            _mark_unknown(own, [node.rest], scope)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                name = alias.asname or alias.name.partition(".")[0]
                own.setdefault(name, Variable()).is_imported = True
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            shared.update(node.names)

    for node in ast.walk(func):
        if isinstance(node, ast.Nonlocal):
            _mark_unknown(own, (name for name in node.names if name in own), scope)

    scope.variables.update(outer.variables)
    scope.variables.update({name: var for name, var in own.items() if name not in shared})
    return scope


def _is_none(node: Optional[ast.expr]) -> bool:
    """
    Check whether an expression is the constant ``None``.
    """
    return isinstance(node, ast.Constant) and node.value is None


class TypeResolver:
    """
    Finds the project classes and functions that the expressions in the code refer to.

    A type that cannot be determined is never guessed: the result is then None.
    """

    def __init__(
        self,
        parsed_files: List[ParsedFile],
        classes: List[Class],
        functions: List[Function],
        imports: Dict[str, Dict[str, ImportedName]],
        inheritance: List[Relation],
    ):
        """
        Collect the module variables and the class fields of the project.

        Args:
            parsed_files: Parsed files of the project.
            classes: Classes extracted from the same files.
            functions: Functions extracted from the same files.
            imports: Resolved imports of the same files, by module name.
            inheritance: ``INHERITS`` relations between the classes.
        """
        self._imports = imports
        self._class_ids = {cls.id for cls in classes}
        self._function_ids = {func.id for func in functions}
        self._parents: Dict[str, List[str]] = {}
        self._mro: Dict[str, List[str]] = {}
        self._types: Dict[Variable, Optional[str]] = {}
        self._module_variables: Dict[str, Dict[str, Variable]] = {}
        self._fields: Dict[str, Dict[str, Variable]] = {cls.id: {} for cls in classes}

        for relation in inheritance:
            if relation.type == RelationType.INHERITS:
                parents = self._parents.setdefault(relation.source, [])
                if relation.target not in parents:
                    parents.append(relation.target)

        by_position = {(cls.file, cls.start_line): cls for cls in classes}
        for p_file in parsed_files:
            self._collect_module_variables(p_file)
            for node in ast.walk(p_file.tree):
                if isinstance(node, ast.ClassDef):
                    cls = by_position.get((p_file.file.id, get_start_line(node)))
                    if cls:
                        self._collect_fields(cls.id, node, p_file.module)

    def _collect_module_variables(self, p_file: ParsedFile) -> None:
        """
        Collect the variables assigned at the top level of a module.
        """
        scope = Scope(p_file.module)
        variables = self._module_variables.setdefault(p_file.module, {})
        _collect_variables(((node, scope) for node in _walk_own(p_file.tree.body)), variables)

        for node in ast.walk(p_file.tree):
            if isinstance(node, ast.Global):
                _mark_unknown(variables, node.names, scope)

    def _collect_fields(self, class_id: str, node: ast.ClassDef, module: str) -> None:
        """
        Collect the fields assigned in the body of a class and in its methods.
        """
        scope = Scope(module)
        fields = self._fields[class_id]
        body = list(_walk_own(node.body))
        _collect_variables(((child, scope) for child in body), fields)

        for method in body:
            if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                method_scope = self.create_function_scope(
                    method, f"{class_id}.{method.name}", module
                )
                _collect_variables(walk_scoped(method.body, method_scope), fields, class_id)

    def create_function_scope(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef, function_id: str, module: str
    ) -> Scope:
        """
        Create the scope of a function or a method of the project.

        Args:
            node: Definition of the function.
            function_id: ID of the function.
            module: Module that contains the function.

        Returns:
            Scope of the function body. In a method, the first parameter is an object of the
            class, or the class itself if the method is a class method.
        """
        parent = function_id.rpartition(".")[0]
        owner = parent if parent in self._class_ids else None
        scope = _create_scope(node, Scope(module, owner=owner))

        decorators = {get_dotted_name(decorator) for decorator in node.decorator_list}
        params = [*node.args.posonlyargs, *node.args.args]
        if owner and params and "staticmethod" not in decorators:
            first = scope.variables[params[0].arg]
            first.owner = owner
            first.is_class = "classmethod" in decorators or node.name in IMPLICIT_CLASS_METHODS

        return scope

    def _follow_reexport(self, target: str) -> str:
        """
        Replace a name accessed through a module that only imports it with its definition.

        For example, ``shop.save`` becomes ``shop.repo.save`` if ``shop/__init__.py`` contains
        ``from .repo import save``.

        Args:
            target: Full dotted name.

        Returns:
            The name of the definition, or ``target`` itself if it is not re-exported.
        """
        parts = target.split(".")

        for end in range(len(parts) - 1, 0, -1):
            module = ".".join(parts[:end])
            if module in self._imports:
                imported = self._imports[module].get(parts[end])
                return ".".join([imported.target, *parts[end + 1 :]]) if imported else target

        return target

    def resolve_name(self, node: ast.expr, scope: Scope) -> Optional[str]:
        """
        Find the class or the function that a plain or dotted name refers to.

        Args:
            node: Expression with the name, e.g. ``save`` or ``repo.save``.
            scope: Scope of the expression.

        Returns:
            ID of the class or the function, or None if it is not found in the project.
        """
        name = get_dotted_name(node)
        if name is None:
            return None

        first, dot, rest = name.partition(".")
        local = scope.variables.get(first)
        if local and not local.is_imported:
            return None

        candidates = []
        if local is None:
            candidates.append(f"{scope.module}.{name}")
        imported = self._imports[scope.module].get(first)
        if imported:
            target = f"{imported.target}{dot}{rest}"
            candidates.extend([target, self._follow_reexport(target)])

        return next(
            (c for c in candidates if c in self._function_ids or c in self._class_ids), None
        )

    def resolve_created_class(self, call: ast.Call, scope: Scope) -> Optional[str]:
        """
        Find the class whose object a call creates.

        Args:
            call: Call to resolve.
            scope: Scope of the call.

        Returns:
            ID of the class, or None if the call does not create an object of a project class.
        """
        if isinstance(call.func, ast.Name):
            variable = scope.variables.get(call.func.id)
            if variable and variable.is_class:
                return self._get_variable_type(variable)

        target = self.resolve_name(call.func, scope)
        return target if target in self._class_ids else None

    def _get_mro(self, class_id: str, path: Tuple[str, ...] = ()) -> List[str]:
        """
        Get the order in which Python searches a class and its parents (C3 linearization).

        Args:
            class_id: ID of the class.
            path: Classes whose order is being computed, to stop at circular inheritance.

        Returns:
            IDs of the class and its parents that belong to the project.
        """
        if class_id in self._mro:
            return self._mro[class_id]
        if class_id in path:
            return []

        parents = self._parents.get(class_id, [])
        pending = [list(self._get_mro(parent, (*path, class_id))) for parent in parents]
        pending.append([parent for parent in parents if parent != class_id])
        pending = [order for order in pending if order]
        result = [class_id]

        while pending:
            heads = [order[0] for order in pending]
            # Code that Python would reject has no valid head, the first one is then used.
            head = next((h for h in heads if all(h not in o[1:] for o in pending)), heads[0])
            result.append(head)
            pending = [[cls for cls in order if cls != head] for order in pending]
            pending = [order for order in pending if order]

        if not path:
            self._mro[class_id] = result
        return result

    def find_method(self, class_id: str, name: str, after: Optional[str] = None) -> Optional[str]:
        """
        Find a method in a class or, if it is not there, in its parents.

        Args:
            class_id: ID of the class.
            name: Name of the method.
            after: Class after which the search starts, as ``super()`` does. None to start
                with the class itself.

        Returns:
            ID of the method, or None if it is not found or a field has the same name.
        """
        order = self._get_mro(class_id)
        if after is not None:
            order = order[order.index(after) + 1 :] if after in order else []

        for cls in order:
            if name in self._fields[cls]:
                return None
            if f"{cls}.{name}" in self._function_ids:
                return f"{cls}.{name}"

        return None

    def _get_field_type(self, class_id: str, name: str) -> Optional[str]:
        """
        Get the type of a field defined in a class or in its parents.
        """
        for cls in self._get_mro(class_id):
            if f"{cls}.{name}" in self._function_ids:
                return None
            if name in self._fields[cls]:
                return self._get_variable_type(self._fields[cls][name])

        return None

    def _get_variable_type(self, variable: Variable) -> Optional[str]:
        """
        Get the type of a variable or a field.

        If all assigned values have the same known type, that is the result. Otherwise it is
        the type from the annotation. The annotation of a parameter always decides, because
        the value that the caller passes is not known.

        Args:
            variable: Variable to check.

        Returns:
            ID of the class, or None if the type cannot be determined.
        """
        if variable in self._types:
            return self._types[variable]

        self._types[variable] = None
        result = None

        if variable.owner:
            result = None if variable.values else variable.owner
        else:
            if not variable.is_param:
                result = self._get_common_type(variable.values)
            if result is None and variable.annotation:
                result = self._resolve_annotation(*variable.annotation)

        self._types[variable] = result
        return result

    def _get_common_type(self, values: Iterable[Tuple[Optional[ast.expr], Scope]]) -> Optional[str]:
        """
        Get the type shared by all values. ``None`` values are ignored.
        """
        types = {
            self.infer_type(value, scope) if value else None
            for value, scope in values
            if not _is_none(value)
        }
        return types.pop() if len(types) == 1 else None

    def _resolve_annotation(self, node: ast.expr, scope: Scope) -> Optional[str]:
        """
        Find the class that a type annotation refers to.

        Supported are a class, its name in quotes, and a class that can also be None, e.g.
        ``Optional[Repo]`` or ``Repo | None``.

        Args:
            node: Annotation.
            scope: Scope of the annotation.

        Returns:
            ID of the class, or None for any other annotation, e.g. ``list[Repo]``.
        """
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            try:
                return self._resolve_annotation(
                    ast.parse(node.value.strip(), mode="eval").body, scope
                )
            except (SyntaxError, ValueError):
                return None

        members = None
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            members = [node.left, node.right]
        elif isinstance(node, ast.Subscript):
            name = (get_dotted_name(node.value) or "").rpartition(".")[2]
            elements = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
            if name in UNION_TYPES:
                members = elements
            elif name in WRAPPER_TYPES:
                members = elements[:1]

        if members is not None:
            types = {self._resolve_annotation(m, scope) for m in members if not _is_none(m)}
            return types.pop() if len(types) == 1 else None

        target = self.resolve_name(node, scope)
        return target if target in self._class_ids else None

    def infer_type(self, node: ast.expr, scope: Scope) -> Optional[str]:
        """
        Determine the class of the object that an expression gives.

        Args:
            node: Expression to check.
            scope: Scope of the expression.

        Returns:
            ID of the class, or None if the type cannot be determined.
        """
        if isinstance(node, ast.Name):
            variable = self._find_variable(node, scope)
            return self._get_variable_type(variable) if variable else None

        if isinstance(node, ast.Attribute):
            owner = self.infer_type(node.value, scope)
            return self._get_field_type(owner, node.attr) if owner else None

        if isinstance(node, ast.Call):
            return self.resolve_created_class(node, scope)

        if isinstance(node, ast.NamedExpr):
            return self.infer_type(node.value, scope)

        if isinstance(node, ast.IfExp):
            return self._get_common_type([(node.body, scope), (node.orelse, scope)])

        if isinstance(node, ast.BoolOp):
            return self._get_common_type((value, scope) for value in node.values)

        return None

    def _find_variable(self, node: ast.Name, scope: Scope) -> Optional[Variable]:
        """
        Find the variable that a name refers to: local, of the module or imported.
        """
        local = scope.variables.get(node.id)
        if local and not local.is_imported:
            return local
        if self.resolve_name(node, scope):
            return None

        imported = self._imports[scope.module].get(node.id)
        if imported:
            module, _, name = imported.target.rpartition(".")
            return self._module_variables.get(module, {}).get(name)

        return self._module_variables[scope.module].get(node.id)
