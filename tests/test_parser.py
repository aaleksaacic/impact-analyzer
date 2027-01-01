from pathlib import Path
from typing import Set, Tuple

import pytest

from impact_analyzer.models import RelationType, ScanResult, UnresolvedReason
from impact_analyzer.parser import scan_project

DEMO_PROJECT = Path(__file__).parent / "demo_project"


@pytest.fixture(scope="module")
def demo() -> ScanResult:
    return scan_project(DEMO_PROJECT)


def scan_code(path: Path, code: str) -> ScanResult:
    (path / "app.py").write_text(code, encoding="utf-8")
    return scan_project(path)


def get_pairs(result: ScanResult, relation_type: RelationType) -> Set[Tuple[str, str]]:
    pairs = [(r.source, r.target) for r in result.relations if r.type == relation_type]
    assert len(pairs) == len(set(pairs))
    return set(pairs)


def get_reasons(result: ScanResult) -> Set[Tuple[str, UnresolvedReason]]:
    return {(call.text, call.reason) for call in result.unresolved_calls}


def test_demo_definitions(demo: ScanResult):
    assert demo.errors == []
    assert {file.id for file in demo.files} == {
        "main.py",
        "shop/__init__.py",
        "shop/models.py",
        "shop/repo.py",
        "shop/service.py",
        "shop/utils.py",
    }
    assert {cls.id for cls in demo.classes} == {
        "shop.models.Order",
        "shop.repo.BaseRepo",
        "shop.repo.OrderRepo",
        "shop.service.OrderService",
    }
    assert {func.id for func in demo.functions} == {
        "main.build",
        "main.run",
        "shop.repo.BaseRepo.__init__",
        "shop.repo.BaseRepo.save",
        "shop.repo.BaseRepo.write",
        "shop.repo.OrderRepo.__init__",
        "shop.repo.OrderRepo.default",
        "shop.repo.OrderRepo.save",
        "shop.service.OrderService.__init__",
        "shop.service.OrderService.create",
        "shop.service.OrderService.finish",
        "shop.service.notify_all",
        "shop.utils.notify",
        "shop.utils.to_json",
    }


def test_demo_contains(demo: ScanResult):
    assert get_pairs(demo, RelationType.CONTAINS) == {
        ("main.py", "main.build"),
        ("main.py", "main.run"),
        ("shop/models.py", "shop.models.Order"),
        ("shop/repo.py", "shop.repo.BaseRepo"),
        ("shop/repo.py", "shop.repo.OrderRepo"),
        ("shop.repo.BaseRepo", "shop.repo.BaseRepo.__init__"),
        ("shop.repo.BaseRepo", "shop.repo.BaseRepo.save"),
        ("shop.repo.BaseRepo", "shop.repo.BaseRepo.write"),
        ("shop.repo.OrderRepo", "shop.repo.OrderRepo.__init__"),
        ("shop.repo.OrderRepo", "shop.repo.OrderRepo.default"),
        ("shop.repo.OrderRepo", "shop.repo.OrderRepo.save"),
        ("shop/service.py", "shop.service.OrderService"),
        ("shop/service.py", "shop.service.notify_all"),
        ("shop.service.OrderService", "shop.service.OrderService.__init__"),
        ("shop.service.OrderService", "shop.service.OrderService.create"),
        ("shop.service.OrderService", "shop.service.OrderService.finish"),
        ("shop/utils.py", "shop.utils.notify"),
        ("shop/utils.py", "shop.utils.to_json"),
    }


def test_demo_imports(demo: ScanResult):
    assert get_pairs(demo, RelationType.IMPORTS) == {
        ("main.py", "shop/repo.py"),
        ("main.py", "shop/service.py"),
        ("shop/__init__.py", "shop/repo.py"),
        ("shop/repo.py", "shop/utils.py"),
        ("shop/service.py", "shop/__init__.py"),
        ("shop/service.py", "shop/models.py"),
        ("shop/service.py", "shop/utils.py"),
    }


def test_demo_inherits(demo: ScanResult):
    assert get_pairs(demo, RelationType.INHERITS) == {
        ("shop.repo.OrderRepo", "shop.repo.BaseRepo"),
    }


