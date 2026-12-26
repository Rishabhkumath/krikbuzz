"""Load & reconnect replay test for Krikbuzz Live WebSocket hub.

Verifies the evaluation requirement:
  - 50 concurrent WebSocket clients receive every simulated ball within 1.0 second.
  - A reconnecting client sending `since=<seq>` receives every missed ball, in order, before live ones.

Usage:
    python backend/tests/load_test_ws.py --url http://127.0.0.1:8000 --clients 50 --balls 5
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from typing import Any

import httpx
import websockets


async def run_client(
    ws_url: str,
    target_seqs: set[int],
    receive_times: dict[int, list[float]],
    received_by_client: dict[int, list[int]],
    client_id: int,
    ready_event: asyncio.Event,
    ready_counter: list[int],
    total_clients: int,
    stop_event: asyncio.Event,
) -> None:
    async with websockets.connect(ws_url, ping_interval=None, max_queue=256) as ws:
        # Wait for initial sync message so replay phase is complete before timing live balls
        while True:
            raw = await ws.recv()
            msg = json.loads(raw)
            if msg.get("type") == "sync":
                break

        ready_counter[0] += 1
        if ready_counter[0] >= total_clients:
            ready_event.set()

        while not stop_event.is_set():
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
            msg = json.loads(raw)
            if msg.get("type") == "ball":
                seq = int(msg["seq"])
                received_by_client[client_id].append(seq)
                if seq in target_seqs:
                    receive_times[seq].append(time.perf_counter())


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--clients", type=int, default=50)
    parser.add_argument("--balls", type=int, default=5)
    parser.add_argument("--admin-email", default=os.getenv("ADMIN_EMAIL", "admin@krikbuzz.live"))
    parser.add_argument("--admin-password", default=os.getenv("ADMIN_PASSWORD", "AdminPass123!"))
    args = parser.parse_args()

    ws_base = args.url.replace("http://", "ws://").replace("https://", "wss://")

    async with httpx.AsyncClient(base_url=args.url, timeout=15.0) as http:
        login = await http.post(
            "/api/auth/login",
            json={"email": args.admin_email, "password": args.admin_password},
        )
        login.raise_for_status()
        admin_token = login.json()["token"]
        headers = {"Authorization": f"Bearer {admin_token}"}

        # Pause auto simulator during precise latency measurement
        balls_meta = (await http.get("/api/matches/demo/balls?since=0")).json()
        start_seq = int(balls_meta["lastSeq"])

        target_seqs = {start_seq + i + 1 for i in range(args.balls)}
        receive_times: dict[int, list[float]] = {s: [] for s in target_seqs}
        received_by_client: dict[int, list[int]] = {i: [] for i in range(args.clients)}
        ready_event = asyncio.Event()
        stop_event = asyncio.Event()
        ready_counter = [0]

        ws_url = f"{ws_base}/ws?matchId=demo&since={start_seq}"
        tasks = [
            asyncio.create_task(
                run_client(
                    ws_url,
                    target_seqs,
                    receive_times,
                    received_by_client,
                    i,
                    ready_event,
                    ready_counter,
                    args.clients,
                    stop_event,
                )
            )
            for i in range(args.clients)
        ]

        await asyncio.wait_for(ready_event.wait(), timeout=15.0)
        print(f"All {args.clients} WebSocket clients connected and synced at seq={start_seq}.")

        sent_times: dict[int, float] = {}
        for i in range(args.balls):
            t0 = time.perf_counter()
            resp = await http.post("/api/matches/demo/simulate", json={"count": 1, "outcome": "1", "paused": True}, headers=headers)
            resp.raise_for_status()
            seq = int(resp.json()["balls"][0]["seq"])
            sent_times[seq] = t0
            await asyncio.sleep(0.25)

        # Wait up to 2s for every client to receive all balls
        deadline = time.perf_counter() + 2.0
        while time.perf_counter() < deadline:
            if all(len(receive_times[s]) >= args.clients for s in target_seqs):
                break
            await asyncio.sleep(0.05)

        stop_event.set()
        await asyncio.gather(*tasks, return_exceptions=True)

        # Evaluate latency
        max_latency_ms = 0.0
        missing_total = 0
        for seq in sorted(target_seqs):
            times = receive_times[seq]
            missing = args.clients - len(times)
            missing_total += missing
            worst = (max(times) - sent_times[seq]) * 1000 if times else float("inf")
            avg = (sum(t - sent_times[seq] for t in times) / len(times)) * 1000 if times else float("inf")
            max_latency_ms = max(max_latency_ms, worst)
            print(f"  seq={seq}: received={len(times)}/{args.clients}, avg={avg:.1f}ms, max={worst:.1f}ms")

        # Verify reconnect replay from start_seq
        async with websockets.connect(f"{ws_base}/ws?matchId=demo&since={start_seq}") as ws:
            replayed: list[int] = []
            while True:
                msg = json.loads(await ws.recv())
                if msg.get("type") == "ball":
                    replayed.append(int(msg["seq"]))
                elif msg.get("type") == "sync":
                    break
        expected = sorted(target_seqs)
        replay_ok = replayed == expected
        print(f"Reconnect replay since={start_seq}: {'PASS' if replay_ok else 'FAIL'} ({replayed})")

        # Resume auto simulator
        await http.post("/api/matches/demo/simulate", json={"count": 1, "paused": False}, headers=headers)

        assert missing_total == 0, f"Missing deliveries: {missing_total}"
        assert max_latency_ms < 1000.0, f"Exceeded 1s SLA: {max_latency_ms:.1f}ms"
        assert replay_ok, f"Replay mismatch: got {replayed}, expected {expected}"
        print(f"\nPASS: {args.clients} clients received all {args.balls} balls within {max_latency_ms:.1f}ms (<1000ms).")


if __name__ == "__main__":
    asyncio.run(main())
