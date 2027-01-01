"""
Writing of the code graph to Neo4j.
"""

import logging
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Set, Tuple

from neo4j import Transaction

from impact_analyzer.graph.connection import ConnectionDB
from impact_analyzer.graph.schema import create_schema
from impact_analyzer.models import Relation, RelationType, ScanResult

LOGGER = logging.getLogger(__name__)
BATCH_SIZE = 500


def _chunks(records: List[Dict[str, Any]]) -> Iterator[List[Dict[str, Any]]]:
    """
    Split the records into batches of at most ``BATCH_SIZE``.
    """
    for start in range(0, len(records), BATCH_SIZE):
        yield records[start : start + BATCH_SIZE]


def _execute_batches(tx: Transaction, query: str, records: List[Dict[str, Any]]):
    """
    Run a query for all records, one batch at a time.

    Args:
        tx: Open transaction.
        query: Cypher query that creates one node or relation for each of the ``$rows`` and
            returns their number as ``imported``.
        records: Records to write.

    Raises:
        RuntimeError: If some of the records were not written, e.g. because a relation leads to
            a node that does not exist.
    """
    imported = 0
    for batch in _chunks(records):
        imported += tx.run(query, rows=batch).single(strict=True)["imported"]

    if imported != len(records):
        raise RuntimeError(f"Only {imported} of {len(records)} records written by: {query}")


def _write_nodes(tx: Transaction, scan_result: ScanResult):
    """
    Write the files, classes and functions.
    """
    nodes = {
        "File": scan_result.files,
        "Class": scan_result.classes,
        "Function": scan_result.functions,
    }

    for label, models in nodes.items():
        query = f"UNWIND $rows AS row CREATE (n:{label}) SET n = row RETURN count(n) AS imported"
        _execute_batches(tx, query, [asdict(model) for model in models])


def _get_labels(relation: Relation, class_ids: Set[str]) -> Tuple[str, str]:
    """
    Get the labels of the nodes that a relation connects.

    Args:
        relation: Relation to check.
        class_ids: IDs of all classes of the project.

    Returns:
        A pair with the label of the source and the label of the target.
    """
    if relation.type == RelationType.IMPORTS:
        return "File", "File"
    if relation.type == RelationType.INHERITS:
        return "Class", "Class"
    if relation.type == RelationType.CALLS:
        return "Function", "Function"

    return (
        "Class" if relation.source in class_ids else "File",
        "Class" if relation.target in class_ids else "Function",
    )


def _write_relations(tx: Transaction, scan_result: ScanResult):
    """
    Write the relations. The nodes they connect must already be written.
    """
    class_ids = {cls.id for cls in scan_result.classes}
    groups: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}

    for relation in scan_result.relations:
        key = (relation.type.value, *_get_labels(relation, class_ids))
        groups.setdefault(key, []).append(
            {
                "source": relation.source,
                "target": relation.target,
                "properties": {"lines": list(relation.lines)} if relation.lines else {},
            }
        )

    for (relation_type, source, target), rows in groups.items():
        query = (
            "UNWIND $rows AS row "
            f"MATCH (a:{source} {{id: row.source}}) "
            f"MATCH (b:{target} {{id: row.target}}) "
            f"CREATE (a)-[r:{relation_type}]->(b) SET r = row.properties "
            "RETURN count(r) AS imported"
        )
        _execute_batches(tx, query, rows)


def _replace_graph(tx: Transaction, scan_result: ScanResult, project_path: Path):
    """
    Delete the old graph and write the new one.

    Args:
        tx: Open transaction. If anything fails, its rollback brings the old graph back.
        scan_result: Result of the parser.
        project_path: Root directory of the scanned project.
    """
    tx.run("MATCH (n:Project|File|Class|Function) DETACH DELETE n").consume()

    _write_nodes(tx, scan_result)
    _write_relations(tx, scan_result)

    path = project_path.resolve()
    tx.run(
        "CREATE (:Project {name: $name, path: $path, scanned_at: $scanned_at})",
        name=path.name,
        path=str(path),
        scanned_at=datetime.now(timezone.utc),
    ).consume()


def _summary(conn: ConnectionDB):
    """
    Log how many nodes and relations of each type the database contains.
    """
    nodes = conn.query("MATCH (n) RETURN labels(n)[0] AS label, count(*) AS number ORDER BY label")
    rels = conn.query("MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS number ORDER BY type")

    for rec in nodes:
        LOGGER.info("  (:%s) %d", rec["label"], rec["number"])

    for rec in rels:
        LOGGER.info("  [:%s] %d", rec["type"], rec["number"])


def write(conn: ConnectionDB, scan_result: ScanResult, project_path: Path):
    """
    Write the code graph of a project to the database, instead of the one that is there.

    Everything is written in one transaction. If it fails, the old graph stays as it was.

    Args:
        conn: Open connection to the database.
        scan_result: Result of the parser.
        project_path: Root directory of the scanned project.
    """
    LOGGER.info("Writing data started...")

    create_schema(conn)
    with conn.transaction() as tx:
        _replace_graph(tx, scan_result, project_path)

    LOGGER.info("Writing data completed. Database contains:")
    _summary(conn)