def test_demo_calls(demo: ScanResult):
    calls = [r for r in demo.relations if r.type == RelationType.CALLS]

    assert len(calls) == 15
    assert {(r.source, r.target, r.lines) for r in calls} == {
        ("main.build", "shop.repo.OrderRepo.__init__", (6,)),
        ("main.build", "shop.service.OrderService.__init__", (7,)),
        ("main.run", "main.build", (14,)),
        ("main.run", "shop.repo.OrderRepo.default", (11,)),
        ("main.run", "shop.service.OrderService.__init__", (11,)),
        ("main.run", "shop.service.OrderService.create", (12, 13)),
        ("shop.repo.BaseRepo.save", "shop.repo.BaseRepo.write", (9,)),
        ("shop.repo.BaseRepo.save", "shop.utils.to_json", (9,)),
        ("shop.repo.OrderRepo.__init__", "shop.repo.BaseRepo.__init__", (17,)),
        ("shop.repo.OrderRepo.default", "shop.repo.OrderRepo.__init__", (26,)),
        ("shop.repo.OrderRepo.save", "shop.repo.BaseRepo.save", (22,)),
        ("shop.service.OrderService.create", "shop.repo.OrderRepo.save", (15, 16)),
        ("shop.service.OrderService.create", "shop.repo.BaseRepo.write", (17,)),
        ("shop.service.OrderService.create", "shop.service.OrderService.finish", (18,)),
        ("shop.service.OrderService.finish", "shop.utils.notify", (22, 23)),
    }


def test_demo_unresolved_calls(demo: ScanResult):
    builtin = UnresolvedReason.BUILTIN
    unknown = UnresolvedReason.UNKNOWN
    unresolved = [(c.source, c.line, c.text, c.reason) for c in demo.unresolved_calls]

    assert sorted(unresolved) == sorted(
        [
            ("main.run", 14, "build().create(30)", unknown),
            ("shop.repo.BaseRepo.write", 12, "print(text)", builtin),
            ("shop.repo.OrderRepo.__init__", 17, "super()", builtin),
            ("shop.repo.OrderRepo.save", 22, "super()", builtin),
            (
                "shop.service.OrderService.create",
                14,
                "Order(1, price)",
                UnresolvedReason.NO_INIT,
            ),
            ("shop.service.OrderService.finish", 24, "order.refresh()", unknown),
            ("shop.service.notify_all", 29, "send(message)", unknown),
            ("shop.utils.notify", 9, "print(message)", builtin),
            ("shop.utils.to_json", 5, "json.dumps(data)", UnresolvedReason.EXTERNAL),
        ]
    )


def test_relations_connect_existing_nodes(demo: ScanResult):
    ids = {node.id for node in [*demo.files, *demo.classes, *demo.functions]}

    for relation in demo.relations:
        assert {relation.source, relation.target} <= ids


def test_broken_file_does_not_stop_the_scan(tmp_path: Path):
    (tmp_path / "broken.py").write_text("x = 1\ndef broken(:\n", encoding="utf-8")

    result = scan_code(tmp_path, "def run(): pass\n")

    assert [(error.file, error.line) for error in result.errors] == [("broken.py", 2)]
    assert [func.id for func in result.functions] == ["app.run"]


def test_missing_directory(tmp_path: Path):
    with pytest.raises(NotADirectoryError):
        scan_project(tmp_path / "missing")


def test_diamond_inheritance_follows_python_order(tmp_path: Path):
    code = """
class Base:
    def save(self): pass
class Left(Base): pass
class Right(Base):
    def save(self): pass
class Child(Left, Right):
    def run(self): self.save()
"""
    calls = get_pairs(scan_code(tmp_path, code), RelationType.CALLS)

    assert calls == {("app.Child.run", "app.Right.save")}


CLASSES = """
from typing import List, Optional
class Repo:
    def save(self): pass
class Other:
    def save(self): pass
"""


@pytest.mark.parametrize(
    "code",
    [
        "def run(x: Repo): x.save()",
        "def run(x: 'Repo'): x.save()",
        "def run(x: Optional[Repo]): x.save()",
        "def run(x: Repo | None): x.save()",
        "def run():\n    x = Repo()\n    x.save()",
        "def run(flag):\n    x = Repo() if flag else None\n    x.save()",
        "def run():\n    x = Repo()\n    def inner(): x.save()",
        "x = Repo()\ndef run(): x.save()",
    ],
)
def test_known_type(tmp_path: Path, code: str):
    calls = get_pairs(scan_code(tmp_path, CLASSES + code), RelationType.CALLS)

    assert calls == {("app.run", "app.Repo.save")}


