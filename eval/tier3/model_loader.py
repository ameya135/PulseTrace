# eval/tier3/model_loader.py
from __future__ import annotations

import os
from typing import Any

_pipeline_cache: dict[str, Any] = {}


def load_tier3_models() -> None:
    from transformers import pipeline

    nli_model = os.getenv("PULSETRACE_NLI_MODEL", "cross-encoder/nli-deberta-v3-base")
    minicheck_model = os.getenv("PULSETRACE_MINICHECK_MODEL", "lytosome/minicheck-flan-t5-large")

    _pipeline_cache["nli"] = pipeline(
        "text-classification",
        model=nli_model,
        device=-1,
        top_k=None,
    )
    _pipeline_cache["minicheck"] = pipeline(
        "text2text-generation",
        model=minicheck_model,
        device=-1,
    )
    print(f"[eval/tier3] Models loaded: {list(_pipeline_cache.keys())}")


def get_pipeline(name: str) -> Any:  # noqa: ANN401
    if name not in _pipeline_cache:
        raise RuntimeError(f"Pipeline '{name}' not loaded. Call load_tier3_models() first.")
    return _pipeline_cache[name]
