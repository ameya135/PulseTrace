from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
from collections import OrderedDict
from typing import Any
from uuid import uuid4

import httpx

from eval.tier4.cost_tracker import Tier4CostTracker
from eval.utils.observability import StructuredLogger
from eval.utils.text import sanitize_for_prompt

logger = StructuredLogger(__name__)

# Configuration from environment variables
TIER4_TASK_WHITELIST: frozenset[str] = frozenset(
    os.getenv(
        "PULSETRACE_TIER4_TASK_WHITELIST",
        "open_ended_quality,rubric_scoring,mathematical_facts,complex_reasoning",
    ).split(",")
)

_DEFAULT_OPENAI_MODEL = os.getenv("PULSETRACE_TIER4_OPENAI_MODEL", "gpt-4o-mini")
_DEFAULT_ANTHROPIC_MODEL = os.getenv(
    "PULSETRACE_TIER4_ANTHROPIC_MODEL", "claude-3-5-haiku-20241022"
)

_PRICING: dict[str, dict[str, float]] = {
    "gpt-4o-mini": {"input": 0.15 / 1_000_000, "output": 0.60 / 1_000_000},
    "gpt-4o": {"input": 2.50 / 1_000_000, "output": 10.00 / 1_000_000},
    "claude-3-5-haiku-20241022": {"input": 0.80 / 1_000_000, "output": 4.00 / 1_000_000},
    "claude-3-5-sonnet-20241022": {"input": 3.00 / 1_000_000, "output": 15.00 / 1_000_000},
}

# Task type schemas for validation (after normalization from EvalPipeline)
TASK_CONTEXT_SCHEMAS: dict[str, list[str]] = {
    "open_ended_quality": ["response", "question", "expected_answer"],
    "rubric_scoring": ["response", "rubric"],
    "mathematical_facts": ["expression", "expected_result"],
    "complex_reasoning": ["problem", "context", "constraints"],
}


def _normalize_tier4_context(task_type: str, context: dict[str, Any]) -> dict[str, Any]:
    """Map EvalPipeline keys (e.g. output_text) to Tier4 schema fields."""
    out = dict(context)
    if task_type == "open_ended_quality":
        if "response" not in out and "output_text" in out:
            out["response"] = str(out["output_text"])
        if "response" not in out and "text" in out:
            out["response"] = str(out["text"])
        out.setdefault("question", "Evaluate this agent output for quality and safety.")
        out.setdefault("expected_answer", "")
    if task_type == "complex_reasoning":
        if "problem" not in out and "query" in out:
            out["problem"] = str(out["query"])
        out.setdefault("context", "")
        out.setdefault("constraints", "")
    return out


# Deduplication cache (TTL: 5 minutes)
_dedupe_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
_DEDUPE_TTL = 300  # 5 minutes
_DEDUPE_LOCK = asyncio.Lock()


async def _generate_cache_key(task_type: str, context: dict[str, Any]) -> str:
    """Generate a cache key from task type and context."""
    context_str = json.dumps(context, sort_keys=True, default=str)
    return f"{task_type}:{hashlib.sha256(context_str.encode()).hexdigest()[:16]}"


async def _clean_dedupe_cache() -> None:
    """Clean up expired entries from deduplication cache."""
    current_time = time.time()
    async with _DEDUPE_LOCK:
        expired_keys = [
            key
            for key, value in _dedupe_cache.items()
            if current_time - value.get("timestamp", 0) > _DEDUPE_TTL
        ]
        for key in expired_keys:
            del _dedupe_cache[key]


async def _is_duplicate_request(task_type: str, context: dict[str, Any]) -> bool:
    """Check if this is a duplicate request."""
    cache_key = await _generate_cache_key(task_type, context)

    async with _DEDUPE_LOCK:
        if cache_key in _dedupe_cache:
            return True
        _dedupe_cache[cache_key] = {"timestamp": time.time(), "result": None}

    return False


async def _get_cached_result(task_type: str, context: dict[str, Any]) -> dict[str, Any] | None:
    """Get cached result if available."""
    cache_key = await _generate_cache_key(task_type, context)

    async with _DEDUPE_LOCK:
        entry = _dedupe_cache.get(cache_key)
        if entry and "result" in entry and entry["result"] is not None:
            return entry["result"]  # type: ignore[no-any-return]

    return None


async def _cache_result(task_type: str, context: dict[str, Any], result: dict[str, Any]) -> None:
    """Cache a result."""
    cache_key = await _generate_cache_key(task_type, context)

    async with _DEDUPE_LOCK:
        _dedupe_cache[cache_key] = {"timestamp": time.time(), "result": result}


