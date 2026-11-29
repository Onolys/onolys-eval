"""Synthetic manifest and gold payloads shared by contract-dependent tests."""
from pathlib import Path

from onolys_eval.gold import COUNT_IDS, GLOBAL_IDS, compute_summaries

ROOT = Path(__file__).resolve().parents[3]


def manifest_data():
    return {
        "dataset_id": "synthetic", "title": "Synthetic", "license_note": "Test only",
        "source_page": "https://example.org", "miti_version": "4.2.1",
        "source_media": ["video", "transcript"],
        "sessions": [{"session_id": "one", "title": "One",
                      "coded_url": "https://example.org/coded.pdf",
                      "uncoded_url": "https://example.org/uncoded.pdf",
                      "clinician_labels": ["I"], "code_header": "Code",
                      "change_goal": "Test goal", "change_goal_source": "curated",
                      "coded_span": None, "notes": "Synthetic"}],
    }


def gold_data():
    counts = dict.fromkeys(COUNT_IDS, 0)
    counts.update(question=2, cr=3, sr=1)
    globals_ = dict.fromkeys(GLOBAL_IDS, 3)
    return {"schema": "gold.v1", "dataset_id": "synthetic", "session_id": "one",
            "source": {"coded_url": "https://example.org/coded.pdf",
                       "uncoded_url": "https://example.org/uncoded.pdf",
                       "retrieved_at": "2026-11-23T00:00:00Z", "sha256": "a" * 64},
            "coded_span": None, "counts": counts, "globals": globals_,
            "summaries": compute_summaries(counts, globals_),
            "parse": {"method": "auto", "warnings": []}}
