"""Shared configuration for PulseTrace LangGraph agent test workflows."""

from __future__ import annotations

import json
import os
import uuid
from typing import Any

from langchain_openai import ChatOpenAI
from pulsetrace_core.context import TraceContext
from pulsetrace_core.exporter import BatchExporter, OTLPHTTPExporter, SpanExporter
from pulsetrace_langgraph import LangGraphTracer


def get_openai_model_name() -> str:
    return os.getenv("OPENAI_MODEL", "gpt-4o-mini")


def _is_openrouter_base_url(url: str | None) -> bool:
    return bool(url and "openrouter" in url.lower())


def _normalize_openrouter_model(model: str) -> str:
    """
    OpenRouter expects slugs like ``openai/gpt-4o-mini``. Bare names (e.g. ``gpt-4o-mini``) can
    route to providers that do not support tool calling, causing 404 "No endpoints found that
    support tool use" for agent/swarm graphs.
    """
    model = model.strip()
    if "/" in model:
        return model
    bare_to_slug = {
        "gpt-4o": "openai/gpt-4o",
        "gpt-4o-mini": "openai/gpt-4o-mini",
        "gpt-4-turbo": "openai/gpt-4-turbo",
        "gpt-3.5-turbo": "openai/gpt-3.5-turbo",
        "o1-mini": "openai/o1-mini",
        "o1": "openai/o1",
    }
    if model in bare_to_slug:
        return bare_to_slug[model]
    if model.startswith("gpt-") or model.startswith("o1"):
        return f"openai/{model}"
    return model


def _openrouter_provider_order_for_model(model: str) -> list[str]:
    """Prefer the family matching the slug prefix so tool-capable backends are tried first."""
    if "/" not in model:
        return []
    prefix = model.split("/", 1)[0].lower()
    # OpenRouter provider slugs; aligns with https://openrouter.ai/docs/guides/routing/provider-selection
    if prefix in ("openai", "anthropic", "google", "meta-llama", "mistralai", "cohere", "x-ai"):
        return [prefix]
    return []


def _openrouter_extra_body(model: str) -> dict[str, Any] | None:
    """Merge JSON from OPENROUTER_EXTRA_BODY_JSON over sensible defaults for tool-using agents."""
    order = _openrouter_provider_order_for_model(model)
    defaults: dict[str, Any] = {}
    if order:
        defaults["provider"] = {"order": order}
    raw = os.getenv("OPENROUTER_EXTRA_BODY_JSON")
    if not raw:
        return defaults or None
    try:
        override = json.loads(raw)
    except json.JSONDecodeError:
        return defaults or None
    if not isinstance(override, dict):
        return defaults or None
    out = {**defaults, **override}
    dp = defaults.get("provider")
    op = override.get("provider")
    if isinstance(dp, dict) and isinstance(op, dict):
        out["provider"] = {**dp, **op}
    return out


def get_llm_api_key() -> str | None:
    """Prefer OpenRouter key when set, else OpenAI."""
    return os.getenv("OPENROUTER_API_KEY") or os.getenv("OPENAI_API_KEY")


def get_openai_base_url() -> str | None:
    """
    Optional OpenAI-compatible API base URL.

    For OpenRouter: ``https://openrouter.ai/api/v1`` (set ``OPENAI_MODEL`` to a router id, e.g.
    ``openai/gpt-4o-mini``).
    """
    return os.getenv("OPENAI_BASE_URL")


def get_otlp_endpoint() -> str:
    return os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")


def _env_flag(name: str, *, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes")


def build_chat_model() -> ChatOpenAI:
    """
    Chat model via LangChain ``ChatOpenAI`` (OpenAI or any OpenAI-compatible endpoint).

    - **OpenAI:** ``OPENAI_API_KEY`` and optional ``OPENAI_MODEL`` (default ``gpt-4o-mini``).
    - **OpenRouter:** ``OPENAI_BASE_URL=https://openrouter.ai/api/v1``, ``OPENROUTER_API_KEY`` (or
      ``OPENAI_API_KEY``). Use a full slug for ``OPENAI_MODEL``, e.g. ``openai/gpt-4o-mini`` (bare
      names like ``gpt-4o-mini`` are rewritten to that form).
      Optional ``OPENROUTER_EXTRA_BODY_JSON``
      merges into the request body (OpenRouter ``provider`` routing, etc.).
    - **Parallel tool calls:** ``ChatOpenAI(..., model_kwargs={"parallel_tool_calls": False})`` is
      set by default. Note:       ``langchain.agents.create_agent`` calls ``model.bind_tools(...,
      **request.model_settings)`` and does **not** forward that ``model_kwargs`` entry; the swarm
      demo adds middleware (see ``swarm_customer_support.py``) so ``parallel_tool_calls=False``
      reaches ``bind_tools``. Override with ``OPENAI_PARALLEL_TOOL_CALLS=true``.
    """
    base = get_openai_base_url()
    model = get_openai_model_name()
    if _is_openrouter_base_url(base):
        model = _normalize_openrouter_model(model)

    kwargs: dict[str, Any] = {"model": model}
    if base:
        kwargs["base_url"] = base
    key = get_llm_api_key()
    if key is not None:
        kwargs["api_key"] = key
    if _is_openrouter_base_url(base):
        extra = _openrouter_extra_body(model)
        if extra:
            kwargs["extra_body"] = extra
    # Sequential tool calls: stable tool_call_id <-> ToolMessage pairing for multi-tool agents.
    if not _env_flag("OPENAI_PARALLEL_TOOL_CALLS", default=False):
        kwargs["model_kwargs"] = {"parallel_tool_calls": False}
    return ChatOpenAI(**kwargs)


def build_exporter() -> SpanExporter:
    return BatchExporter(OTLPHTTPExporter(endpoint=get_otlp_endpoint()))


def build_tracer(exporter: SpanExporter | None = None) -> LangGraphTracer:
    return LangGraphTracer(exporter=exporter or build_exporter())


def new_workflow_trace_context() -> TraceContext:
    """One trace + session per workflow invocation (stable IDs for dashboard lookup)."""
    return TraceContext(
        trace_id=uuid.uuid4(),
        span_id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        parent_span_id=None,
    )
