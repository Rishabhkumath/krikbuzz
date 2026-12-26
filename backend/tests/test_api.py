from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.cricket import compute_innings_state, DEFAULT_MATCHES, score_prediction
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path):
    settings = Settings(
        mongodb_url="",  # Force isolated SQLite fallback per test
        use_sqlite_fallback=True,
        sqlite_path=str(tmp_path / "test_krikbuzz.db"),
        jwt_secret="test-secret-key-for-pytest-at-least-32-bytes-long",
        enable_simulator=False,
        admin_email="admin@krikbuzz.live",
        admin_password="AdminPass123!",
        gemini_api_key="",
        groq_api_key="",
        openrouter_api_key="",
        openai_api_key="",
        chat_rate_limit_max=5,
        chat_rate_limit_window_seconds=10,
    )
    app = create_app(settings_override=settings)
    with TestClient(app) as tc:
        yield tc


def _signup_and_token(client: TestClient, email: str, name: str = "Fan User", password: str = "secret123") -> tuple[str, dict]:
    resp = client.post("/api/auth/signup", json={"email": email, "password": password, "name": name})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["token"], data["user"]


def _admin_token(client: TestClient) -> str:
    resp = client.post("/api/auth/login", json={"email": "admin@krikbuzz.live", "password": "AdminPass123!"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["user"]["role"] == "admin"
    return resp.json()["token"]


# ------------------------------------------------------------------
# Pure cricket rules unit tests (M2)
# ------------------------------------------------------------------
def test_scorecard_legal_balls_extras_and_run_rate():
    match = DEFAULT_MATCHES[0]
    balls = [
        {"over": 1, "batter": "R. Sharma", "nonStriker": "V. Kohli", "bowler": "M. Starc", "runsBat": 4, "runsExtras": 0, "runsTotal": 4, "extraType": None, "isLegal": True, "isWicket": False},
        {"over": 1, "batter": "R. Sharma", "nonStriker": "V. Kohli", "bowler": "M. Starc", "runsBat": 0, "runsExtras": 1, "runsTotal": 1, "extraType": "wide", "isLegal": False, "isWicket": False},
        {"over": 1, "batter": "R. Sharma", "nonStriker": "V. Kohli", "bowler": "M. Starc", "runsBat": 1, "runsExtras": 1, "runsTotal": 2, "extraType": "noball", "isLegal": False, "isWicket": False},
        {"over": 1, "batter": "V. Kohli", "nonStriker": "R. Sharma", "bowler": "M. Starc", "runsBat": 0, "runsExtras": 1, "runsTotal": 1, "extraType": "legbye", "isLegal": True, "isWicket": False},
        {"over": 1, "batter": "R. Sharma", "nonStriker": "V. Kohli", "bowler": "M. Starc", "runsBat": 0, "runsExtras": 0, "runsTotal": 0, "extraType": None, "isLegal": True, "isWicket": True, "wicketType": "bowled", "dismissedBatter": "R. Sharma"},
    ]
    inn = compute_innings_state(match, 1, balls)
    # Runs: 4 + 1(wd) + 2(nb+1) + 1(lb) + 0 = 8
    assert inn["runs"] == 8
    assert inn["wickets"] == 1
    # Legal balls ONLY: 4, legbye, wicket => 3 balls (0.3 ov), NOT 5!
    assert inn["legalBalls"] == 3
    assert inn["overs"] == "0.3"
    # Run rate: 8 / (3/6) = 16.00
    assert inn["runRate"] == 16.0
    assert inn["extras"] == {"wide": 1, "noball": 1, "bye": 0, "legbye": 1, "total": 3}
    # Bowler concedes bat + wide + noball = 7 (not leg-bye)
    starc = inn["bowlingStats"][0]
    assert starc["runs"] == 7
    assert starc["wickets"] == 1
    assert starc["overs"] == "0.3"


def test_prediction_bucket_scoring_rules():
    assert score_prediction("0-5", 0) == (10, "0-5")
    assert score_prediction("0-5", 5) == (10, "0-5")
    assert score_prediction("0-5", 6) == (3, "6-10")
    assert score_prediction("0-5", 11) == (0, "11+")
    assert score_prediction("6-10", 8) == (10, "6-10")
    assert score_prediction("6-10", 3) == (3, "0-5")
    assert score_prediction("6-10", 14) == (3, "11+")
    assert score_prediction("11+", 15) == (10, "11+")
    assert score_prediction("11+", 9) == (3, "6-10")
    assert score_prediction("11+", 4) == (0, "0-5")


# ------------------------------------------------------------------
# Contract Tests: Health, Auth & Roles (M1)
# ------------------------------------------------------------------
def test_health_contract(client: TestClient):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_auth_signup_login_and_role_enforcement(client: TestClient):
    # Attempting to self-assign admin on signup must be ignored server-side
    resp = client.post(
        "/api/auth/signup",
        json={"email": "hacker@example.com", "password": "password123", "name": "Fan", "role": "admin"},
    )
    assert resp.status_code == 201
    token = resp.json()["token"]
    assert resp.json()["user"]["role"] == "fan"

    # Duplicate email -> 409
    dup = client.post(
        "/api/auth/signup",
        json={"email": "hacker@example.com", "password": "password123", "name": "Dup"},
    )
    assert dup.status_code == 409

    # Wrong password -> 401
    bad = client.post("/api/auth/login", json={"email": "hacker@example.com", "password": "wrong"})
    assert bad.status_code == 401

    # Unauthenticated simulate -> 401
    unauth = client.post("/api/matches/demo/simulate")
    assert unauth.status_code == 401

    # Fan simulate -> 403
    forbidden = client.post("/api/matches/demo/simulate", headers={"Authorization": f"Bearer {token}"})
    assert forbidden.status_code == 403

    # Admin simulate -> 200
    admin_tok = _admin_token(client)
    ok = client.post(
        "/api/matches/demo/simulate",
        json={"count": 1, "outcome": "4"},
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert ok.status_code == 200
    assert ok.json()["generated"] == 1
    assert ok.json()["balls"][0]["seq"] == 1
    assert ok.json()["balls"][0]["runsTotal"] == 4


# ------------------------------------------------------------------
# Live Feed, Sequenced Replay & WebSocket Contract (M2 + M3)
# ------------------------------------------------------------------
def test_matches_balls_since_and_ws_replay(client: TestClient):
    matches_resp = client.get("/api/matches")
    assert matches_resp.status_code == 200
    ids = [m["id"] for m in matches_resp.json()["matches"]]
    assert "demo" in ids

    admin_tok = _admin_token(client)
    client.post(
        "/api/matches/demo/simulate",
        json={"count": 4, "outcome": "1"},
        headers={"Authorization": f"Bearer {admin_tok}"},
    )

    # REST replay since=2 must return strictly seq 3 and 4
    since_resp = client.get("/api/matches/demo/balls?since=2")
    assert since_resp.status_code == 200
    balls = since_resp.json()["balls"]
    assert [b["seq"] for b in balls] == [3, 4]

    # WebSocket reconnect replay since=1 must send seq 2, 3, 4 in order before sync
    with client.websocket_connect("/ws?matchId=demo&since=1") as ws:
        received_seqs = []
        while True:
            msg = ws.receive_json()
            if msg["type"] == "ball":
                received_seqs.append(msg["seq"])
            elif msg["type"] == "sync":
                break
        assert received_seqs == [2, 3, 4]

        # Simulate live ball while connected and verify real-time push
        client.post(
            "/api/matches/demo/simulate",
            json={"count": 1, "outcome": "6"},
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        live = ws.receive_json()
        assert live["type"] == "ball"
        assert live["seq"] == 5
        assert live["runsBat"] == 6


# ------------------------------------------------------------------
# Predictions, Locking, No Double Predict, Scoring & Leaderboard (M4)
# ------------------------------------------------------------------
def test_predictions_locking_dedup_scoring_and_leaderboard(client: TestClient):
    admin_tok = _admin_token(client)
    tok_a, _ = _signup_and_token(client, "alice@example.com", "Alice")
    tok_b, _ = _signup_and_token(client, "bob@example.com", "Bob")
    tok_c, _ = _signup_and_token(client, "charlie@example.com", "Charlie")

    # All three predict Over 1 before it starts
    assert client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 1, "bucket": "11+"}, headers={"Authorization": f"Bearer {tok_a}"}).status_code == 201
    assert client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 1, "bucket": "6-10"}, headers={"Authorization": f"Bearer {tok_b}"}).status_code == 201
    assert client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 1, "bucket": "0-5"}, headers={"Authorization": f"Bearer {tok_c}"}).status_code == 201

    # Duplicate prediction for same over -> 409
    dup = client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 1, "bucket": "0-5"}, headers={"Authorization": f"Bearer {tok_a}"})
    assert dup.status_code == 409

    # Bowl 1 ball of over 1 (4 runs) -> over 1 is now LOCKED
    client.post("/api/matches/demo/simulate", json={"count": 1, "outcome": "4"}, headers={"Authorization": f"Bearer {admin_tok}"})
    tok_d, _ = _signup_and_token(client, "late@example.com", "Late Fan")
    locked = client.post("/api/matches/demo/predictions", json={"innings": 1, "over": 1, "bucket": "0-5"}, headers={"Authorization": f"Bearer {tok_d}"})
    assert locked.status_code == 409

    # Bowl remaining 5 balls (2 runs each = 10 -> total over 1 = 14 runs => bucket "11+")
    client.post("/api/matches/demo/simulate", json={"count": 5, "outcome": "2"}, headers={"Authorization": f"Bearer {admin_tok}"})

    lb_resp = client.get("/api/matches/demo/leaderboard")
    assert lb_resp.status_code == 200
    lb = {row["name"]: row["points"] for row in lb_resp.json()["leaderboard"]}
    assert lb["Alice"] == 10   # exact 11+
    assert lb["Bob"] == 3      # adjacent 6-10
    assert lb["Charlie"] == 0  # far 0-5


