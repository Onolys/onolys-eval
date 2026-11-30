"""Write synthetic dataset inputs for the real run creation path."""

from onolys_eval_backend.storage import write_json


def write_dataset(services, dataset_id, sessions, *, change_goal, with_gold=True):
    base = f"datasets/{dataset_id}"
    write_json(services.datasets, f"{base}/manifest.json", {
        "dataset_id": dataset_id,
        "title": "Synthetic dataset",
        "license_note": "Test only",
        "source_page": "https://example.org",
        "miti_version": "4.2.1",
        "source_media": ["transcript"],
        "source_format": "annomi_csv",
        "source_files": ["https://example.org/synthetic.csv"],
        "sessions": [
            {
                "session_id": spec["dataset_session_id"],
                "title": spec["title"],
                "clinician_labels": ["A"],
                "code_header": None,
                "change_goal": change_goal,
                "change_goal_source": "curated",
                "coded_span": spec["coded_span"],
                "notes": "Synthetic",
            }
            for spec in sessions
        ],
    })
    for spec in sessions:
        path = f"{base}/{spec['dataset_session_id']}"
        gold_path = f"{path}/gold.json"
        write_json(services.datasets, f"{path}/transcript.json", spec["transcript"])
        if with_gold and spec.get("gold") is not None:
            write_json(services.datasets, gold_path, spec["gold"])
        elif services.datasets.exists(gold_path):
            services.datasets.delete(gold_path)
