from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import pytest
from neo4j import Transaction

from impact_analyzer.config import Settings
from impact_analyzer.graph.connection import ConnectionDB
from impact_analyzer.graph.writer import _replace_graph
from impact_analyzer.models import Relation, RelationType, ScanResult
from impact_analyzer.parser import scan_project

DEMO_PROJECT = Path(__file__).parent / "demo_project"

pytestmark = pytest.mark.database


@pytest.fixture(scope="module")
def conn() -> Iterator[ConnectionDB]:
    with ConnectionDB(Settings()) as conn:
        yield conn


@contextmanager
def discarded_transaction(conn: ConnectionDB) -> Iterator[Transaction]:
    """
    Open a transaction that is never saved, so that the tests keep the graph in the database.
    """
    with conn.driver.session(database=conn.database) as session:
        tx = session.begin_transaction()
        try:
            yield tx
        finally:
            tx.close()


def test_graph_is_the_same_as_scan_result(conn: ConnectionDB):
    result = scan_project(DEMO_PROJECT)

    with discarded_transaction(conn) as tx:
        _replace_graph(tx, result, DEMO_PROJECT)
        _replace_graph(tx, result, DEMO_PROJECT)

        nodes = {
            (row["label"], row["id"])
            for row in tx.run(
                "MATCH (n) WHERE n.id IS NOT NULL RETURN labels(n)[0] AS label, n.id AS id"
            )
        }
        relations = [
            (row["type"], row["source"], row["target"], tuple(row["lines"] or ()))
            for row in tx.run(
                "MATCH (a)-[r]->(b) "
                "RETURN type(r) AS type, a.id AS source, b.id AS target, r.lines AS lines"
            )
        ]
        function = tx.run("MATCH (n:Function {id: 'main.run'}) RETURN n").single()["n"]
        projects = [row["n"] for row in tx.run("MATCH (n:Project) RETURN n")]

    assert nodes == {
        *(("File", file.id) for file in result.files),
        *(("Class", cls.id) for cls in result.classes),
        *(("Function", func.id) for func in result.functions),
    }
    assert sorted(relations) == sorted(
        (r.type.value, r.source, r.target, r.lines) for r in result.relations
    )
    assert dict(function) == {
        "id": "main.run",
        "name": "run",
        "file": "main.py",
        "start_line": 10,
        "end_line": 14,
    }
    assert len(projects) == 1
    assert projects[0]["name"] == "demo_project"
    assert projects[0]["scanned_at"] is not None


def test_relation_to_missing_node_is_an_error(conn: ConnectionDB):
    result = ScanResult(relations=[Relation(RelationType.IMPORTS, "a.py", "b.py")])

    with discarded_transaction(conn) as tx, pytest.raises(RuntimeError, match="0 of 1"):
        _replace_graph(tx, result, DEMO_PROJECT)


def test_failed_transaction_changes_nothing(conn: ConnectionDB):
    with pytest.raises(KeyError):
        with conn.transaction() as tx:
            tx.run("CREATE (:ImpactAnalyzerTest)").consume()
            raise KeyError

    assert conn.query("MATCH (n:ImpactAnalyzerTest) RETURN count(n) AS number") == [{"number": 0}]
