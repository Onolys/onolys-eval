"""Report definitions: one YAML file per report, loaded and checked once at startup.

A report is a list of sections; each section names registered metrics and one chart. The
backend evaluates the metrics; the web draws the chart. A new view is a new YAML file.
"""
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml
from onolys_eval.metrics import lines, operations, reliability, report_metrics  # noqa: F401  (register)
from onolys_eval.metrics.registry import METRICS, MetricResult, run_metric
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

REPORTS_DIR = Path(__file__).parent / "reports"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class MetricRef(_Model):
    use: str
    with_: dict[str, Any] = Field(default_factory=dict, alias="with")

    @field_validator("use")
    @classmethod
    def registered(cls, value: str) -> str:
        if value not in METRICS:
            raise ValueError(f"unknown metric {value!r}")
        return value


class Chart(_Model):
    use: str
    with_: dict[str, Any] = Field(default_factory=dict, alias="with")


class Section(_Model):
    id: str
    title: str
    caption: str = ""
    metrics: list[MetricRef]
    chart: Chart
    collapsed: bool = False

    @field_validator("metrics", mode="before")
    @classmethod
    def bare_ids(cls, value: list) -> list:
        return [{"use": m} if isinstance(m, str) else m for m in value]


class Report(_Model):
    report: str
    title: str
    sections: list[Section]

    @model_validator(mode="after")
    def unique_section_ids(self) -> "Report":
        ids = [s.id for s in self.sections]
        if len(ids) != len(set(ids)):
            raise ValueError(f"report {self.report!r}: duplicate section ids")
        return self


def load_reports(directory: Path = REPORTS_DIR) -> dict[str, Report]:
    """Every `*.yaml` in `directory`, keyed by report id (= file name). Any problem raises."""
    reports: dict[str, Report] = {}
    for path in sorted(directory.glob("*.yaml")):
        try:
            report = Report.model_validate(yaml.safe_load(path.read_text()))
        except ValueError as exc:
            raise ValueError(f"{path.name}: {exc}") from exc
        if report.report != path.stem:
            raise ValueError(f"{path.name}: report id {report.report!r} must match the file name")
        reports[report.report] = report
    return reports


def evaluate(report: Report, data, combos: list[str]) -> dict[str, Any]:
    """Run every section's metrics and return `{title, sections: [...]}` for the web."""
    sections = []
    for section in report.sections:
        results: list[MetricResult] = [
            run_metric(ref.use, data, combos, **ref.with_) for ref in section.metrics]
        notes = list(dict.fromkeys(n for r in results for n in r.notes))
        sections.append({
            "id": section.id, "title": section.title, "caption": section.caption,
            "chart": {"use": section.chart.use, "with": section.chart.with_},
            "collapsed": section.collapsed,
            "rows": [asdict(row) for r in results for row in r.rows],
            "cohort": next((r.cohort for r in results if r.cohort), None), "notes": notes})
    return {"title": report.title, "sections": sections}