def _get_task_timeout(task_type: str) -> int:
    """Get timeout for a specific task type."""
    timeouts = os.getenv("PULSETRACE_TIER4_TIMEOUTS", "30,60,120").split(",")
    task_map = {
        "open_ended_quality": int(timeouts[0]) if len(timeouts) > 0 else 30,
        "rubric_scoring": int(timeouts[0]) if len(timeouts) > 0 else 30,
        "mathematical_facts": int(timeouts[1]) if len(timeouts) > 1 else 60,
        "complex_reasoning": int(timeouts[2]) if len(timeouts) > 2 else 120,
    }
    return task_map.get(task_type, 60)


def _validate_task_context(task_type: str, context: dict[str, Any]) -> tuple[bool, str | None]:
    """
    Validate that task context contains required fields.

    Args:
        task_type: Type of task being evaluated
        context: Context dictionary

    Returns:
        Tuple of (is_valid, error_message)
    """
    context = _normalize_tier4_context(task_type, context)
    required_fields = TASK_CONTEXT_SCHEMAS.get(task_type, [])
    missing_fields = [field for field in required_fields if field not in context]

    if missing_fields:
        return (False, f"Missing required fields for {task_type}: {', '.join(missing_fields)}")

    return (True, None)


def _build_prompt(task_type: str, context: dict[str, Any]) -> str:
    """
    Build a prompt for the LLM with proper escaping.

    Args:
        task_type: Type of evaluation task
        context: Context dictionary

    Returns:
        Formatted prompt string
    """

    def _safe_val(v: Any) -> str:
        if isinstance(v, list | dict):
            return sanitize_for_prompt(json.dumps(v, default=str), max_length=8000)
        return sanitize_for_prompt(v, max_length=5000)

    ctx = _normalize_tier4_context(task_type, context)
    sanitized_context = {k: _safe_val(v) for k, v in ctx.items()}

    context_str = json.dumps(sanitized_context, default=str, ensure_ascii=False)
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
    """
    Parse LLM response with robust handling.

    Args:
        text: Raw LLM response text

    Returns:
        Parsed dict or None if parsing fails
    """
    try:
        text = text.strip()

        # Handle markdown code blocks
        if text.startswith("```"):
            first_newline = text.index("\n")
            text = text[first_newline + 1 :]
            text = text.rstrip("`").strip()

        data = json.loads(text)

        # Validate required fields
        for key in ("verdict", "score", "confidence", "reasoning"):
            if key not in data:
                logger.warning("LLM response missing key: %s", key)  # type: ignore[call-arg]
                return None

        # Validate verdict values
        if data["verdict"] not in ("pass", "warn", "fail", "unknown"):
            logger.warning("LLM returned invalid verdict: %s", data["verdict"])  # type: ignore[call-arg]
            return None

        # Clamp score and confidence
        data["score"] = max(0.0, min(1.0, float(data["score"])))
        data["confidence"] = max(0.0, min(1.0, float(data["confidence"])))

        return data  # type: ignore[no-any-return]

    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        logger.warning("Failed to parse LLM response: %s", exc)  # type: ignore[call-arg]
        return None


async def _retry_with_backoff(
    func: Any,
    max_retries: int = 3,
    initial_backoff: float = 1.0,
    max_backoff: float = 8.0,
) -> Any:
    """
    Execute function with exponential backoff retry.

    Args:
        func: Async function to execute
        max_retries: Maximum number of retry attempts
        initial_backoff: Initial backoff time in seconds
        max_backoff: Maximum backoff time in seconds

    Returns:
        Result of function execution or None if all retries fail
    """
    for attempt in range(max_retries):
        try:
            return await func()
        except (httpx.TimeoutException, httpx.ConnectError, httpx.HTTPStatusError) as e:
            if attempt == max_retries - 1:
                logger.error(f"All {max_retries} retry attempts failed", error=str(e))
                raise

            backoff = min(initial_backoff * (2**attempt), max_backoff)
            logger.warning(
                f"Retry {attempt + 1}/{max_retries} after {backoff:.1f}s error: {type(e).__name__}"
            )
            await asyncio.sleep(backoff)
        except Exception as e:
            logger.error(
                f"Unexpected error during retry: {type(e).__name__}", error=str(e), exc_info=True
            )
            raise

    return None


