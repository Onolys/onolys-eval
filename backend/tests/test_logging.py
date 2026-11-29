"""Structured logs: `json_fields` (run_id, cell_id) become top-level JSON keys Cloud Logging indexes."""

import io
import json
import logging

from google.cloud.logging.handlers import StructuredLogHandler

from onolys_eval_backend.app import configure_logging


def test_json_fields_appear_in_the_log_line():
    stream = io.StringIO()
    logger = logging.getLogger("test_logging.fields")
    logger.addHandler(StructuredLogHandler(stream=stream))
    logger.setLevel(logging.INFO)
    logger.info("cell_started", extra={"json_fields": {"run_id": "r-1", "cell_id": "r-1"}})
    line = json.loads(stream.getvalue().splitlines()[-1])  # first line is the library's diagnostic record
    assert line["run_id"] == "r-1" and line["cell_id"] == "r-1"
    assert line["message"] == "cell_started"


def test_configure_logging_installs_one_handler():
    configure_logging()
    configure_logging()
    handlers = [h for h in logging.getLogger().handlers if isinstance(h, StructuredLogHandler)]
    assert len(handlers) == 1
