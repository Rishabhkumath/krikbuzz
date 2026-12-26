from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.ai import AIService
from app.cricket import (
    compute_match_snapshot,
    generate_delivery,
    is_over_just_completed,
    now_iso,
)
from app.pubsub import MatchHub
from app.repository import BaseRepository

logger = logging.getLogger("krikbuzz.sim")


class MatchEngine:
    """Coordinates ball generation, scorecard updates, prediction scoring, AI tasks, and demo loop."""

    def __init__(
        self,
        *,
        repo: BaseRepository,
        hub: MatchHub,
        ai: AIService,
        sim_interval_seconds: float = 2.5,
        cycle_pause_seconds: float = 5.0,
        enable_simulator: bool = True,
    ) -> None:
        self.repo = repo
        self.hub = hub
        self.ai = ai
        self.sim_interval_seconds = sim_interval_seconds
        self.cycle_pause_seconds = cycle_pause_seconds
        self.enable_simulator = enable_simulator
        self.paused = False
        self._locks: dict[str, asyncio.Lock] = {}
        self._loop_task: asyncio.Task[None] | None = None
        self._bg_tasks: set[asyncio.Task[None]] = set()
        self._stopping = False

    def _get_lock(self, match_id: str) -> asyncio.Lock:
        lock = self._locks.get(match_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[match_id] = lock
        return lock

    def _spawn(self, coro: Any) -> None:
        task = asyncio.create_task(coro)
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)

    async def start(self) -> None:
        if self.enable_simulator:
            self._stopping = False
            self._loop_task = asyncio.create_task(self._demo_loop())
            logger.info("Demo match simulator started (interval=%.2fs)", self.sim_interval_seconds)

    async def stop(self) -> None:
        self._stopping = True
        if self._loop_task:
            self._loop_task.cancel()
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass
        for t in list(self._bg_tasks):
            t.cancel()
        if self._bg_tasks:
            await asyncio.gather(*self._bg_tasks, return_exceptions=True)

    async def get_snapshot(self, match_id: str) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
        match = await self.repo.get_match(match_id)
        if not match:
            raise KeyError(f"Match '{match_id}' not found")
        cycle = int(match.get("currentCycle", 1))
        cycle_balls = await self.repo.get_cycle_balls(match_id, cycle)
        last_seq = await self.repo.get_last_seq(match_id)
        summaries = await self.repo.get_innings_summaries(match_id, cycle)
        snapshot = compute_match_snapshot(match, cycle_balls, cycle=cycle, last_seq=last_seq, summaries=summaries)
        return match, snapshot, cycle_balls

    async def start_new_cycle(self, match_id: str) -> dict[str, Any]:
        """Start a fresh match cycle while keeping ball seq strictly monotonically increasing."""
        match = await self.repo.get_match(match_id)
        if not match:
            raise KeyError(f"Match '{match_id}' not found")
        new_cycle = int(match.get("currentCycle", 1)) + 1
        await self.repo.update_match_state(match_id, status="live", current_cycle=new_cycle)
        _, snapshot, _ = await self.get_snapshot(match_id)
        await self.hub.publish(
            match_id,
            {
                "type": "cycle_reset",
                "matchId": match_id,
                "cycle": new_cycle,
                "scorecard": snapshot["scorecard"],
                "predictionWindow": snapshot["predictionWindow"],
            },
        )
        return snapshot

    async def step_match(
        self,
        match_id: str,
        *,
        forced_outcome: str = "auto",
        auto_restart_if_complete: bool = True,
    ) -> dict[str, Any]:
        """Atomically record the next delivery, broadcast immediately (<1s), and run async AI & scoring."""
        lock = self._get_lock(match_id)
        async with lock:
            match = await self.repo.get_match(match_id)
            if not match:
                raise KeyError(f"Match '{match_id}' not found")

            cycle = int(match.get("currentCycle", 1))
            cycle_balls = await self.repo.get_cycle_balls(match_id, cycle)
            summaries = await self.repo.get_innings_summaries(match_id, cycle)
            pre_seq = await self.repo.get_last_seq(match_id)
            pre_snapshot = compute_match_snapshot(match, cycle_balls, cycle=cycle, last_seq=pre_seq, summaries=summaries)

            if pre_snapshot["matchComplete"]:
                if not auto_restart_if_complete:
                    return {"ball": None, "snapshot": pre_snapshot, "scoredPredictions": []}
                cycle += 1
                await self.repo.update_match_state(match_id, status="live", current_cycle=cycle)
                cycle_balls = []
                summaries = []
                pre_snapshot = compute_match_snapshot(match, cycle_balls, cycle=cycle, last_seq=pre_seq, summaries=summaries)
                await self.hub.publish(
                    match_id,
                    {
                        "type": "cycle_reset",
                        "matchId": match_id,
                        "cycle": cycle,
                        "scorecard": pre_snapshot["scorecard"],
                        "predictionWindow": pre_snapshot["predictionWindow"],
                    },
                )

            if match.get("status") != "live":
                await self.repo.update_match_state(match_id, status="live")

            seq = await self.repo.next_seq(match_id)
            ball = generate_delivery(
                match,
                pre_snapshot,
                seq=seq,
                cycle=cycle,
                forced_outcome=forced_outcome,
            )
            await self.repo.insert_ball(ball)
            cycle_balls.append(ball)

            post_snapshot = compute_match_snapshot(
                match,
                cycle_balls,
                cycle=cycle,
                last_seq=seq,
                summaries=summaries,
            )

            # Check if over completed OR active innings just finished (score predictions idempotently!)
            prev_innings = int(ball["innings"])
            inn_detail = post_snapshot["scorecard"]["inningsDetails"][str(prev_innings)]
            over_num = int(ball["over"])
            over_runs = int(inn_detail["overRuns"].get(str(over_num), 0))
            innings_ended = bool(inn_detail["isComplete"]) or post_snapshot["matchComplete"]
            over_ended = is_over_just_completed(ball)

            scored_preds: list[dict[str, Any]] = []
            if over_ended or innings_ended:
                scored_preds = await self.repo.score_over_predictions(
                    match_id=match_id,
                    cycle=cycle,
                    innings=prev_innings,
                    over=over_num,
                    actual_runs=over_runs,
                )

            # Broadcast ball IMMEDIATELY with embedded scorecard & predictionWindow — never wait for AI!
            await self.hub.publish(
                match_id,
                {
                    "type": "ball",
                    **ball,
                    "scorecard": post_snapshot["scorecard"],
                    "predictionWindow": post_snapshot["predictionWindow"],
                },
            )

            # If predictions were scored, push live leaderboard update
            if scored_preds:
                leaderboard = await self.repo.get_leaderboard(match_id)
                await self.hub.publish(
                    match_id,
                    {
                        "type": "leaderboard",
                        "matchId": match_id,
                        "innings": prev_innings,
                        "over": over_num,
                        "actualRuns": over_runs,
                        "leaderboard": leaderboard,
                        "scoredCount": len(scored_preds),
                    },
                )

            # Non-blocking M6(a): generate one line of grounded AI commentary and patch DB + WS
            self._spawn(self._generate_and_publish_commentary(match_id, ball))

            # Non-blocking G2: generate innings summary with 3 highlights when an innings finishes
            existing_inn_nums = {int(s["innings"]) for s in summaries}
            if innings_ended and prev_innings not in existing_inn_nums:
                self._spawn(self._generate_and_publish_summary(match_id, cycle, prev_innings, inn_detail))

            return {
                "ball": ball,
                "snapshot": post_snapshot,
                "scoredPredictions": scored_preds,
                "inningsEnded": innings_ended,
                "matchComplete": post_snapshot["matchComplete"],
            }

    async def _generate_and_publish_commentary(self, match_id: str, ball: dict[str, Any]) -> None:
        try:
            commentary, source = await self.ai.generate_commentary(ball)
            await self.repo.update_ball_commentary(match_id, ball["seq"], commentary, source)
            await self.hub.publish(
                match_id,
                {
                    "type": "commentary",
                    "matchId": match_id,
                    "seq": ball["seq"],
                    "commentary": commentary,
                    "aiSource": source,
                },
            )
        except Exception as exc:
            logger.warning("Commentary task failed for %s seq=%s: %s", match_id, ball["seq"], exc)

    async def _generate_and_publish_summary(
        self,
        match_id: str,
        cycle: int,
        innings_num: int,
        inn_detail: dict[str, Any],
    ) -> None:
        try:
            result = await self.ai.generate_innings_summary(inn_detail)
            summary = {
                "matchId": match_id,
                "cycle": cycle,
                "innings": innings_num,
                "team": inn_detail["battingTeam"],
                "runs": inn_detail["runs"],
                "wickets": inn_detail["wickets"],
                "overs": inn_detail["overs"],
                "runRate": inn_detail["runRate"],
                "headline": result["headline"],
                "highlights": result["highlights"],
                "provider": result["provider"],
                "createdAt": now_iso(),
            }
            await self.repo.save_innings_summary(summary)
            await self.hub.publish(
                match_id,
                {
                    "type": "innings_summary",
                    "matchId": match_id,
                    "summary": summary,
                },
            )
        except Exception as exc:
            logger.warning("Innings summary task failed for %s inn=%s: %s", match_id, innings_num, exc)

    async def _demo_loop(self) -> None:
        # Ensure at least one ball exists promptly on first boot without blocking startup.
        await asyncio.sleep(0.5)
        while not self._stopping:
            try:
                if not self.paused:
                    res = await self.step_match("demo", forced_outcome="auto", auto_restart_if_complete=True)
                    if res.get("matchComplete"):
                        await asyncio.sleep(self.cycle_pause_seconds)
                        continue
                await asyncio.sleep(self.sim_interval_seconds)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("Demo simulator tick error: %s", exc)
                await asyncio.sleep(self.sim_interval_seconds)
