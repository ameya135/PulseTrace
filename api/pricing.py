from __future__ import annotations

from dataclasses import dataclass, field

# Per-million-token pricing (input_price, output_price) in USD
PRICING_TABLE: dict[str, tuple[float, float]] = {
    # OpenAI
    "gpt-4o": (5.00, 15.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4-turbo": (10.00, 30.00),
    "gpt-3.5-turbo": (0.50, 1.50),
    # Anthropic
    "claude-3-5-sonnet-20241022": (3.00, 15.00),
    "claude-3-5-haiku-20241022": (0.80, 4.00),
    "claude-3-opus-20240229": (15.00, 75.00),
    # Google
    "gemini-1.5-pro": (1.25, 5.00),
    "gemini-1.5-flash": (0.075, 0.30),
    "gemini-2.0-flash": (0.10, 0.40),
    # Mistral
    "mistral-large-latest": (2.00, 6.00),
    "mistral-small-latest": (0.20, 0.60),
    # Meta (via Groq/Together)
    "llama-3.1-70b-instruct": (0.59, 0.79),
    "llama-3.1-8b-instruct": (0.05, 0.08),
}


def compute_cost(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """Return cost in USD for the given model and token counts.

    Returns None if the model is not in the pricing table.
    Pricing is per-million tokens.
    """
    entry = PRICING_TABLE.get(model)
    if entry is None:
        return None
    input_price_per_m, output_price_per_m = entry
    return (input_tokens * input_price_per_m + output_tokens * output_price_per_m) / 1_000_000


def _combined_price(model: str) -> float:
    """Return input + output price per million tokens (used for ratio comparisons)."""
    entry = PRICING_TABLE[model]
    return entry[0] + entry[1]


def get_cheaper_models(model: str, max_price_ratio: float = 0.5) -> list[str]:
    """Return models whose combined per-million price is within max_price_ratio of model's price.

    The reference model itself is excluded from the result.
    Returns an empty list if the model is not in the pricing table.
    """
    if model not in PRICING_TABLE:
        return []
    ref_price = _combined_price(model)
    threshold = ref_price * max_price_ratio
    return [m for m in PRICING_TABLE if m != model and _combined_price(m) <= threshold]


@dataclass
class CostOverrunSignal:
    """Data structure representing a cost-overrun circuit breaker trigger.

    Consumed by Task 2.3's circuit breaker engine.
    """

    agent_id: str
    session_id: str
    current_cost_usd: float
    threshold_usd: float
    overrun_ratio: float  # current_cost_usd / threshold_usd
    trigger_type: str = field(default="cost_overrun")
