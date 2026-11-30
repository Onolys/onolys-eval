"""Lazy eval composition; application construction never loads cloud credentials."""

import os
from functools import cached_property
from pathlib import Path
from threading import Lock

from onolys_api.data.blobs import BlobStore, build_blobs
from onolys_api.transcription.providers import FixtureStt, RealStt, load_stt_config, select_stt
from onolys_engine import load_models, load_registry, models_path, resolve_preset

from onolys_eval_backend.config import EvalConfig
from onolys_eval_backend.costs import PriceBook
from onolys_eval_backend.queue import TaskQueue
from onolys_eval_backend.repository.firestore import FirestoreEvalRepository


class EvalServices:
    def __init__(
        self, config: EvalConfig, *, queue=None, stt_factory=None, blobs: BlobStore | None = None,
        repository=None, datasets: BlobStore | None = None,
        audio_bucket: BlobStore | None = None, worker=None,
    ):
        self.config = config
        self._worker, self._worker_lock = worker, Lock()
        for name, value in {
            "queue": queue, "stt_factory": stt_factory, "blobs": blobs, "repository": repository,
            "datasets": datasets, "audio_bucket": audio_bucket,
        }.items():
            if value is not None:
                setattr(self, name, value)

    @cached_property
    def prices(self):
        return PriceBook.from_yaml()

    @cached_property
    def blobs(self) -> BlobStore:
        config = self.config
        return build_blobs(
            bucket=config.audio_bucket, project=config.project,
            signer_email=config.blob_signer_email, local=config.is_local,
            local_root=config.fake_blob_dir, local_base_url=config.fake_blob_base_url,
        )

    @cached_property
    def datasets(self) -> BlobStore:
        return build_blobs(
            bucket=self.config.datasets_bucket, project=self.config.project
        )

    @cached_property
    def audio_bucket(self) -> BlobStore:
        return self.blobs

    @cached_property
    def repository(self):
        from google.cloud import firestore

        return FirestoreEvalRepository(firestore.Client(project=self.config.project), self.blobs)

    @cached_property
    def routes(self):
        return load_registry(Path(self.config.routes_file))

    @cached_property
    def models(self):
        return load_models(models_path(os.environ, self.config.routes_file))

    @cached_property
    def queue(self):
        return TaskQueue(self.config)

    @property
    def worker(self):
        from onolys_eval_backend.cell_worker import CellWorker

        with self._worker_lock:
            if self._worker is None:
                self._worker = CellWorker(self.repository, self.config)
            return self._worker

    def stt_params(self, language):
        _, extra = resolve_preset(
            self.config.default_preset, self.routes, {"DEFAULT_PRESET": self.config.default_preset}
        )
        path = Path(self.config.routes_file).parent / "stt_providers.yaml"
        params = select_stt(
            extra.get("stt"), language, config=load_stt_config(path if path.is_file() else None)
        )
        if params.provider in {"google", "google_chirp"} and params.language == "en":
            return params.model_copy(update={"language": "en-US"})
        return params

    @cached_property
    def _fixture_stt(self):
        return FixtureStt()

    @cached_property
    def _real_stt(self):
        return RealStt()

    def stt_factory(self, provider):
        with self._worker_lock:
            return self._fixture_stt if provider == "fixture" else self._real_stt