@pytest.mark.parametrize(
    "code",
    [
        "def run(x): x.save()",
        "def run(x: List[Repo]): x[0].save()",
        "def run(x: Repo | Other): x.save()",
        "def run(*x: Repo): x.save()",
        "def run(x=None):\n    x = x or Repo()\n    x.save()",
        "def run(flag):\n    x = Repo()\n    if flag: x = Other()\n    x.save()",
        "def run(items):\n    x = Repo()\n    for x in items: x.save()",
    ],
)
def test_unknown_type_is_not_guessed(tmp_path: Path, code: str):
    result = scan_code(tmp_path, CLASSES + code)

    assert get_pairs(result, RelationType.CALLS) == set()
    assert UnresolvedReason.UNKNOWN in {call.reason for call in result.unresolved_calls}


def test_local_name_hides_function(tmp_path: Path):
    code = "def save(): pass\ndef run(save): save()\n"
    result = scan_code(tmp_path, code)

    assert get_pairs(result, RelationType.CALLS) == set()
    assert get_reasons(result) == {("save()", UnresolvedReason.UNKNOWN)}


def test_unresolved_reasons(tmp_path: Path):
    code = """
import logging
from json import JSONEncoder
LOGGER = logging.getLogger("app")
class Encoder(JSONEncoder):
    def run(self): self.iterencode(1)
class Empty: pass
def run(text: str, callback):
    LOGGER.info("x")
    text.strip()
    len(text)
    Empty()
    callback()
"""
    assert get_reasons(scan_code(tmp_path, code)) == {
        ("self.iterencode(1)", UnresolvedReason.EXTERNAL),
        ("LOGGER.info('x')", UnresolvedReason.EXTERNAL),
        ("text.strip()", UnresolvedReason.BUILTIN),
        ("len(text)", UnresolvedReason.BUILTIN),
        ("Empty()", UnresolvedReason.NO_INIT),
        ("callback()", UnresolvedReason.UNKNOWN),
    }


def test_repeated_definitions_have_unique_ids(tmp_path: Path):
    code = """
import sys
def log(): pass
class Order:
    @property
    def price(self): return 1
    @price.setter
    def price(self, value): log()
if sys.platform == "win32":
    class Lock:
        def take(self): self.wait()
        def wait(self): pass
else:
    class Lock:
        def take(self): self.wait()
        def wait(self): pass
def run(): Lock().take()
"""
    result = scan_code(tmp_path, code)

    assert [cls.id for cls in result.classes] == ["app.Order", "app.Lock", "app.Lock#2"]
    assert [(func.id, func.start_line) for func in result.functions] == [
        ("app.log", 3),
        ("app.Order.price", 5),
        ("app.Order.price#2", 7),
        ("app.Lock.take", 11),
        ("app.Lock.wait", 12),
        ("app.Lock#2.take", 15),
        ("app.Lock#2.wait", 16),
        ("app.run", 17),
    ]
    assert get_pairs(result, RelationType.CONTAINS) == {
        ("app.py", "app.log"),
        ("app.py", "app.Order"),
        ("app.py", "app.Lock"),
        ("app.py", "app.Lock#2"),
        ("app.py", "app.run"),
        ("app.Order", "app.Order.price"),
        ("app.Order", "app.Order.price#2"),
        ("app.Lock", "app.Lock.take"),
        ("app.Lock", "app.Lock.wait"),
        ("app.Lock#2", "app.Lock#2.take"),
        ("app.Lock#2", "app.Lock#2.wait"),
    }
    assert get_pairs(result, RelationType.CALLS) == {
        ("app.Order.price#2", "app.log"),
        ("app.Lock.take", "app.Lock.wait"),
        ("app.Lock#2.take", "app.Lock#2.wait"),
        ("app.run", "app.Lock.take"),
    }


def test_same_module_name_in_two_files_has_unique_ids(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def run(): pass\n", encoding="utf-8")

    result = scan_code(tmp_path, "def run(): pass\n")

    assert {(func.id, func.file) for func in result.functions} == {
        ("app.run", "app.py"),
        ("app.run#2", "src/app.py"),
    }


def test_overload_signatures_are_skipped(tmp_path: Path):
    code = """
from typing import overload
@overload
def load(x: int) -> int: ...
@overload
def load(x: str) -> str: ...
def load(x): return x
def run(): load(1)
"""
    result = scan_code(tmp_path, code)

    assert [(f.id, f.start_line) for f in result.functions] == [("app.load", 7), ("app.run", 8)]
    assert get_pairs(result, RelationType.CALLS) == {("app.run", "app.load")}
