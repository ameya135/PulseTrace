from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

import httpx

from eval.tier4.cost_tracker import Tier4CostTracker

logger = logging.getLogger(__name__)

TIER4_TASK_WHITELIST: frozenset[str] = frozenset(
    [
        "open_ended_quality",
        "rubric_scoring",
        "mathematical_facts",
        "complex_reasoning",
    ]
)

_DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
_DEFAULT_ANTHROPIC_MODEL = "claude-3-5-haiku-20241022"

_PRICING: dict[str, dict[str, float]] = {
    "gpt-4o-mini": {"input": 0.15 / 1_000_000, "output": 0.60 / 1_000_000},
    "claude-3-5-haiku-20241022": {"input": 0.80 / 1_000_000, "output": 4.00 / 1_000_000},
}


def _build_prompt(task_type: str, context: dict[str, Any]) -> str:
    context_str = json.dumps(context, default=str, ensure_ascii=False)
    return (
        "You are a precise evaluation assistant for an AI agent monitoring system.\n"
        "Evaluate the following task and return ONLY a JSON object with these fields:\n"
        '- "verdict": one of "pass", "warn", "fail", or "unknown"\n'
        '- "score": a float between 0.0 and 1.0\n'
        '- "confidence": a float between 0.0 and 1.0\n'
        '- "reasoning": a brief explanation (1-2 sentences)\n\n'
        f"Task type: {task_type}\n"
        f"Context: {context_str}\n\n"
        "Respond with ONLY the JSON object, no other text."
    )


def _parse_response(text: str) -> dict[str, Any] | None:
    try:
        text = text.strip()
        if text.startswith("```"):
            first_newline = text.index("\n")
            text = text[first_newline + 1 :]
            text = text.rstrip("`").strip()
        data = json.loads(text)
        for key in ("verdict", "score", "confidence", "reasoning"):
            if key not in data:
                logger.warning("LLM response missing key: %s", key)
                return None
        if data["verdict"] not in ("pass", "warn", "fail", "unknown"):
            logger.warning("LLM returned invalid verdict: %s", data["verdict"])
            return None
        data["score"] = max(0.0, min(1.0, float(data["score"])))
        data["confidence"] = max(0.0, min(1.0, float(data["confidence"])))
        return dict(data)
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        logger.warning("Failed to parse LLM response: %s", exc)
        return None


class LLMFallbackDispatcher:
    def __init__(self) -> None:
        self._api_key: str = os.getenv("PULSETRACE_EVAL_LLM_FALLBACK_KEY", "")
        self._tier_max: int = int(os.getenv("PULSETRACE_EVAL_TIER_MAX", "2"))
        self._provider: str = os.getenv("PULSETRACE_EVAL_LLM_PROVIDER", "openai").lower()
        self._model: str = os.getenv("PULSETRACE_EVAL_LLM_MODEL", "")
        if not self._model:
            self._model = (
                _DEFAULT_ANTHROPIC_MODEL if self._provider == "anthropic" else _DEFAULT_OPENAI_MODEL
            )
        self._cost_tracker = Tier4CostTracker.get_instance()

    def is_enabled(self) -> bool:
        return bool(self._api_key) and self._tier_max >= 4

    def dispatch(self, task_type: str, context: dict[str, Any]) -> dict[str, Any] | None:
        if not self.is_enabled():
            return None
        if task_type not in TIER4_TASK_WHITELIST:
            return None

        try:
            prompt = _build_prompt(task_type, context)
            t0 = time.perf_counter()

            if self._provider == "anthropic":
                result = self._call_anthropic(prompt)
            else:
                result = self._call_openai(prompt)

            if result is None:
                return None

            latency_ms = (time.perf_counter() - t0) * 1000
            result["latency_ms"] = latency_ms
            result["model"] = self._model
            result["provider"] = self._provider
            return result
        except Exception:
            logger.warning("Tier 4 LLM dispatch failed", exc_info=True)
            return None

    def _call_openai(self, prompt: str) -> dict[str, Any] | None:
        url = "https://api.openai.com/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
            "max_tokens": 512,
        }
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            input_tokens = usage.get("prompt_tokens", 0)
            output_tokens = usage.get("completion_tokens", 0)
            cost = self._compute_cost(input_tokens, output_tokens)
            self._cost_tracker.record(
                provider="openai",
                model=self._model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost,
            )
            return _parse_response(content)
        except Exception:
            logger.warning("OpenAI API call failed", exc_info=True)
            return None

    def _call_anthropic(self, prompt: str) -> dict[str, Any] | None:
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "max_tokens": 512,
            "messages": [{"role": "user", "content": prompt}],
        }
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
            content = data["content"][0]["text"]
            usage = data.get("usage", {})
            input_tokens = usage.get("input_tokens", 0)
            output_tokens = usage.get("output_tokens", 0)
            cost = self._compute_cost(input_tokens, output_tokens)
            self._cost_tracker.record(
                provider="anthropic",
                model=self._model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost,
            )
            return _parse_response(content)
        except Exception:
            logger.warning("Anthropic API call failed", exc_info=True)
            return None

    def _compute_cost(self, input_tokens: int, output_tokens: int) -> float:
        rates = _PRICING.get(self._model, {"input": 0.0, "output": 0.0})
        return (input_tokens * rates["input"]) + (output_tokens * rates["output"])