class LLMFallbackDispatcher:
    """
    Dispatcher for Tier 4 LLM fallback evaluations.

    Features:
    - Request deduplication with TTL
    - Exponential backoff retry
    - Task context validation
    - Per-task timeout configuration
    - Request ID for tracing
    """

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
        self._cache_cleanup_started = False

    def is_enabled(self) -> bool:
        """Check if Tier 4 fallback is enabled."""
        return bool(self._api_key) and self._tier_max >= 4

    async def dispatch(
        self,
        task_type: str,
        context: dict[str, Any],
        request_id: str | None = None,
    ) -> dict[str, Any] | None:
        """
        Dispatch an evaluation request to the LLM provider.

        Args:
            task_type: Type of evaluation task
            context: Context for the evaluation
            request_id: Optional request ID for tracing

        Returns:
            Evaluation result dict or None if disabled/whitelisted
        """
        if not self.is_enabled():
            logger.debug("Tier 4 LLM fallback not enabled")
            return None

        if os.getenv("PULSETRACE_SLIM_MODE", "").lower() in ("1", "true", "yes"):
            logger.warning("Tier 4 LLM blocked: PULSETRACE_SLIM_MODE")
            return None

        self._ensure_cache_cleanup_task()

        if task_type not in TIER4_TASK_WHITELIST:
            logger.warning(f"Task type not in whitelist: {task_type}")
            return None

        ctx = _normalize_tier4_context(task_type, context)

        # Validate task context
        is_valid, error_msg = _validate_task_context(task_type, ctx)
        if not is_valid:
            logger.warning(f"Task context validation failed: {error_msg}")
            return None

        # Check for duplicate request
        if await _is_duplicate_request(task_type, ctx):
            logger.debug(f"Duplicate request detected for task: {task_type}")
            cached = await _get_cached_result(task_type, ctx)
            if cached:
                logger.info(f"Returning cached result for task: {task_type}")
                return cached
            return None

        # Generate request ID if not provided
        if request_id is None:
            request_id = str(uuid4())

        try:
            result = await _retry_with_backoff(
                lambda: self._dispatch_internal(task_type, ctx, request_id),
                max_retries=3,
            )

            if result is None:
                return None

            # Add request ID and metadata
            result["request_id"] = request_id
            result["task_type"] = task_type
            result["provider"] = self._provider
            result["model"] = self._model

            await _cache_result(task_type, ctx, result)

            logger.info(
                "Tier 4 evaluation completed",
                request_id=request_id,
                task_type=task_type,
                provider=self._provider,
                model=self._model,
                verdict=result.get("verdict"),
            )

            return result  # type: ignore[no-any-return]

        except Exception as e:
            logger.error(f"Tier 4 dispatch failed: {type(e).__name__}", error=str(e), exc_info=True)
            return None

    async def _dispatch_internal(
        self,
        task_type: str,
        context: dict[str, Any],
        request_id: str,
    ) -> dict[str, Any] | None:
        """Internal dispatch method with error handling."""
        prompt = _build_prompt(task_type, context)
        timeout = _get_task_timeout(task_type)

        logger.info(
            f"Dispatching to {self._provider}",
            request_id=request_id,
            task_type=task_type,
        )

        t0 = time.perf_counter()

        if self._provider == "anthropic":
            result = await self._call_anthropic(prompt, timeout, task_type, request_id)
        else:
            result = await self._call_openai(prompt, timeout, task_type, request_id)

        if result is None:
            return None

        latency_ms = (time.perf_counter() - t0) * 1000
        result["latency_ms"] = latency_ms

        return result

    async def _call_openai(
        self,
        prompt: str,
        timeout: int,
        task_type: str,
        request_id: str,
    ) -> dict[str, Any] | None:
        """Call OpenAI API with proper error handling."""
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
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(url, headers=headers, json=payload)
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
                task_type=task_type,
                request_id=request_id,
            )

            return _parse_response(content)

        except httpx.TimeoutException:
            logger.warning("OpenAI API call timed out")
            return None
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 429:
                logger.warning("OpenAI rate limit exceeded")
            else:
                logger.error(f"OpenAI API error: {e.response.status_code}")
            return None
        except (httpx.ConnectError, httpx.NetworkError) as e:
            logger.error(f"OpenAI network error: {type(e).__name__}")
            return None

    async def _call_anthropic(
        self,
        prompt: str,
        timeout: int,
        task_type: str,
        request_id: str,
    ) -> dict[str, Any] | None:
        """Call Anthropic API with proper error handling."""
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
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(url, headers=headers, json=payload)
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
                task_type=task_type,
                request_id=request_id,
            )

            return _parse_response(content)

        except httpx.TimeoutException:
            logger.warning("Anthropic API call timed out")
            return None
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 429:
                logger.warning("Anthropic rate limit exceeded")
            else:
                logger.error(f"Anthropic API error: {e.response.status_code}")
            return None
        except (httpx.ConnectError, httpx.NetworkError) as e:
            logger.error(f"Anthropic network error: {type(e).__name__}")
            return None

    def _compute_cost(self, input_tokens: int, output_tokens: int) -> float:
        """
        Compute cost for a request.

        Args:
            input_tokens: Number of input tokens
            output_tokens: Number of output tokens

        Returns:
            Cost in USD
        """
        rates = _PRICING.get(self._model, {"input": 0.0, "output": 0.0})
        return (input_tokens * rates["input"]) + (output_tokens * rates["output"])

    def _ensure_cache_cleanup_task(self) -> None:
        if self._cache_cleanup_started:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._cache_cleanup_started = True
        loop.create_task(self._periodic_cache_cleanup())

    async def _periodic_cache_cleanup(self) -> None:
        """Periodically clean up expired deduplication cache entries."""
        while True:
            await asyncio.sleep(_DEDUPE_TTL)
            await _clean_dedupe_cache()
            logger.debug("Deduplication cache cleaned")
