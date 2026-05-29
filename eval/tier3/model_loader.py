# eval/tier3/model_loader.py
from __future__ import annotations

import logging
import os
from typing import Any

from eval.utils.model import (
    ModelLoader,
    get_device_setting,
    get_model_loader,
    with_graceful_degradation,
)

logger = logging.getLogger(__name__)

# Model loader instances - managed by shared ModelLoader class
_nli_loader: ModelLoader | None = None
_minicheck_loader: ModelLoader | None = None
_pipeline_cache: dict[str, object] = {}


def load_tier3_models() -> None:
    """Load Tier 3 models with error handling and device configuration."""
    global _nli_loader, _minicheck_loader

    if not _pipeline_cache:
        _nli_loader = None
        _minicheck_loader = None

    nli_model = os.getenv("PULSETRACE_NLI_MODEL", "cross-encoder/nli-deberta-v3-base")
    minicheck_model = os.getenv("PULSETRACE_MINICHECK_MODEL", "lytosome/minicheck-flan-t5-large")

    device = get_device_setting("PULSETRACE_MODEL_DEVICE")

    # Create NLI model loader
    if _nli_loader is None:
        _nli_loader = get_model_loader(
            "tier3_nli",
            lambda: _load_nli_pipeline(nli_model, device),
            device=device,
        )

    # Create MiniCheck model loader
    if _minicheck_loader is None:
        _minicheck_loader = get_model_loader(
            "tier3_minicheck",
            lambda: _load_minicheck_pipeline(minicheck_model, device),
            device=device,
        )

    # Load models
    if _nli_loader.load():
        _pipeline_cache["nli"] = _nli_loader.get()
    if _minicheck_loader.load():
        _pipeline_cache["minicheck"] = _minicheck_loader.get()

    loaded = [m for m in (_nli_loader, _minicheck_loader) if m is not None and m.is_loaded()]
    logger.info("Tier 3 models loaded: %s", loaded)


@with_graceful_degradation(fallback_value=None)
def _load_nli_pipeline(model_name: str, device: int) -> object:
    """Load NLI pipeline with error handling."""
    from transformers import pipeline

    return pipeline(
        "text-classification",
        model=model_name,
        device=device,
        top_k=None,
    )


@with_graceful_degradation(fallback_value=None)
def _load_minicheck_pipeline(model_name: str, device: int) -> object:
    """Load MiniCheck pipeline with error handling."""
    from transformers import pipeline

    return pipeline(
        "text2text-generation",
        model=model_name,
        device=device,
    )


def get_pipeline(name: str) -> object:
    """
    Get a Tier 3 pipeline by name.

    Args:
        name: Pipeline name ('nli' or 'minicheck')

    Returns:
        The loaded pipeline

    Raises:
        ValueError: If pipeline name is invalid
    """
    if name in _pipeline_cache:
        return _pipeline_cache[name]

    if name == "nli":
        if _nli_loader is None:
            raise RuntimeError("NLI loader not initialized. Call load_tier3_models() first.")
        pipeline = _nli_loader.get()
        _pipeline_cache["nli"] = pipeline
        return pipeline
    if name == "minicheck":
        if _minicheck_loader is None:
            raise RuntimeError("MiniCheck loader not initialized. Call load_tier3_models() first.")
        pipeline = _minicheck_loader.get()
        _pipeline_cache["minicheck"] = pipeline
        return pipeline
    raise RuntimeError(f"Pipeline '{name}' not loaded. Call load_tier3_models() first.")


def unload_tier3_models() -> None:
    """Unload all Tier 3 models and free resources."""
    global _nli_loader, _minicheck_loader

    if _nli_loader:
        _nli_loader.unload()
        _nli_loader = None

    if _minicheck_loader:
        _minicheck_loader.unload()
        _minicheck_loader = None

    _pipeline_cache.clear()
    logger.info("Tier 3 models unloaded")


def get_health() -> dict[str, Any]:
    """
    Get health status of all Tier 3 models.

    Returns:
        Dictionary with health information for each model
    """
    health = {}
    if _nli_loader:
        health["nli"] = _nli_loader.health_check()
    if _minicheck_loader:
        health["minicheck"] = _minicheck_loader.health_check()
    return health
