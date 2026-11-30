"""Report families: one checked YAML per evaluation family, with nested tabs."""
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml
from onolys_eval.constants import EVALUATION_IDS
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


class ReportTab(_Model):
    id: str
    title: str
    sections: list[Section]


class ReportFile(_Model):
    id: str
    evaluations: list[str] = Field(min_length=1)
    title: str
    tabs: list[ReportTab] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_ids(self) -> "ReportFile":
        tabs = [tab.id for tab in self.tabs]
        if len(tabs) != len(set(tabs)):
            raise ValueError("duplicate tab ids")
        sections = [section.id for tab in self.tabs for section in tab.sections]
        if len(sections) != len(set(sections)):
            raise ValueError("duplicate section ids")
        return self


def load_reports(directory: Path = REPORTS_DIR) -> dict[str, ReportFile]:
    """Load families keyed by evaluation id; each supported evaluation must be claimed once."""
    reports: dict[str, ReportFile] = {}
    for path in sorted(directory.glob("*.yaml")):
        try:
            document = yaml.safe_load(path.read_text())
            report = ReportFile.model_validate({**document, "id": path.stem})
        except (ValueError, TypeError) as exc:
            raise ValueError(f"{path.name}: {exc}") from exc
        for evaluation in report.evaluations:
            if evaluation not in EVALUATION_IDS:
                raise ValueError(f"{path.name}: unknown evaluation {evaluation!r}")
            if evaluation in reports:
                raise ValueError(f"{path.name}: evaluation {evaluation!r} claimed more than once")
            reports[evaluation] = report
    missing = set(EVALUATION_IDS) - reports.keys()
    if missing:
        raise ValueError(f"unclaimed evaluation ids: {', '.join(sorted(missing))}")
    return reports


def evaluate(report: ReportTab, data, combos: list[str]) -> dict[str, Any]:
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
