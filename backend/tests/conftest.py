"""Shared native eval integration fixtures."""

import pytest
from native_helpers import compare_world, isolated_world, native_services  # noqa: F401


def pytest_collection_modifyitems(items):
    """Keep tests using native Firestore fixtures in the emulator CI job."""
    emulator_fixtures = {"native_services", "compare_world", "isolated_world"}
    for item in items:
        if emulator_fixtures & set(item.fixturenames):
            item.add_marker(pytest.mark.emulator)
