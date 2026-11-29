"""Register integration tests that use the official Firebase emulators."""


def pytest_configure(config):
    config.addinivalue_line("markers", "emulator: requires local Firebase emulators")
