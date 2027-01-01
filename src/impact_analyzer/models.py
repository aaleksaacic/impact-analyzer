from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Tuple


@dataclass(frozen=True)
class File:
    id: str
    name: str
    package: str
    content_hash: str


@dataclass(frozen=True)
class Class:
    id: str
    name: str
    file: str
    start_line: int
    end_line: int


@dataclass(frozen=True)
class Function:
    id: str
    name: str
    file: str
    start_line: int
    end_line: int


class RelationType(str, Enum):
    CONTAINS = "CONTAINS"
    IMPORTS = "IMPORTS"
    INHERITS = "INHERITS"
    CALLS = "CALLS"


@dataclass(frozen=True)
class Relation:
    type: RelationType
    source: str
    target: str
    lines: Tuple[int, ...] = ()

    def __post_init__(self):
        if self.type == RelationType.CALLS and not self.lines:
            raise ValueError("lines are required for a CALLS relation")


class UnresolvedReason(str, Enum):
    BUILTIN = "BUILTIN"
    EXTERNAL = "EXTERNAL"
    NO_INIT = "NO_INIT"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class UnresolvedCall:
    source: str
    text: str
    reason: UnresolvedReason
    file: str
    line: int


@dataclass(frozen=True)
class FileError:
    file: str
    line: Optional[int]
    message: str


@dataclass
class ScanResult:
    files: List[File] = field(default_factory=list)
    classes: List[Class] = field(default_factory=list)
    functions: List[Function] = field(default_factory=list)
    relations: List[Relation] = field(default_factory=list)
    unresolved_calls: List[UnresolvedCall] = field(default_factory=list)
    errors: List[FileError] = field(default_factory=list)
