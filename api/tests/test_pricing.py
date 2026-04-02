from __future__ import annotations

from api.pricing import (
    PRICING_TABLE,
    CostOverrunSignal,
    compute_cost,
    get_cheaper_models,
)


class TestComputeCost:
    def test_known_model_returns_correct_usd(self) -> None:
        # gpt-4o: $5.00/M input, $15.00/M output
        # 1_000 input + 500 output tokens
        # = (1000 * 5.00 + 500 * 15.00) / 1_000_000
        # = (5000 + 7500) / 1_000_000 = 0.0125
        cost = compute_cost("gpt-4o", 1_000, 500)
        assert cost is not None
        assert abs(cost - 0.0125) < 1e-9

    def test_cheap_model_correct_usd(self) -> None:
        # gpt-4o-mini: $0.15/M input, $0.60/M output
        # 2_000_000 input, 1_000_000 output
        # = (2_000_000 * 0.15 + 1_000_000 * 0.60) / 1_000_000
        # = (300_000 + 600_000) / 1_000_000 = 0.90
        cost = compute_cost("gpt-4o-mini", 2_000_000, 1_000_000)
        assert cost is not None
        assert abs(cost - 0.90) < 1e-9

    def test_unknown_model_returns_none(self) -> None:
        assert compute_cost("unknown-model-xyz", 100, 100) is None

    def test_zero_tokens(self) -> None:
        cost = compute_cost("gpt-4o", 0, 0)
        assert cost == 0.0

    def test_anthropic_model(self) -> None:
        # claude-3-5-sonnet-20241022: $3.00/M input, $15.00/M output
        # 1_000_000 input, 0 output => $3.00
        cost = compute_cost("claude-3-5-sonnet-20241022", 1_000_000, 0)
        assert cost is not None
        assert abs(cost - 3.00) < 1e-9

    def test_google_flash_model(self) -> None:
        # gemini-1.5-flash: $0.075/M input, $0.30/M output
        # 1_000_000 input, 1_000_000 output => 0.075 + 0.30 = 0.375
        cost = compute_cost("gemini-1.5-flash", 1_000_000, 1_000_000)
        assert cost is not None
        assert abs(cost - 0.375) < 1e-9

    def test_all_pricing_table_models_return_float(self) -> None:
        for model in PRICING_TABLE:
            result = compute_cost(model, 1000, 500)
            assert isinstance(result, float), f"Expected float for {model}, got {result!r}"
            assert result >= 0.0


class TestGetCheaperModels:
    def test_gpt4o_returns_cheaper_models(self) -> None:
        # gpt-4o combined = 5.00 + 15.00 = 20.00 /M
        # threshold at 50% = 10.00 /M
        cheaper = get_cheaper_models("gpt-4o")
        assert len(cheaper) > 0
        # gpt-4o-mini combined = 0.15 + 0.60 = 0.75 /M — well under threshold
        assert "gpt-4o-mini" in cheaper
        # gemini-1.5-flash: 0.075 + 0.30 = 0.375 — well under
        assert "gemini-1.5-flash" in cheaper

    def test_reference_model_excluded_from_result(self) -> None:
        cheaper = get_cheaper_models("gpt-4o")
        assert "gpt-4o" not in cheaper

    def test_expensive_model_not_in_cheaper_list(self) -> None:
        # claude-3-opus combined = 15.00 + 75.00 = 90.00 /M — much more than gpt-4o (20/M)
        cheaper = get_cheaper_models("gpt-4o")
        assert "claude-3-opus-20240229" not in cheaper

    def test_unknown_model_returns_empty_list(self) -> None:
        result = get_cheaper_models("nonexistent-model")
        assert result == []

    def test_cheapest_model_may_have_no_cheaper_options(self) -> None:
        # llama-3.1-8b-instruct combined = 0.05 + 0.08 = 0.13 /M
        # at 50% threshold = 0.065 — nothing cheaper in the table
        cheaper = get_cheaper_models("llama-3.1-8b-instruct")
        assert cheaper == []

    def test_custom_ratio(self) -> None:
        # gpt-4-turbo combined = 10.00 + 30.00 = 40.00/M, 10% threshold = 4.00/M
        cheaper = get_cheaper_models("gpt-4-turbo", max_price_ratio=0.10)
        # llama-3.1-8b-instruct = 0.13/M — under 4.00/M
        assert "llama-3.1-8b-instruct" in cheaper
        # gemini-1.5-flash = 0.375/M — under 4.00/M
        assert "gemini-1.5-flash" in cheaper
        # gpt-4o-mini = 0.75/M — under 4.00/M
        assert "gpt-4o-mini" in cheaper
        # gpt-4o = 20.00/M — above threshold
        assert "gpt-4o" not in cheaper


class TestCostOverrunSignal:
    def test_construction(self) -> None:
        sig = CostOverrunSignal(
            agent_id="agent-abc",
            session_id="sess-123",
            current_cost_usd=1.50,
            threshold_usd=1.00,
            overrun_ratio=1.50,
        )
        assert sig.trigger_type == "cost_overrun"
        assert sig.agent_id == "agent-abc"
        assert sig.session_id == "sess-123"
        assert sig.overrun_ratio == 1.50

    def test_custom_trigger_type(self) -> None:
        sig = CostOverrunSignal(
            agent_id="a",
            session_id="s",
            current_cost_usd=2.0,
            threshold_usd=1.0,
            overrun_ratio=2.0,
            trigger_type="custom_trigger",
        )
        assert sig.trigger_type == "custom_trigger"

    def test_overrun_ratio_computed_correctly(self) -> None:
        current = 3.75
        threshold = 2.50
        sig = CostOverrunSignal(
            agent_id="a",
            session_id="s",
            current_cost_usd=current,
            threshold_usd=threshold,
            overrun_ratio=current / threshold,
        )
        assert abs(sig.overrun_ratio - 1.5) < 1e-9
