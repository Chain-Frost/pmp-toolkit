"""Command-line entry point for the PMP Toolkit foundation."""

from argparse import ArgumentParser
from collections.abc import Sequence
from importlib.metadata import version


def main(argv: Sequence[str] | None = None) -> int:
    """Display the available foundation options."""
    parser = ArgumentParser(
        prog="pmp-toolkit",
        description="Australian PMP Toolkit (pre-alpha). Calculation commands are unavailable.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('pmp-toolkit')}")
    parser.parse_args(argv)
    parser.print_help()
    return 0
