from typing import Optional
from unittest.mock import MagicMock

import pytest
from neo4j.exceptions import AuthError, ClientError, Neo4jError, ServiceUnavailable

from impact_analyzer.config import Settings
from impact_analyzer.graph import connection
from impact_analyzer.graph.connection import RATE_LIMIT_CODE, ConnectionDB


def create_settings(**values: str) -> Settings:
    return Settings(_env_file=None, **{"neo4j_password": "db-secret", **values})


@pytest.fixture
def driver(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    driver = MagicMock()
    driver.execute_query.return_value = ([], None, None)
    graph_database = MagicMock()
    graph_database.driver.return_value = driver
    monkeypatch.setattr(connection, "GraphDatabase", graph_database)
    driver.create = graph_database.driver
    return driver


def test_connection_uses_settings_and_closes(driver: MagicMock):
    settings = create_settings(neo4j_uri="bolt://db:7687", neo4j_username="ana")

    with ConnectionDB(settings):
        driver.create.assert_called_once_with("bolt://db:7687", auth=("ana", "db-secret"))
        driver.verify_connectivity.assert_called_once_with()
        driver.close.assert_not_called()

    driver.close.assert_called_once()


def test_connection_closes_after_error(driver: MagicMock):
    with pytest.raises(KeyError):
        with ConnectionDB(create_settings()):
            raise KeyError

    driver.close.assert_called_once()


def create_rate_limit_error() -> Neo4jError:
    error = ClientError("too many attempts")
    error._neo4j_code = RATE_LIMIT_CODE
    return error


@pytest.mark.parametrize(
    ("error", "advice"),
    [
        (ServiceUnavailable("down"), "docker compose up -d --wait"),
        (AuthError("wrong"), "NEO4J_PASSWORD in .env"),
        (create_rate_limit_error(), "wait a few seconds"),
        (ClientError("other"), "other"),
    ],
)
def test_failed_connection_tells_what_to_do(driver: MagicMock, error: Exception, advice: str):
    driver.verify_connectivity.side_effect = error

    with pytest.raises(SystemExit) as raised:
        ConnectionDB(create_settings())

    assert advice in str(raised.value)
    assert "db-secret" not in str(raised.value)
    driver.close.assert_called_once()


@pytest.mark.parametrize("uri", ["localhost:7687", "ftp://localhost:7687"])
def test_invalid_address_is_explained(uri: str):
    with pytest.raises(SystemExit, match="NEO4J_URI"):
        ConnectionDB(create_settings(neo4j_uri=uri))


def test_lost_connection_during_query_is_explained(driver: MagicMock):
    driver.execute_query.side_effect = ServiceUnavailable("down")

    with ConnectionDB(create_settings()) as db, pytest.raises(SystemExit, match="docker compose"):
        db.query("RETURN 1")


@pytest.mark.parametrize("params", [None, {"x": 1}])
def test_query_error_is_not_hidden(driver: MagicMock, params: Optional[dict]):
    driver.execute_query.side_effect = ClientError("bad query")

    with ConnectionDB(create_settings()) as db, pytest.raises(ClientError, match="bad query"):
        db.query("RETURN", params)


@pytest.mark.database
def test_real_query():
    with ConnectionDB(Settings()) as db:
        assert db.query("RETURN $x AS x", {"x": 1}) == [{"x": 1}]


@pytest.mark.database
def test_real_wrong_password():
    with pytest.raises(SystemExit, match="rejected the username"):
        ConnectionDB(Settings(neo4j_password="certainly-wrong"))
