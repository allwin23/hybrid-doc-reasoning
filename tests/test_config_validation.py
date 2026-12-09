"""Tests for typed Settings loading and hyperparameter validation."""

import pytest

from retrieval_engine.config import Settings


def test_settings_from_env_parses_tuning_and_security_flags(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("RRF_K", "35")
    monkeypatch.setenv("HIPPO_DAMPING", "0.65")
    monkeypatch.setenv("QUERY_CACHE_SIZE", "64")
    monkeypatch.setenv("REQUIRE_API_KEY", "true")
    monkeypatch.setenv("RATE_LIMIT_RPM", "45")

    cfg = Settings.from_env(data_dir=tmp_path)
    assert cfg.rrf_k == 35
    assert cfg.hippo_damping == 0.65
    assert cfg.query_cache_size == 64
    assert cfg.require_api_key is True
    assert cfg.rate_limit_rpm == 45


def test_settings_rejects_invalid_hyperparameters(tmp_path) -> None:
    with pytest.raises(ValueError, match="retrieval_mode"):
        Settings(retrieval_mode="invalid", data_dir=tmp_path)
    with pytest.raises(ValueError, match="rrf_k"):
        Settings(rrf_k=0, data_dir=tmp_path)
    with pytest.raises(ValueError, match="hippo_damping"):
        Settings(hippo_damping=1.0, data_dir=tmp_path)
    with pytest.raises(ValueError, match="api_port"):
        Settings(api_port=70000, data_dir=tmp_path)
