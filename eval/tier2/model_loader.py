# eval/tier2/model_loader.py
import os

from sentence_transformers import SentenceTransformer

_models: dict[str, SentenceTransformer] = {}


def load_models() -> None:
    tier_max = int(os.getenv("PULSETRACE_EVAL_TIER_MAX", "2"))
    if tier_max >= 2:
        _models["minilm"] = SentenceTransformer("all-MiniLM-L6-v2")
        _models["mpnet"] = SentenceTransformer("all-mpnet-base-v2")
    print(f"[eval/tier2] Models loaded: {list(_models.keys())}")


def get_model(name: str) -> SentenceTransformer:
    if name not in _models:
        raise RuntimeError(f"Model '{name}' not loaded. Call load_models() first.")
    return _models[name]
