"""
Schema of the code graph in Neo4j.
"""

import logging

from impact_analyzer.graph.connection import ConnectionDB

LOGGER = logging.getLogger(__name__)

SCHEMA = """
    Nodes:
     - Project: name, path, scanned_at
     - File: id, name, package, content_hash
     - Class: id, name, file, start_line, end_line
     - Function: id, name, file, start_line, end_line

     Relationships:
     - CONTAINS: File -> Class, File -> Function, Class -> Function, Class -> Class
     - IMPORTS: File -> File
     - INHERITS: Class -> Class
     - CALLS (lines): Function -> Function
"""


def _create_constraints(conn: ConnectionDB):
    """
    Create the constraints that keep the IDs of files, classes and functions unique.

    Constraints that already exist are kept.

    Args:
        conn: Open connection to the database.

    Raises:
        Neo4jError: If the database already contains nodes with the same ID.
    """
    constraints = [
        "CREATE CONSTRAINT file_id IF NOT EXISTS FOR (n:File) REQUIRE n.id IS UNIQUE;",
        "CREATE CONSTRAINT class_id IF NOT EXISTS FOR (n:Class) REQUIRE n.id IS UNIQUE;",
        "CREATE CONSTRAINT function_id IF NOT EXISTS FOR (n:Function) REQUIRE n.id IS UNIQUE;",
    ]

    LOGGER.info("Creating constraints...")
    for c in constraints:
        conn.query(c)
    LOGGER.info("Constraints created.")


def _create_indexes(conn: ConnectionDB):
    """
    Create the index on the short name of a function, which makes the search faster.

    An index that already exists is kept.

    Args:
        conn: Open connection to the database.
    """
    indexes = [
        "CREATE INDEX function_name_index IF NOT EXISTS FOR (n:Function) ON (n.name);",
    ]

    LOGGER.info("Creating indexes...")
    for i in indexes:
        conn.query(i)
    LOGGER.info("Indexes created.")


def create_schema(conn: ConnectionDB):
    """
    Create all constraints and indexes of the graph. It can be run more than once.

    Args:
        conn: Open connection to the database.
    """
    _create_constraints(conn)
    _create_indexes(conn)
