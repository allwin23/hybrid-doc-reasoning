"""Typed configuration for the hybrid document reasoning engine."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


_VALID_MODES = frozenset({"local", "openai_compatible"})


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
    rrf_k: int = 20
    hippo_damping: float = 0.55
    abstain_min_raw_score: float = 0.12
    query_cache_size: int = 128
    query_cache_ttl_sec: float = 300.0
    require_api_key: bool = False
    rate_limit_rpm: int = 120
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    log_level: str = "INFO"

    def __post_init__(self) -> None:
        if self.retrieval_mode not in _VALID_MODES:
            raise ValueError(f"Invalid retrieval_mode `{self.retrieval_mode}`; expected one of {sorted(_VALID_MODES)}")
        if self.rrf_k < 1:
            raise ValueError("rrf_k must be >= 1")
        if not (0.0 < self.hippo_damping < 1.0):
            raise ValueError("hippo_damping must be strictly between 0.0 and 1.0")
        if not (0.0 <= self.abstain_min_raw_score <= 1.0):
            raise ValueError("abstain_min_raw_score must be in [0.0, 1.0]")
        if self.query_cache_size < 0:
            raise ValueError("query_cache_size must be >= 0")
        if self.query_cache_ttl_sec < 0:
            raise ValueError("query_cache_ttl_sec must be >= 0")
        if self.rate_limit_rpm < 0:
            raise ValueError("rate_limit_rpm must be >= 0")
        if not (1 <= self.api_port <= 65535):
            raise ValueError("api_port must be in 1..65535")

    @classmethod
    def from_env(cls, data_dir: str | Path | None = None) -> Settings:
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
            rrf_k=int(os.getenv("RRF_K", "20")),
            hippo_damping=float(os.getenv("HIPPO_DAMPING", "0.55")),
            abstain_min_raw_score=float(os.getenv("ABSTAIN_MIN_RAW_SCORE", "0.12")),
            query_cache_size=int(os.getenv("QUERY_CACHE_SIZE", "128")),
            query_cache_ttl_sec=float(os.getenv("QUERY_CACHE_TTL_SEC", "300")),
            require_api_key=os.getenv("REQUIRE_API_KEY", "false").lower() in ("1", "true", "yes"),
            rate_limit_rpm=int(os.getenv("RATE_LIMIT_RPM", "120")),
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
