import argparse
from importlib.metadata import version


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

    parser.parse_args()
    parser.print_help()


if __name__ == "__main__":
    main()