# ------------------------------------------------------------------
# Fan Chat: Rate Limit (429) & AI Moderation (422) (M5)
# ------------------------------------------------------------------
def test_chat_moderation_and_rate_limit(client: TestClient):
    tok, _ = _signup_and_token(client, "chatter@example.com", "Chatter")
    headers = {"Authorization": f"Bearer {tok}"}

    # Abusive message -> 422
    abuse = client.post("/api/matches/demo/chat", json={"text": "You are such a fucking idiot fan"}, headers=headers)
    assert abuse.status_code == 422

    # 5 valid messages succeed, 6th within 10s -> 429
    for i in range(5):
        ok = client.post("/api/matches/demo/chat", json={"text": f"What a shot #{i+1}!"}, headers=headers)
        assert ok.status_code == 201, ok.text
    limited = client.post("/api/matches/demo/chat", json={"text": "One too many!"}, headers=headers)
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers


# ------------------------------------------------------------------
# AI Ask the Match Grounding & Refusal + Innings Summary (M6 + G2)
# ------------------------------------------------------------------
def test_ask_match_grounded_and_refusal(client: TestClient):
    admin_tok = _admin_token(client)
    # Bowl 2 fours and a wicket
    client.post("/api/matches/demo/simulate", json={"count": 2, "outcome": "4"}, headers={"Authorization": f"Bearer {admin_tok}"})
    client.post("/api/matches/demo/simulate", json={"count": 1, "outcome": "wicket"}, headers={"Authorization": f"Bearer {admin_tok}"})

    # Top scorer question must cite exact stored run count (8)
    top = client.post("/api/matches/demo/ask", json={"question": "Who is the top scorer?"})
    assert top.status_code == 200
    assert "8" in top.json()["answer"]
    assert top.json()["grounded"] is True

    # Out-of-scope question must refuse honestly without inventing stats
    weather = client.post("/api/matches/demo/ask", json={"question": "What is the weather and stadium temperature?"})
    assert weather.status_code == 200
    assert weather.json()["refused"] is True
    assert "can't answer" in weather.json()["answer"].lower()


def test_innings_summary_generated_when_innings_ends(client: TestClient):
    admin_tok = _admin_token(client)
    # Bowl 30 legal balls (5 overs) to complete Innings 1
    client.post("/api/matches/demo/simulate", json={"count": 30, "outcome": "1"}, headers={"Authorization": f"Bearer {admin_tok}"})
    # Give background task a brief moment to persist summary
    time.sleep(0.4)
    detail = client.get("/api/matches/demo").json()
    summaries = detail["scorecard"]["inningsSummaries"]
    assert len(summaries) >= 1
    assert summaries[0]["innings"] == 1
    assert len(summaries[0]["highlights"]) == 3
