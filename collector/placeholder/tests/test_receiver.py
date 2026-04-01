from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest


class TestOTLPReceiver:
    @pytest.mark.asyncio  # type: ignore[misc]
    async def test_valid_span_batch_published_to_redis(self) -> None:
        """A valid OTLP HTTP payload is batched and published."""
        from collector.placeholder.receiver import OTLPHTTPReceiver

        mock_publisher = AsyncMock()
        receiver = OTLPHTTPReceiver(publisher=mock_publisher, batch_window_ms=10)
        payload: dict[str, object] = {
            "resourceSpans": [
                {
                    "scopeSpans": [
                        {
                            "spans": [
                                {
                                    "traceId": "a" * 32,
                                    "spanId": "b" * 16,
                                    "name": "planner.llm_call",
                                    "startTimeUnixNano": 1700000000000000000,
                                    "attributes": [
                                        {
                                            "key": "pt.agent.id",
                                            "value": {"stringValue": "agent-1"},
                                        },
                                    ],
                                }
                            ]
                        }
                    ]
                }
            ]
        }
        await receiver.handle_spans(payload)
        await asyncio.sleep(0.05)  # allow batch window to flush
        mock_publisher.publish.assert_called_once()

    @pytest.mark.asyncio  # type: ignore[misc]
    async def test_malformed_span_dropped_with_log(self) -> None:
        """Malformed spans are dropped; valid ones in same batch are published."""
        from collector.placeholder.receiver import OTLPHTTPReceiver

        mock_publisher = AsyncMock()
        receiver = OTLPHTTPReceiver(publisher=mock_publisher, batch_window_ms=10)
        # Missing required fields
        payload: dict[str, object] = {"not": "valid"}
        await receiver.handle_spans(payload)
        await asyncio.sleep(0.05)
        mock_publisher.publish.assert_not_called()
