from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware

from app.ai import AIService
from app.config import Settings, get_settings
from app.cricket import BUCKETS, now_iso
from app.pubsub import MatchHub
from app.ratelimit import SlidingWindowRateLimiter
from app.repository import DuplicateError, create_repository
from app.schemas import AskRequest, ChatRequest, LoginRequest, PredictionRequest, SignupRequest, SimulateRequest
from app.security import create_access_token, get_current_user, get_optional_user, hash_password, require_admin, sanitize_user, verify_password
from app.simulator import MatchEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("krikbuzz.api")


def create_app(settings_override: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings = settings_override or get_settings()
        repo = await create_repository(settings)
        hub = MatchHub(redis_url=settings.redis_url, instance_id=settings.instance_id)
        await hub.start()

        limiter = SlidingWindowRateLimiter(
            max_requests=settings.chat_rate_limit_max,
            window_seconds=settings.chat_rate_limit_window_seconds,
            redis_url=settings.redis_url,
        )
        await limiter.init()

        ai = AIService(settings)
        engine = MatchEngine(
            repo=repo,
            hub=hub,
            ai=ai,
            sim_interval_seconds=settings.sim_interval_seconds,
            cycle_pause_seconds=settings.demo_cycle_pause_seconds,
            enable_simulator=settings.enable_simulator,
        )

        # Seed configured admin account idempotently
        existing_admin = await repo.get_user_by_email(settings.admin_email)
        if not existing_admin:
            await repo.create_user(
                email=settings.admin_email,
                name=settings.admin_name,
                password_hash=hash_password(settings.admin_password),
                role="admin",
            )
            logger.info("Seeded admin account: %s", settings.admin_email)

        app.state.settings = settings
        app.state.repo = repo
        app.state.hub = hub
        app.state.limiter = limiter
        app.state.ai = ai
        app.state.engine = engine

        await engine.start()
        try:
            yield
        finally:
            await engine.stop()
            await hub.stop()
            await limiter.close()
            await repo.close()

    app = FastAPI(title="Krikbuzz Live API", version="1.0.0", lifespan=lifespan)

    cors_settings = settings_override or get_settings()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ------------------------------------------------------------------
    # Health & Meta
    # ------------------------------------------------------------------
    @app.get("/api/health")
    async def health(request: Request) -> dict[str, Any]:
        repo = request.app.state.repo
        hub = request.app.state.hub
        ai = request.app.state.ai
        engine = request.app.state.engine
        return {
            "status": "ok",
            "db": repo.backend_name,
            "pubsub": hub.pubsub_mode,
            "aiProvider": ai.provider,
            "instanceId": request.app.state.settings.instance_id,
            "wsConnections": hub.connection_count(),
            "simulatorPaused": engine.paused,
        }

    # ------------------------------------------------------------------
    # Auth (M1)
    # ------------------------------------------------------------------
    @app.post("/api/auth/signup", status_code=status.HTTP_201_CREATED)
    async def signup(body: SignupRequest, request: Request) -> dict[str, Any]:
        repo = request.app.state.repo
        settings = request.app.state.settings
        try:
            # Always assign 'fan' on public signup; never trust client-supplied roles.
            user = await repo.create_user(
                email=body.email,
                name=body.name,
                password_hash=hash_password(body.password),
                role="fan",
            )
        except DuplicateError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

        token = create_access_token(
            user_id=user["id"],
            email=user["email"],
            name=user["name"],
            role=user["role"],
            secret=settings.jwt_secret,
            expire_hours=settings.jwt_expire_hours,
        )
        return {"token": token, "user": sanitize_user(user)}

    @app.post("/api/auth/login")
    async def login(body: LoginRequest, request: Request) -> dict[str, Any]:
        repo = request.app.state.repo
        settings = request.app.state.settings
        user = await repo.get_user_by_email(body.email)
        if not user or not verify_password(body.password, user["passwordHash"]):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

        token = create_access_token(
            user_id=user["id"],
            email=user["email"],
            name=user["name"],
            role=user["role"],
            secret=settings.jwt_secret,
            expire_hours=settings.jwt_expire_hours,
        )
        return {"token": token, "user": sanitize_user(user)}

    @app.get("/api/auth/me")
    async def me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        return {"user": user}

    # ------------------------------------------------------------------
    # Matches & Balls (M2)
    # ------------------------------------------------------------------
    @app.get("/api/matches")
    async def list_matches(request: Request) -> dict[str, Any]:
        repo = request.app.state.repo
        engine = request.app.state.engine
        matches = await repo.list_matches()
        enriched = []
        for m in matches:
            _, snapshot, _ = await engine.get_snapshot(m["id"])
            enriched.append(
                {
                    "id": m["id"],
                    "title": m["title"],
                    "shortTitle": m.get("shortTitle", m["title"]),
                    "format": m.get("format", "T5"),
                    "venue": m.get("venue", ""),
                    "totalOvers": m.get("totalOvers", 5),
                    "status": m.get("status", "live"),
                    "teamA": {"code": m["teamA"]["code"], "name": m["teamA"]["name"], "color": m["teamA"]["color"]},
                    "teamB": {"code": m["teamB"]["code"], "name": m["teamB"]["name"], "color": m["teamB"]["color"]},
                    "scorecard": snapshot["scorecard"],
                    "predictionWindow": snapshot["predictionWindow"],
                }
            )
        return {"matches": enriched}

    @app.get("/api/matches/{match_id}")
    async def get_match_detail(match_id: str, request: Request) -> dict[str, Any]:
        engine = request.app.state.engine
        try:
            m, snapshot, _ = await engine.get_snapshot(match_id)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found") from exc
        return {
            "match": {
                "id": m["id"],
                "title": m["title"],
                "shortTitle": m.get("shortTitle", m["title"]),
                "format": m.get("format", "T5"),
                "venue": m.get("venue", ""),
                "totalOvers": m.get("totalOvers", 5),
                "status": m.get("status", "live"),
                "teamA": {"code": m["teamA"]["code"], "name": m["teamA"]["name"], "color": m["teamA"]["color"]},
                "teamB": {"code": m["teamB"]["code"], "name": m["teamB"]["name"], "color": m["teamB"]["color"]},
            },
            "scorecard": snapshot["scorecard"],
            "predictionWindow": snapshot["predictionWindow"],
        }

    @app.get("/api/matches/{match_id}/balls")
    async def get_balls(
        match_id: str,
        request: Request,
        since: int = Query(default=0, ge=0),
        limit: int = Query(default=2000, ge=1, le=5000),
    ) -> dict[str, Any]:
        repo = request.app.state.repo
        match = await repo.get_match(match_id)
        if not match:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
        balls = await repo.get_balls_since(match_id, since, limit=limit)
        last_seq = await repo.get_last_seq(match_id)
        return {"balls": balls, "lastSeq": last_seq}

    # ------------------------------------------------------------------
    # Predictions & Leaderboard (M4)
    # ------------------------------------------------------------------
    @app.post("/api/matches/{match_id}/predictions", status_code=status.HTTP_201_CREATED)
    async def submit_prediction(
        match_id: str,
        body: PredictionRequest,
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        repo = request.app.state.repo
        engine = request.app.state.engine

        if body.bucket not in BUCKETS:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Bucket must be 0-5, 6-10, or 11+")

        try:
            match, snapshot, cycle_balls = await engine.get_snapshot(match_id)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found") from exc

        total_overs = int(match.get("totalOvers", 5))
        if body.over > total_overs:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Over must be between 1 and {total_overs} for this match",
            )

        sc = snapshot["scorecard"]
        if sc["isMatchComplete"]:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Match is complete; predictions are locked")

        # Cannot predict an innings/over that has already started or passed
        if body.innings < sc["currentInnings"]:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="That innings is already complete")

        has_started = any(int(b["innings"]) == body.innings and int(b["over"]) == body.over for b in cycle_balls)
        if has_started:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Predictions for innings {body.innings}, over {body.over} are locked because the over has started",
            )

        # Also lock earlier overs if later over somehow already started
        started_overs_this_inn = [int(b["over"]) for b in cycle_balls if int(b["innings"]) == body.innings]
        if started_overs_this_inn and body.over <= max(started_overs_this_inn):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Predictions for innings {body.innings}, over {body.over} are locked",
            )

        try:
            pred = await repo.create_prediction(
                match_id=match_id,
                cycle=sc["cycle"],
                user_id=user["id"],
                user_name=user["name"],
                innings=body.innings,
                over=body.over,
                bucket=body.bucket,
            )
        except DuplicateError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

        return {"prediction": pred}

    @app.get("/api/matches/{match_id}/predictions/me")
    async def my_predictions(
        match_id: str,
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        repo = request.app.state.repo
        match = await repo.get_match(match_id)
        if not match:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
        preds = await repo.get_user_predictions(match_id, user["id"], cycle=int(match.get("currentCycle", 1)))
        return {"predictions": preds}

    @app.get("/api/matches/{match_id}/leaderboard")
    async def get_leaderboard(
        match_id: str,
        request: Request,
        user: dict[str, Any] | None = Depends(get_optional_user),
    ) -> dict[str, Any]:
        repo = request.app.state.repo
        match = await repo.get_match(match_id)
        if not match:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
        leaderboard = await repo.get_leaderboard(match_id)
        my_preds = (
            await repo.get_user_predictions(match_id, user["id"], cycle=int(match.get("currentCycle", 1)))
            if user
            else []
        )
        return {"leaderboard": leaderboard, "myPredictions": my_preds}

    # ------------------------------------------------------------------
    # Fan Chat (M5): Rate Limit + AI Moderation
    # ------------------------------------------------------------------
    @app.get("/api/matches/{match_id}/chat")
    async def get_chat(match_id: str, request: Request, limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
        repo = request.app.state.repo
        match = await repo.get_match(match_id)
        if not match:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
        messages = await repo.get_recent_chat(match_id, limit=limit)
        return {"messages": messages}

    @app.post("/api/matches/{match_id}/chat", status_code=status.HTTP_201_CREATED)
    async def post_chat(
        match_id: str,
        body: ChatRequest,
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        repo = request.app.state.repo
        limiter = request.app.state.limiter
        ai = request.app.state.ai
        hub = request.app.state.hub

        match = await repo.get_match(match_id)
        if not match:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")

        # Fast Layer 1 rules check first (zero cost; doesn't burn legitimate quota on obvious abuse)
        rule_mod = ai.check_rules_moderation(body.text)
        if not rule_mod["allowed"]:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=rule_mod["reason"],
            )

        allowed, retry_after = await limiter.allow(f"chat:{match_id}:{user['id']}")
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded: max {limiter.max_requests} messages per {limiter.window_seconds} seconds. Try again in {retry_after}s.",
                headers={"Retry-After": str(retry_after)},
            )

        mod = await ai.moderate_chat(body.text, skip_rules=True)
        if not mod["allowed"]:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=mod["reason"],
            )

        msg = {
            "id": str(uuid.uuid4()),
            "matchId": match_id,
            "userId": user["id"],
            "userName": user["name"],
            "role": user["role"],
            "text": body.text,
            "createdAt": now_iso(),
        }
        await repo.insert_chat_message(msg)
        await hub.publish(match_id, {"type": "chat", **msg})
        return {"message": msg}

    # ------------------------------------------------------------------
    # Ask the Match (M6b)
    # ------------------------------------------------------------------
    @app.post("/api/matches/{match_id}/ask")
    async def ask_match(match_id: str, body: AskRequest, request: Request) -> dict[str, Any]:
        engine = request.app.state.engine
        ai = request.app.state.ai
        try:
            match, snapshot, cycle_balls = await engine.get_snapshot(match_id)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found") from exc
        result = await ai.ask_match(body.question, match, snapshot, cycle_balls)
        return result

    # ------------------------------------------------------------------
    # Admin Simulator Controls
    # ------------------------------------------------------------------
    @app.post("/api/matches/{match_id}/simulate")
    async def simulate_match(
        match_id: str,
        request: Request,
        body: SimulateRequest | None = None,
        admin: dict[str, Any] = Depends(require_admin),
    ) -> dict[str, Any]:
        engine = request.app.state.engine
        req = body or SimulateRequest()

        if req.paused is not None:
            engine.paused = req.paused

        try:
            if req.reset_cycle:
                snapshot = await engine.start_new_cycle(match_id)
                return {
                    "ok": True,
                    "paused": engine.paused,
                    "generated": 0,
                    "balls": [],
                    "scorecard": snapshot["scorecard"],
                    "predictionWindow": snapshot["predictionWindow"],
                    "admin": admin["email"],
                }

            generated = []
            last_snapshot = None
            total_scored = 0
            for _ in range(req.count):
                res = await engine.step_match(
                    match_id,
                    forced_outcome=req.outcome,
                    auto_restart_if_complete=True,
                )
                if res["ball"]:
                    generated.append(res["ball"])
                last_snapshot = res["snapshot"]
                total_scored += len(res["scoredPredictions"])

            if last_snapshot is None:
                _, last_snapshot, _ = await engine.get_snapshot(match_id)

            return {
                "ok": True,
                "paused": engine.paused,
                "generated": len(generated),
                "scoredPredictions": total_scored,
                "balls": generated,
                "scorecard": last_snapshot["scorecard"],
                "predictionWindow": last_snapshot["predictionWindow"],
                "admin": admin["email"],
            }
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found") from exc

    # ------------------------------------------------------------------
    # WebSocket Hub with Race-Free Replay (M3 + G1)
    # ------------------------------------------------------------------
    @app.websocket("/ws")
    async def websocket_endpoint(
        websocket: WebSocket,
        matchId: str = Query(default="demo"),
        since: int = Query(default=0, ge=0),
    ) -> None:
        repo = websocket.app.state.repo
        hub = websocket.app.state.hub
        engine = websocket.app.state.engine

        match = await repo.get_match(matchId)
        if not match:
            await websocket.close(code=4404, reason="Match not found")
            return

        await websocket.accept()
        # 1. Register subscriber in buffering mode BEFORE reading DB so no live ball slips between replay and subscribe.
        conn = hub.register(matchId, websocket, since)
        try:
            # 2. Fetch every missed ball strictly after `since`, ordered by seq ASC.
            replayed_balls = await repo.get_balls_since(matchId, since, limit=5000)
            _, snapshot, _ = await engine.get_snapshot(matchId)
            sync_payload = {
                "type": "sync",
                "matchId": matchId,
                "replayedCount": len(replayed_balls),
                "scorecard": snapshot["scorecard"],
                "predictionWindow": snapshot["predictionWindow"],
                "aiProvider": websocket.app.state.ai.provider,
                "db": repo.backend_name,
                "pubsub": hub.pubsub_mode,
            }
            # 3. Flush replayed balls -> buffered live balls (deduped) -> sync snapshot.
            await hub.finish_replay(conn, replayed_balls, sync_payload)

            # 4. Keep connection open and reply to client heartbeats.
            while True:
                data = await websocket.receive_text()
                if data == "ping":
                    await conn.queue.put({"type": "pong"})
        except WebSocketDisconnect:
            pass
        except Exception as exc:
            logger.debug("WebSocket error on match=%s: %s", matchId, exc)
        finally:
            await hub.unregister(conn)

    return app


app = create_app()
