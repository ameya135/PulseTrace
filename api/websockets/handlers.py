from __future__ import annotations

import asyncio
import json
import logging
import os
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from api.redis_client import get_redis

logger = logging.getLogger(__name__)
router = APIRouter(tags=["websockets"])


def _ws_authorized(websocket: WebSocket) -> bool:
    """Defense-in-depth: mirror API key / JWT rules from middleware."""
    api_key = os.getenv("PULSETRACE_API_KEY", "").strip()
    jwt_secret = os.getenv("PULSETRACE_JWT_SECRET", "").strip()
    allow_insecure = os.getenv("PULSETRACE_ALLOW_INSECURE_NO_AUTH", "").lower() in (
        "1",
        "true",
        "yes",
    )
    if not api_key and not jwt_secret and allow_insecure:
        return True
    if api_key and websocket.query_params.get("api_key", "") == api_key:
        return True
    if api_key and websocket.headers.get("x-api-key", "") == api_key:
        return True
    auth = websocket.headers.get("authorization", "")
    if jwt_secret and auth.startswith("Bearer "):
        try:
            from api.auth import decode_access_token

            decode_access_token(auth[7:])
            return True
        except Exception:
            return False
    return False


async def _stream_bridge(ws: WebSocket, stream_key: str) -> None:
    if not _ws_authorized(ws):
        await ws.close(code=4401)
        return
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
                        payload = dict(data)
                        raw_inner = payload.get("data")
                        if isinstance(raw_inner, str):
                            try:
                                await ws.send_json(json.loads(raw_inner))
                                continue
                            except json.JSONDecodeError:
                                pass
                        await ws.send_json(payload)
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
async def ws_graph(websocket: WebSocket, session_id: UUID) -> None:
    if not _ws_authorized(websocket):
        await websocket.close(code=4401)
        return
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
                    return  # Client disconnected during send — clean exit
            await asyncio.sleep(0.5)
    except WebSocketDisconnect:
        pass
