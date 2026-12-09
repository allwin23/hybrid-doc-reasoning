"""Typed configuration for the hybrid document reasoning engine."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


@dataclass(slots=True)
class Settings:
    """Runtime settings loaded from environment variables with safe defaults."""

    retrieval_mode: str = "local"
    data_dir: Path = _repo_root() / "data" / "store"
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    openai_model: str = "gpt-4o-mini"
    pageindex_api_key: str | None = None
    colpali_inference_endpoint: str | None = None
    qdrant_endpoint: str | None = None
    qdrant_api_key: str | None = None
    qdrant_collection_name: str = "colpali-documents"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    log_level: str = "INFO"

    @classmethod
    def from_env(cls, data_dir: str | Path | None = None) -> "Settings":
        """Construct Settings from environment variables and optional data_dir override."""
        raw_dir = data_dir if data_dir is not None else os.getenv("DATA_DIR", "data/store")
        resolved_dir = Path(raw_dir)
        if not resolved_dir.is_absolute():
            resolved_dir = _repo_root() / resolved_dir

        return cls(
            retrieval_mode=os.getenv("RETRIEVAL_MODE", "local"),
            data_dir=resolved_dir,
            openai_api_key=os.getenv("OPENAI_API_KEY") or None,
            openai_base_url=os.getenv("OPENAI_BASE_URL") or None,
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            pageindex_api_key=os.getenv("PAGEINDEX_API_KEY") or None,
            colpali_inference_endpoint=os.getenv("COLPALI_INFERENCE_ENDPOINT") or None,
            qdrant_endpoint=os.getenv("QDRANT_ENDPOINT") or None,
            qdrant_api_key=os.getenv("QDRANT_API_KEY") or None,
            qdrant_collection_name=os.getenv("QDRANT_COLLECTION_NAME", "colpali-documents"),
            api_host=os.getenv("API_HOST", "0.0.0.0"),
            api_port=int(os.getenv("API_PORT", "8000")),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
        )

    @property
    def pages_dir(self) -> Path:
        return self.data_dir / "pages"

    @property
    def index_file(self) -> Path:
        return self.data_dir / "corpus_index.json"
