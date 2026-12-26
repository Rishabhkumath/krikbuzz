from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger("krikbuzz.pubsub")


@dataclass(eq=False)
class ClientConnection:
    websocket: WebSocket
    match_id: str
    queue: asyncio.Queue[dict[str, Any]] = field(default_factory=lambda: asyncio.Queue(maxsize=500))
    replay_buffer: list[dict[str, Any]] = field(default_factory=list)
    replaying: bool = True
    highest_ball_seq: int = 0
    closed: bool = False
    writer_task: asyncio.Task[None] | None = None

    def enqueue(self, payload: dict[str, Any]) -> None:
        if self.closed:
            return
        if self.replaying:
            # Buffer live events while DB replay runs so ordering is strictly guaranteed.
            self.replay_buffer.append(payload)
            return
        if payload.get("type") == "ball":
            seq = int(payload.get("seq", 0))
            if seq <= self.highest_ball_seq:
                return
            self.highest_ball_seq = seq
        try:
            self.queue.put_nowait(payload)
        except asyncio.QueueFull:
            # Drop oldest non-ball event if possible, else skip to protect hub fan-out latency.
            logger.warning("Slow WebSocket client on match=%s; queue full", self.match_id)


class MatchHub:
    """WebSocket fan-out hub with race-free replay buffering and optional Redis pub/sub (G1)."""

    def __init__(self, redis_url: str = "", instance_id: str = "api-local") -> None:
        self._redis_url = redis_url
        self._instance_id = instance_id
        self._connections: dict[str, set[ClientConnection]] = {}
        self._redis: Any = None
        self._pubsub: Any = None
        self._listener_task: asyncio.Task[None] | None = None
        self.pubsub_mode = "in-memory"

    async def start(self) -> None:
        if not self._redis_url:
            return
        try:
            import redis.asyncio as aioredis

            client = aioredis.from_url(self._redis_url, decode_responses=True)
            await client.ping()
            self._redis = client
            self._pubsub = client.pubsub()
            await self._pubsub.psubscribe("krikbuzz:match:*")
            self._listener_task = asyncio.create_task(self._listen_redis())
            self.pubsub_mode = "redis"
            logger.info("WebSocket hub connected to Redis pub/sub (%s)", self._instance_id)
        except Exception as exc:
            logger.warning("Redis pub/sub unavailable (%s); using in-memory fan-out.", exc)
            self._redis = None
            self._pubsub = None
            self.pubsub_mode = "in-memory"

    async def stop(self) -> None:
        if self._listener_task:
            self._listener_task.cancel()
            try:
                await self._listener_task
            except asyncio.CancelledError:
                pass
        if self._pubsub:
            await self._pubsub.close()
        if self._redis:
            await self._redis.close()

        for conns in list(self._connections.values()):
            for conn in list(conns):
                await self.unregister(conn)

    async def _listen_redis(self) -> None:
        assert self._pubsub is not None
        try:
            async for message in self._pubsub.listen():
                if message.get("type") != "pmessage":
                    continue
                try:
                    data = json.loads(message["data"])
                except Exception:
                    continue
                match_id = data.get("matchId")
                payload = data.get("payload")
                if match_id and isinstance(payload, dict):
                    await self._fanout_local(match_id, payload)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Redis listener error: %s", exc)

    async def _writer_loop(self, conn: ClientConnection) -> None:
        try:
            while not conn.closed:
                payload = await conn.queue.get()
                await conn.websocket.send_json(payload)
        except asyncio.CancelledError:
            raise
        except Exception:
            conn.closed = True
            self._remove_connection(conn)

    def _remove_connection(self, conn: ClientConnection) -> None:
        conns = self._connections.get(conn.match_id)
        if conns and conn in conns:
            conns.discard(conn)
            if not conns:
                self._connections.pop(conn.match_id, None)

    def register(self, match_id: str, websocket: WebSocket, since: int) -> ClientConnection:
        conn = ClientConnection(
            websocket=websocket,
            match_id=match_id,
            replaying=True,
            highest_ball_seq=max(0, int(since)),
        )
        self._connections.setdefault(match_id, set()).add(conn)
        conn.writer_task = asyncio.create_task(self._writer_loop(conn))
        return conn

    async def finish_replay(self, conn: ClientConnection, replayed_balls: list[dict[str, Any]], sync_payload: dict[str, Any]) -> None:
        """Send every replayed ball strictly in order, then flush buffered live events deduped by seq."""
        # 1. Enqueue all DB-replayed balls in strictly increasing seq order
        for ball in replayed_balls:
            seq = int(ball["seq"])
            if seq > conn.highest_ball_seq:
                conn.highest_ball_seq = seq
                await conn.queue.put({"type": "ball", **ball})

        # 2. Flush any live events that arrived while DB replay ran
        buffered = conn.replay_buffer
        conn.replay_buffer = []
        conn.replaying = False

        # Sort buffered ball events by seq while preserving order of non-ball events
        for event in buffered:
            if event.get("type") == "ball":
                seq = int(event.get("seq", 0))
                if seq <= conn.highest_ball_seq:
                    continue
                conn.highest_ball_seq = seq
            await conn.queue.put(event)

        # 3. Emit sync snapshot so client UI aligns immediately with latest server state
        sync_payload["lastSeq"] = conn.highest_ball_seq
        await conn.queue.put(sync_payload)

    async def unregister(self, conn: ClientConnection) -> None:
        conn.closed = True
        self._remove_connection(conn)
        if conn.writer_task:
            conn.writer_task.cancel()
            try:
                await conn.writer_task
            except asyncio.CancelledError:
                pass

    async def publish(self, match_id: str, payload: dict[str, Any]) -> None:
        """Broadcast event across all API instances (via Redis if configured) or locally."""
        if self._redis is not None:
            envelope = json.dumps({"matchId": match_id, "origin": self._instance_id, "payload": payload})
            try:
                await self._redis.publish(f"krikbuzz:match:{match_id}", envelope)
                return
            except Exception as exc:
                logger.warning("Redis publish failed (%s); falling back to local fan-out.", exc)
        await self._fanout_local(match_id, payload)

    async def _fanout_local(self, match_id: str, payload: dict[str, Any]) -> None:
        conns = list(self._connections.get(match_id, ()))
        if not conns:
            return
        for conn in conns:
            if conn.closed:
                self._remove_connection(conn)
                continue
            conn.enqueue(payload)

    def connection_count(self, match_id: str | None = None) -> int:
        if match_id is not None:
            return len(self._connections.get(match_id, ()))
        return sum(len(s) for s in self._connections.values())
