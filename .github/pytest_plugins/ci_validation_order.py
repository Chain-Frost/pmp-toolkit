"""Prioritize small unit and contract tests in pull request CI."""

import pytest

PRIORITY_MODULES = {
    "test_core_contract.py",
    "test_units.py",
    "test_validation.py",
}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Use stable sorting to keep collection order within both groups."""
    items.sort(key=lambda item: item.path.name not in PRIORITY_MODULES)
