import argparse
import sys
from importlib.metadata import version

from pydantic import ValidationError


def _check_db() -> int:
    """
    Connect to the database and tell the user whether it works.

    If the connection fails, ``ConnectionDB`` prints what to do and exits with code 1.

    Returns:
        Exit code: 0 if the database responds, 1 if the settings are not valid.
    """
    from impact_analyzer.config import Settings
    from impact_analyzer.graph.connection import ConnectionDB

    try:
        with ConnectionDB(Settings()) as db:
            print(f"Connected to Neo4j at {db.uri}")
    except ValidationError as error:
        print("The settings are not valid. Check .env:", file=sys.stderr)
        for detail in error.errors():
            name = ".".join(str(part) for part in detail["loc"]).upper()
            print(f"  {name}: {detail['msg']}" if name else f"  {detail['msg']}", file=sys.stderr)
        return 1

    return 0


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

    args = parser.parse_args()
    if args.command == "check-db":
        sys.exit(_check_db())

    parser.print_help()


if __name__ == "__main__":
    main()
