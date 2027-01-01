from dataclasses import fields
from typing import Iterator

import pytest
from neo4j.exceptions import ConstraintError

from impact_analyzer.config import Settings
from impact_analyzer.graph.connection import ConnectionDB
from impact_analyzer.graph.schema import SCHEMA, create_schema
from impact_analyzer.models import Class, File, Function, RelationType

UNIQUE_LABELS = ["File", "Class", "Function"]


@pytest.fixture(scope="module")
def conn() -> Iterator[ConnectionDB]:
    with ConnectionDB(Settings()) as conn:
        create_schema(conn)
        yield conn


@pytest.mark.parametrize("model", [File, Class, Function])
def test_description_matches_models(model: type):
    properties = ", ".join(field.name for field in fields(model))

    assert f"- {model.__name__}: {properties}\n" in SCHEMA


def test_description_contains_all_relations():
    for relation_type in RelationType:
        assert f"- {relation_type.value}" in SCHEMA


@pytest.mark.database
def test_schema_can_be_created_again(conn: ConnectionDB):
    create_schema(conn)

    constraints = conn.query(
        "SHOW CONSTRAINTS YIELD name, labelsOrTypes, properties "
        "WHERE name IN ['file_id', 'class_id', 'function_id'] "
        "RETURN labelsOrTypes[0] AS label, properties"
    )
    indexes = conn.query(
        "SHOW INDEXES YIELD name, labelsOrTypes, properties WHERE name = 'function_name_index' "
        "RETURN labelsOrTypes[0] AS label, properties"
    )

    assert {row["label"] for row in constraints} == set(UNIQUE_LABELS)
    assert all(row["properties"] == ["id"] for row in constraints)
    assert indexes == [{"label": "Function", "properties": ["name"]}]


@pytest.mark.database
@pytest.mark.parametrize("label", UNIQUE_LABELS)
def test_duplicate_id_is_rejected(conn: ConnectionDB, label: str):
    create = f"CREATE (:{label} {{id: 'impact-analyzer-test'}})"

    with conn.driver.session(database=conn.database) as session:
        with session.begin_transaction() as transaction:
            transaction.run(create).consume()
            with pytest.raises(ConstraintError):
                transaction.run(create).consume()
            transaction.close()
