import onolys_engine
import pytest
from helpers.app import AUTH, client

PATH = "/v1/engine/changelog"


def test_changelog_returns_tagged_entries_in_requested_range(monkeypatch):
    entry = onolys_engine.ChangelogEntry
    monkeypatch.setattr(onolys_engine, "engine_version", lambda: 4)
    monkeypatch.setattr(
        onolys_engine,
        "changelog",
        lambda: [
            entry(4, "2026-11-04", [("Engine", "Newer release")]),
            entry(
                3, "2026-11-03", [("Protocol", "Revised guidance"), ("Engine", "Updated scoring")]
            ),
            entry(2, "2026-11-02", [("Engine", "Improved reports")]),
            entry(1, "2026-11-01", [("Engine", "Initial release")]),
        ],
    )

    response = client().get(PATH, params={"after": 1, "upto": 3}, headers=AUTH)

    assert response.status_code == 200
    assert response.json() == {
        "installed": 4,
        "entries": [
            {
                "version": 3,
                "date": "2026-11-03",
                "lines": [
                    {"tag": "Protocol", "text": "Revised guidance"},
                    {"tag": "Engine", "text": "Updated scoring"},
                ],
            },
            {
                "version": 2,
                "date": "2026-11-02",
                "lines": [
                    {"tag": "Engine", "text": "Improved reports"},
                ],
            },
        ],
    }


@pytest.mark.parametrize(("after", "upto"), [(3, 3), (4, 3), ("first", 3), (1, "3.0")])
def test_changelog_rejects_invalid_ranges(after, upto):
    response = client().get(PATH, params={"after": after, "upto": upto}, headers=AUTH)

    assert response.status_code == 422


def test_changelog_requires_authentication():
    app = client()
    response = app.get(PATH, params={"after": 1, "upto": 3})

    assert response.status_code == 401
    assert response.json() == app.get("/v1/me").json()
