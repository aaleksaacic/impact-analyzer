import argparse
import logging
import sys
from importlib.metadata import version
from pathlib import Path

from pydantic import ValidationError

from impact_analyzer.config import Settings


def _load_settings() -> Settings:
    """
    Load the settings. If they are not valid, print what is wrong and exit with code 1.

    Returns:
        The settings.
    """
    try:
        return Settings()
    except ValidationError as error:
        print("The settings are not valid. Check .env:", file=sys.stderr)
        for detail in error.errors():
            name = ".".join(str(part) for part in detail["loc"]).upper()
            print(f"  {name}: {detail['msg']}" if name else f"  {detail['msg']}", file=sys.stderr)
        sys.exit(1)


def _check_db():
    """
    Connect to the database and tell the user that it works.

    If the connection fails, ``ConnectionDB`` prints what to do and exits with code 1.
    """
    from impact_analyzer.graph.connection import ConnectionDB

    with ConnectionDB(_load_settings()) as db:
        print(f"Connected to Neo4j at {db.uri}")


def _scan(path: Path):
    """
    Scan a project and write its graph to the database, instead of the one that is there.

    Args:
        path: Root directory of the project.
    """
    from impact_analyzer.graph.connection import ConnectionDB
    from impact_analyzer.graph.writer import write
    from impact_analyzer.parser import scan_project

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("neo4j").setLevel(logging.WARNING)

    if not path.is_dir():
        sys.exit(f"Project directory not found: {path}")

    with ConnectionDB(_load_settings()) as db:
        result = scan_project(path)
        if not result.files:
            sys.exit(f"No Python files could be read in {path}. The database was not changed.")
        write(db, result, path)


def main():
    parser = argparse.ArgumentParser(
        prog="impact-analyzer",
        description="Impact Analyzer",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {version('impact-analyzer')}",
    )

    commands = parser.add_subparsers(dest="command", title="commands")
    commands.add_parser("check-db", help="check the connection to the database")
    scan = commands.add_parser("scan", help="write the graph of a project to the database")
    scan.add_argument("path", type=Path, help="root directory of the project")

    args = parser.parse_args()
    if args.command == "check-db":
        _check_db()
    elif args.command == "scan":
        _scan(args.path)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
