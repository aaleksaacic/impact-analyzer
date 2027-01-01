"""
Connection to the Neo4j database.
"""

import logging
import sys
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional

from neo4j import Driver, GraphDatabase, Query, Transaction
from neo4j.exceptions import (
    AuthError,
    ConfigurationError,
    DriverError,
    Neo4jError,
    ServiceUnavailable,
    SessionExpired,
)

from impact_analyzer.config import Settings

LOGGER = logging.getLogger(__name__)

DEFAULT_DATABASE = "neo4j"
RATE_LIMIT_CODE = "Neo.ClientError.Security.AuthenticationRateLimit"


def _get_message(error: Exception, uri: str) -> str:
    """
    Describe a connection error and tell the user what to do.

    Args:
        error: Error raised by the driver.
        uri: Address of the database.

    Returns:
        Message for the user.
    """
    if isinstance(error, (ServiceUnavailable, SessionExpired)):
        return (
            f"Cannot reach Neo4j at {uri}.\n"
            "Make sure that Docker is running and start the database with: "
            "docker compose up -d --wait\n"
            "If the database runs somewhere else, check NEO4J_URI in .env."
        )

    if isinstance(error, AuthError):
        return (
            f"Neo4j at {uri} rejected the username or the password.\n"
            "Check NEO4J_USERNAME and NEO4J_PASSWORD in .env.\n"
            "If you changed the password in .env after the first start, the database still uses "
            "the old one. See the Database section of README.md."
        )

    if isinstance(error, Neo4jError) and error.code == RATE_LIMIT_CODE:
        return (
            f"Neo4j at {uri} blocked the login after too many wrong passwords.\n"
            "Check NEO4J_USERNAME and NEO4J_PASSWORD in .env, wait a few seconds and try again."
        )

    return f"Cannot connect to Neo4j at {uri}: {error}"


def _create_driver(settings: Settings) -> Driver:
    """
    Create the driver, without connecting to the database yet.

    If the address is not valid, the program prints what to do and exits.

    Args:
        settings: Settings with the address, the username and the password.

    Returns:
        The driver.
    """
    try:
        return GraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_username, settings.neo4j_password.get_secret_value()),
        )
    except (ConfigurationError, ImportError, ValueError):
        sys.exit(
            f"The Neo4j address is not valid: {settings.neo4j_uri}\n"
            "Set NEO4J_URI in .env to an address such as bolt://localhost:7687."
        )


class ConnectionDB:
    """
    Open connection to the database. Use it in a ``with`` block, which always closes it.
    """

    def __init__(self, settings: Settings, database: str = DEFAULT_DATABASE):
        """
        Connect to the database and check that it responds.

        If the connection fails, the program prints what to do and exits with code 1.

        Args:
            settings: Settings with the address, the username and the password.
            database: Name of the database.
        """
        self.uri = settings.neo4j_uri
        self.database = database
        self.driver = _create_driver(settings)

        try:
            self.driver.verify_connectivity()
        except (DriverError, Neo4jError) as error:
            self.driver.close()
            sys.exit(_get_message(error, self.uri))
        except BaseException:
            self.driver.close()
            raise

        LOGGER.info("Connected to Neo4j at %s", self.uri)

    def query(self, query: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """
        Run a query in its own transaction.

        If the connection was lost, the program prints what to do and exits with code 1.

        Args:
            query: Cypher query.
            params: Parameters of the query.

        Returns:
            The records of the result.

        Raises:
            Neo4jError: If the query fails.
        """
        try:
            records, _, _ = self.driver.execute_query(
                Query(query),
                parameters_=params or {},
                database_=self.database
            )
        except (ServiceUnavailable, SessionExpired, AuthError) as error:
            sys.exit(_get_message(error, self.uri))

        return [record.data() for record in records]

    @contextmanager
    def transaction(self) -> Iterator[Transaction]:
        """
        Open a transaction for several queries. Use it in a ``with`` block.

        At the end of the block all changes are saved. If anything in it fails, none are. If
        the connection was lost, the program prints what to do and exits with code 1.

        Yields:
            The open transaction.
        """
        try:
            with self.driver.session(database=self.database) as session:
                with session.begin_transaction() as tx:
                    yield tx
        except (ServiceUnavailable, SessionExpired, AuthError) as error:
            sys.exit(_get_message(error, self.uri))

    def close(self):
        self.driver.close()
        LOGGER.info("Connection to Neo4j closed")

    def __enter__(self) -> "ConnectionDB":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
