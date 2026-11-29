"""Shared native eval integration fixtures."""

import pytest
from helpers.native import compare_world, isolated_world, native_services  # noqa: F401

from onolys_eval_backend.config import EvalConfig

pytest_plugins = ["helpers.runs"]


@pytest.fixture(autouse=True)
def settings_come_from_arguments(monkeypatch):
    """Settings read the environment; tests pass them as arguments, never from the shell."""
    for field in EvalConfig.model_fields.values():
        monkeypatch.delenv(field.validation_alias, raising=False)


def pytest_collection_modifyitems(items):
    """Keep tests using native Firestore fixtures in the emulator CI job."""
    emulator_fixtures = {"native_services", "compare_world", "isolated_world"}
    for item in items:
        if emulator_fixtures & set(item.fixturenames):
            item.add_marker(pytest.mark.emulator)
