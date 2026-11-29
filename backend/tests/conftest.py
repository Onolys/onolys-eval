"""Shared native eval integration fixtures."""

import pytest
from native_helpers import native_services  # noqa: F401


def pytest_collection_modifyitems(items):
    """Keep tests using native Firestore fixtures in the emulator CI job."""
    for item in items:
        if "native_services" in item.fixturenames:
            item.add_marker(pytest.mark.emulator)
