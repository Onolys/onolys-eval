"""Dataset converters: one small ``Converter`` subclass per source format.

Importing this package registers every subclass in ``CONVERTERS`` under its ``source_format``;
``convert_dataset`` and ``resolve_sessions`` pick the class by the manifest's ``source_format``.
"""
from pathlib import Path

from ..manifest import DatasetManifest, load_manifest
from . import annomi, annosum, automisc, hlqc, mitags, phac, welivita  # noqa: F401
from .base import CONVERTERS, DATASETS_DIR, Converter
from .pdf import PdfConverter


def manifest_path_for(dataset: str) -> Path:
    return DATASETS_DIR / dataset / "manifest.yaml"


def converter_class(manifest: DatasetManifest) -> type[Converter]:
    try:
        return CONVERTERS[manifest.source_format]
    except KeyError:
        raise ValueError(f"No converter for source_format {manifest.source_format!r}; "
                         f"known: {sorted(CONVERTERS)}") from None


def resolve_sessions(manifest: DatasetManifest, cache: Path | None = None) -> DatasetManifest:
    """The manifest with its session list, derived from the cached source if it declares so."""
    return converter_class(manifest)().resolve_sessions(manifest, cache)


def convert_dataset(dataset: str, cache: Path | None = None, session_id: str | None = None,
                    *, dump=False, allow_warnings=False) -> int:
    """Convert one dataset's cached source, print the report and return the exit status."""
    manifest_path = manifest_path_for(dataset)
    manifest = load_manifest(manifest_path)
    cls = converter_class(manifest)
    options = {"dump": dump, "allow_warnings": allow_warnings} if cls is PdfConverter else {}
    status, report = cls(manifest_path.parent.parent, **options).convert(manifest, cache, session_id)
    for line in report:
        print(line)
    return status
