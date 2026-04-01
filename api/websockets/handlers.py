from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from api.redis_client import get_redis

logger = logging.getLogger(__name__)
router = APIRouter(tags=["websockets"])


async def _stream_bridge(ws: WebSocket, stream_key: str) -> None:
    redis = get_redis()
    await ws.accept()
    last_id = "$"
    try:
        while True:
            results = await redis.xread({stream_key: last_id}, count=10, block=100)
            for _, messages in results:
                for msg_id, data in messages:
                    last_id = msg_id
                    try:
                        await ws.send_json(data)
                    except Exception:
                        logger.debug("WebSocket send failed on %s", stream_key)
                        return
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.warning("WebSocket stream bridge error on %s: %s", stream_key, exc)


@router.websocket("/ws/traces")  # type: ignore[misc]
async def ws_traces(websocket: WebSocket) -> None:
    await _stream_bridge(websocket, "pt:stream:spans")


@router.websocket("/ws/alerts")  # type: ignore[misc]
async def ws_alerts(websocket: WebSocket) -> None:
    await _stream_bridge(websocket, "pt:stream:alerts")


@router.websocket("/ws/evaluations")  # type: ignore[misc]
async def ws_evaluations(websocket: WebSocket) -> None:
    await _stream_bridge(websocket, "pt:stream:eval_results")


@router.websocket("/ws/graph/{session_id}")  # type: ignore[misc]
async def ws_graph(websocket: WebSocket, session_id: str) -> None:
    redis = get_redis()
    await websocket.accept()
    try:
        while True:
            graph_json = await redis.get(f"pt:graph:{session_id}")
            if graph_json:
                try:
                    data = json.loads(graph_json)
                    await websocket.send_json({"event_type": "graph_update", "data": data})
                except Exception:
                    logger.debug("Graph WS JSON parse/send error for session %s", session_id)
            await asyncio.sleep(0.5)
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.warning("Graph WS error for session %s: %s", session_id, exc)
