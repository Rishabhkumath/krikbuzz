from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.cricket import DEFAULT_MATCHES, now_iso, score_prediction

logger = logging.getLogger("krikbuzz.repo")


class DuplicateError(Exception):
    """Raised when a unique constraint is violated (email or prediction)."""


class BaseRepository(ABC):
    backend_name: str = "base"

    @abstractmethod
    async def init(self) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...

    # Users
    @abstractmethod
    async def create_user(self, *, email: str, name: str, password_hash: str, role: str = "fan") -> dict[str, Any]: ...

    @abstractmethod
    async def get_user_by_email(self, email: str) -> dict[str, Any] | None: ...

    @abstractmethod
    async def get_user_by_id(self, user_id: str) -> dict[str, Any] | None: ...

    # Matches & Balls
    @abstractmethod
    async def ensure_seed_matches(self) -> None: ...

    @abstractmethod
    async def list_matches(self) -> list[dict[str, Any]]: ...

    @abstractmethod
    async def get_match(self, match_id: str) -> dict[str, Any] | None: ...

    @abstractmethod
    async def update_match_state(
        self,
        match_id: str,
        *,
        status: str | None = None,
        current_cycle: int | None = None,
    ) -> None: ...

    @abstractmethod
    async def next_seq(self, match_id: str) -> int: ...

    @abstractmethod
    async def get_last_seq(self, match_id: str) -> int: ...

    @abstractmethod
    async def insert_ball(self, ball: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    async def update_ball_commentary(self, match_id: str, seq: int, commentary: str, ai_source: str) -> None: ...

    @abstractmethod
    async def get_balls_since(self, match_id: str, since: int, limit: int = 2000) -> list[dict[str, Any]]: ...

    @abstractmethod
    async def get_cycle_balls(self, match_id: str, cycle: int) -> list[dict[str, Any]]: ...

    # Innings Summaries (G2)
    @abstractmethod
    async def save_innings_summary(self, summary: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    async def get_innings_summaries(self, match_id: str, cycle: int | None = None) -> list[dict[str, Any]]: ...

    # Predictions & Leaderboard
    @abstractmethod
    async def create_prediction(
        self,
        *,
        match_id: str,
        cycle: int,
        user_id: str,
        user_name: str,
        innings: int,
        over: int,
        bucket: str,
    ) -> dict[str, Any]: ...

    @abstractmethod
    async def score_over_predictions(
        self,
        *,
        match_id: str,
        cycle: int,
        innings: int,
        over: int,
        actual_runs: int,
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    async def get_user_predictions(self, match_id: str, user_id: str, cycle: int | None = None) -> list[dict[str, Any]]: ...

    @abstractmethod
    async def get_leaderboard(self, match_id: str, limit: int = 50) -> list[dict[str, Any]]: ...

    # Chat
    @abstractmethod
    async def insert_chat_message(self, message: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    async def get_recent_chat(self, match_id: str, limit: int = 50) -> list[dict[str, Any]]: ...


class MongoRepository(BaseRepository):
    backend_name = "mongodb"

    def __init__(self, url: str, db_name: str) -> None:
        self._url = url
        self._db_name = db_name
        self._client: AsyncIOMotorClient | None = None
        self._db: AsyncIOMotorDatabase | None = None

    async def init(self) -> None:
        self._client = AsyncIOMotorClient(self._url, serverSelectionTimeoutMS=2000)
        await self._client.admin.command("ping")
        self._db = self._client[self._db_name]

        await self._db.users.create_index("email", unique=True)
        await self._db.matches.create_index("id", unique=True)
        await self._db.balls.create_index([("matchId", ASCENDING), ("seq", ASCENDING)], unique=True)
        await self._db.balls.create_index([("matchId", ASCENDING), ("cycle", ASCENDING), ("seq", ASCENDING)])
        await self._db.predictions.create_index(
            [
                ("matchId", ASCENDING),
                ("cycle", ASCENDING),
                ("userId", ASCENDING),
                ("innings", ASCENDING),
                ("over", ASCENDING),
            ],
            unique=True,
        )
        await self._db.predictions.create_index(
            [("matchId", ASCENDING), ("cycle", ASCENDING), ("innings", ASCENDING), ("over", ASCENDING), ("scored", ASCENDING)]
        )
        await self._db.chat.create_index([("matchId", ASCENDING), ("createdAt", DESCENDING)])
        await self._db.summaries.create_index(
            [("matchId", ASCENDING), ("cycle", ASCENDING), ("innings", ASCENDING)],
            unique=True,
        )
        await self.ensure_seed_matches()
        logger.info("Connected to MongoDB database '%s'", self._db_name)

    async def close(self) -> None:
        if self._client:
            self._client.close()

    @staticmethod
    def _clean(doc: dict[str, Any] | None) -> dict[str, Any] | None:
        if not doc:
            return None
        d = dict(doc)
        d.pop("_id", None)
        return d

    async def create_user(self, *, email: str, name: str, password_hash: str, role: str = "fan") -> dict[str, Any]:
        assert self._db is not None
        doc = {
            "id": str(uuid.uuid4()),
            "email": email.lower().strip(),
            "name": name.strip(),
            "passwordHash": password_hash,
            "role": role,
            "createdAt": now_iso(),
        }
        try:
            await self._db.users.insert_one(dict(doc))
        except DuplicateKeyError as exc:
            raise DuplicateError("Email already registered") from exc
        return doc

    async def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        assert self._db is not None
        return self._clean(await self._db.users.find_one({"email": email.lower().strip()}))

    async def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        assert self._db is not None
        return self._clean(await self._db.users.find_one({"id": user_id}))

    async def ensure_seed_matches(self) -> None:
        assert self._db is not None
        for m in DEFAULT_MATCHES:
            await self._db.matches.update_one(
                {"id": m["id"]},
                {"$setOnInsert": {**m, "currentCycle": 1, "createdAt": now_iso()}},
                upsert=True,
            )
            await self._db.counters.update_one(
                {"_id": f"ball_seq:{m['id']}"},
                {"$setOnInsert": {"seq": 0}},
                upsert=True,
            )

    async def list_matches(self) -> list[dict[str, Any]]:
        assert self._db is not None
        cursor = self._db.matches.find({}).sort("id", ASCENDING)
        docs = [self._clean(d) for d in await cursor.to_list(length=100)]
        # Put 'demo' first
        docs.sort(key=lambda d: (0 if d["id"] == "demo" else 1, d["id"]))
        return docs

    async def get_match(self, match_id: str) -> dict[str, Any] | None:
        assert self._db is not None
        return self._clean(await self._db.matches.find_one({"id": match_id}))

    async def update_match_state(
        self,
        match_id: str,
        *,
        status: str | None = None,
        current_cycle: int | None = None,
    ) -> None:
        assert self._db is not None
        updates: dict[str, Any] = {}
        if status is not None:
            updates["status"] = status
        if current_cycle is not None:
            updates["currentCycle"] = current_cycle
        if updates:
            await self._db.matches.update_one({"id": match_id}, {"$set": updates})

    async def next_seq(self, match_id: str) -> int:
        assert self._db is not None
        doc = await self._db.counters.find_one_and_update(
            {"_id": f"ball_seq:{match_id}"},
            {"$inc": {"seq": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return int(doc["seq"])

    async def get_last_seq(self, match_id: str) -> int:
        assert self._db is not None
        doc = await self._db.counters.find_one({"_id": f"ball_seq:{match_id}"})
        return int(doc["seq"]) if doc else 0

    async def insert_ball(self, ball: dict[str, Any]) -> dict[str, Any]:
        assert self._db is not None
        await self._db.balls.insert_one(dict(ball))
        return ball

    async def update_ball_commentary(self, match_id: str, seq: int, commentary: str, ai_source: str) -> None:
        assert self._db is not None
        await self._db.balls.update_one(
            {"matchId": match_id, "seq": seq},
            {"$set": {"commentary": commentary, "aiSource": ai_source}},
        )

    async def get_balls_since(self, match_id: str, since: int, limit: int = 2000) -> list[dict[str, Any]]:
        assert self._db is not None
        cursor = (
            self._db.balls.find({"matchId": match_id, "seq": {"$gt": int(since)}})
            .sort("seq", ASCENDING)
            .limit(limit)
        )
        return [self._clean(d) for d in await cursor.to_list(length=limit)]

    async def get_cycle_balls(self, match_id: str, cycle: int) -> list[dict[str, Any]]:
        assert self._db is not None
        cursor = self._db.balls.find({"matchId": match_id, "cycle": int(cycle)}).sort("seq", ASCENDING)
        return [self._clean(d) for d in await cursor.to_list(length=5000)]

    async def save_innings_summary(self, summary: dict[str, Any]) -> dict[str, Any]:
        assert self._db is not None
        await self._db.summaries.update_one(
            {
                "matchId": summary["matchId"],
                "cycle": summary["cycle"],
                "innings": summary["innings"],
            },
            {"$set": dict(summary)},
            upsert=True,
        )
        return summary

    async def get_innings_summaries(self, match_id: str, cycle: int | None = None) -> list[dict[str, Any]]:
        assert self._db is not None
        query: dict[str, Any] = {"matchId": match_id}
        if cycle is not None:
            query["cycle"] = int(cycle)
        cursor = self._db.summaries.find(query).sort([("cycle", DESCENDING), ("innings", ASCENDING)])
        return [self._clean(d) for d in await cursor.to_list(length=50)]

    async def create_prediction(
        self,
        *,
        match_id: str,
        cycle: int,
        user_id: str,
        user_name: str,
        innings: int,
        over: int,
        bucket: str,
    ) -> dict[str, Any]:
        assert self._db is not None
        doc = {
            "id": str(uuid.uuid4()),
            "matchId": match_id,
            "cycle": int(cycle),
            "userId": user_id,
            "userName": user_name,
            "innings": int(innings),
            "over": int(over),
            "bucket": bucket,
            "scored": False,
            "actualRuns": None,
            "actualBucket": None,
            "points": 0,
            "createdAt": now_iso(),
        }
        try:
            await self._db.predictions.insert_one(dict(doc))
        except DuplicateKeyError as exc:
            raise DuplicateError("You already submitted a prediction for this over") from exc
        return doc

    async def score_over_predictions(
        self,
        *,
        match_id: str,
        cycle: int,
        innings: int,
        over: int,
        actual_runs: int,
    ) -> list[dict[str, Any]]:
        assert self._db is not None
        cursor = self._db.predictions.find(
            {
                "matchId": match_id,
                "cycle": int(cycle),
                "innings": int(innings),
                "over": int(over),
                "scored": False,
            }
        )
        preds = await cursor.to_list(length=10000)
        scored_docs: list[dict[str, Any]] = []
        for pred in preds:
            points, actual_bucket = score_prediction(pred["bucket"], actual_runs)
            await self._db.predictions.update_one(
                {"id": pred["id"], "scored": False},
                {
                    "$set": {
                        "scored": True,
                        "actualRuns": actual_runs,
                        "actualBucket": actual_bucket,
                        "points": points,
                    }
                },
            )
            pred["scored"] = True
            pred["actualRuns"] = actual_runs
            pred["actualBucket"] = actual_bucket
            pred["points"] = points
            scored_docs.append(self._clean(pred))
        return scored_docs

    async def get_user_predictions(self, match_id: str, user_id: str, cycle: int | None = None) -> list[dict[str, Any]]:
        assert self._db is not None
        query: dict[str, Any] = {"matchId": match_id, "userId": user_id}
        if cycle is not None:
            query["cycle"] = int(cycle)
        cursor = self._db.predictions.find(query).sort(
            [("cycle", DESCENDING), ("innings", DESCENDING), ("over", DESCENDING)]
        )
        return [self._clean(d) for d in await cursor.to_list(length=200)]

    async def get_leaderboard(self, match_id: str, limit: int = 50) -> list[dict[str, Any]]:
        assert self._db is not None
        pipeline = [
            {"$match": {"matchId": match_id}},
            {
                "$group": {
                    "_id": "$userId",
                    "userName": {"$last": "$userName"},
                    "points": {"$sum": "$points"},
                    "exactHits": {"$sum": {"$cond": [{"$eq": ["$points", 10]}, 1, 0]}},
                    "nearHits": {"$sum": {"$cond": [{"$eq": ["$points", 3]}, 1, 0]}},
                    "totalPredictions": {"$sum": 1},
                    "scoredPredictions": {"$sum": {"$cond": ["$scored", 1, 0]}},
                }
            },
            {"$sort": {"points": -1, "exactHits": -1, "totalPredictions": 1, "userName": 1}},
            {"$limit": limit},
        ]
        rows = await self._db.predictions.aggregate(pipeline).to_list(length=limit)
        return [
            {
                "rank": idx + 1,
                "userId": r["_id"],
                "name": r["userName"],
                "points": int(r["points"]),
                "exactHits": int(r["exactHits"]),
                "nearHits": int(r["nearHits"]),
                "totalPredictions": int(r["totalPredictions"]),
                "scoredPredictions": int(r["scoredPredictions"]),
            }
            for idx, r in enumerate(rows)
        ]

    async def insert_chat_message(self, message: dict[str, Any]) -> dict[str, Any]:
        assert self._db is not None
        await self._db.chat.insert_one(dict(message))
        return message

    async def get_recent_chat(self, match_id: str, limit: int = 50) -> list[dict[str, Any]]:
        assert self._db is not None
        cursor = self._db.chat.find({"matchId": match_id}).sort("createdAt", DESCENDING).limit(limit)
        docs = [self._clean(d) for d in await cursor.to_list(length=limit)]
        docs.reverse()
        return docs


class SQLiteRepository(BaseRepository):
    """Zero-config persistent local fallback mirroring the exact MongoRepository contract."""

    backend_name = "sqlite-fallback"

    def __init__(self, path: str) -> None:
        self._path = path
        self._conn: sqlite3.Connection | None = None
        self._lock = asyncio.Lock()

    async def init(self) -> None:
        Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA foreign_keys=ON;")
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'fan',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS matches (
                id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                current_cycle INTEGER NOT NULL DEFAULT 1,
                payload TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS counters (
                name TEXT PRIMARY KEY,
                seq INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS balls (
                match_id TEXT NOT NULL,
                cycle INTEGER NOT NULL,
                seq INTEGER NOT NULL,
                innings INTEGER NOT NULL,
                over_num INTEGER NOT NULL,
                payload TEXT NOT NULL,
                PRIMARY KEY (match_id, seq)
            );
            CREATE INDEX IF NOT EXISTS idx_balls_cycle ON balls(match_id, cycle, seq);

            CREATE TABLE IF NOT EXISTS summaries (
                match_id TEXT NOT NULL,
                cycle INTEGER NOT NULL,
                innings INTEGER NOT NULL,
                payload TEXT NOT NULL,
                PRIMARY KEY (match_id, cycle, innings)
            );

            CREATE TABLE IF NOT EXISTS predictions (
                id TEXT PRIMARY KEY,
                match_id TEXT NOT NULL,
                cycle INTEGER NOT NULL,
                user_id TEXT NOT NULL,
                user_name TEXT NOT NULL,
                innings INTEGER NOT NULL,
                over_num INTEGER NOT NULL,
                bucket TEXT NOT NULL,
                scored INTEGER NOT NULL DEFAULT 0,
                actual_runs INTEGER,
                actual_bucket TEXT,
                points INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                UNIQUE (match_id, cycle, user_id, innings, over_num)
            );
            CREATE INDEX IF NOT EXISTS idx_preds_over ON predictions(match_id, cycle, innings, over_num, scored);

            CREATE TABLE IF NOT EXISTS chat_messages (
                id TEXT PRIMARY KEY,
                match_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                user_name TEXT NOT NULL,
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_chat_match ON chat_messages(match_id, created_at);
            """
        )
        self._conn.commit()
        await self.ensure_seed_matches()
        logger.info("Using persistent SQLite fallback at %s", self._path)

    async def close(self) -> None:
        if self._conn:
            self._conn.close()

    @property
    def conn(self) -> sqlite3.Connection:
        assert self._conn is not None
        return self._conn

    async def create_user(self, *, email: str, name: str, password_hash: str, role: str = "fan") -> dict[str, Any]:
        doc = {
            "id": str(uuid.uuid4()),
            "email": email.lower().strip(),
            "name": name.strip(),
            "passwordHash": password_hash,
            "role": role,
            "createdAt": now_iso(),
        }
        async with self._lock:
            try:
                self.conn.execute(
                    "INSERT INTO users (id, email, name, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (doc["id"], doc["email"], doc["name"], doc["passwordHash"], doc["role"], doc["createdAt"]),
                )
                self.conn.commit()
            except sqlite3.IntegrityError as exc:
                raise DuplicateError("Email already registered") from exc
        return doc

    @staticmethod
    def _row_to_user(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return {
            "id": row["id"],
            "email": row["email"],
            "name": row["name"],
            "passwordHash": row["password_hash"],
            "role": row["role"],
            "createdAt": row["created_at"],
        }

    async def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        async with self._lock:
            row = self.conn.execute("SELECT * FROM users WHERE email = ?", (email.lower().strip(),)).fetchone()
        return self._row_to_user(row)

    async def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        async with self._lock:
            row = self.conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._row_to_user(row)

    async def ensure_seed_matches(self) -> None:
        async with self._lock:
            for m in DEFAULT_MATCHES:
                self.conn.execute(
                    "INSERT OR IGNORE INTO matches (id, status, current_cycle, payload, created_at) VALUES (?, ?, ?, ?, ?)",
                    (m["id"], m["status"], 1, json.dumps(m), now_iso()),
                )
                self.conn.execute(
                    "INSERT OR IGNORE INTO counters (name, seq) VALUES (?, 0)",
                    (f"ball_seq:{m['id']}",),
                )
            self.conn.commit()

    async def list_matches(self) -> list[dict[str, Any]]:
        async with self._lock:
            rows = self.conn.execute("SELECT * FROM matches").fetchall()
        docs = []
        for r in rows:
            d = json.loads(r["payload"])
            d["status"] = r["status"]
            d["currentCycle"] = r["current_cycle"]
            docs.append(d)
        docs.sort(key=lambda d: (0 if d["id"] == "demo" else 1, d["id"]))
        return docs

    async def get_match(self, match_id: str) -> dict[str, Any] | None:
        async with self._lock:
            row = self.conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
        if not row:
            return None
        d = json.loads(row["payload"])
        d["status"] = row["status"]
        d["currentCycle"] = row["current_cycle"]
        return d

    async def update_match_state(
        self,
        match_id: str,
        *,
        status: str | None = None,
        current_cycle: int | None = None,
    ) -> None:
        async with self._lock:
            if status is not None:
                self.conn.execute("UPDATE matches SET status = ? WHERE id = ?", (status, match_id))
            if current_cycle is not None:
                self.conn.execute("UPDATE matches SET current_cycle = ? WHERE id = ?", (current_cycle, match_id))
            self.conn.commit()

    async def next_seq(self, match_id: str) -> int:
        key = f"ball_seq:{match_id}"
        async with self._lock:
            self.conn.execute("INSERT OR IGNORE INTO counters (name, seq) VALUES (?, 0)", (key,))
            self.conn.execute("UPDATE counters SET seq = seq + 1 WHERE name = ?", (key,))
            row = self.conn.execute("SELECT seq FROM counters WHERE name = ?", (key,)).fetchone()
            self.conn.commit()
            return int(row["seq"])

    async def get_last_seq(self, match_id: str) -> int:
        async with self._lock:
            row = self.conn.execute("SELECT seq FROM counters WHERE name = ?", (f"ball_seq:{match_id}",)).fetchone()
        return int(row["seq"]) if row else 0

    async def insert_ball(self, ball: dict[str, Any]) -> dict[str, Any]:
        async with self._lock:
            self.conn.execute(
                "INSERT INTO balls (match_id, cycle, seq, innings, over_num, payload) VALUES (?, ?, ?, ?, ?, ?)",
                (ball["matchId"], ball["cycle"], ball["seq"], ball["innings"], ball["over"], json.dumps(ball)),
            )
            self.conn.commit()
        return ball

    async def update_ball_commentary(self, match_id: str, seq: int, commentary: str, ai_source: str) -> None:
        async with self._lock:
            row = self.conn.execute(
                "SELECT payload FROM balls WHERE match_id = ? AND seq = ?",
                (match_id, seq),
            ).fetchone()
            if not row:
                return
            ball = json.loads(row["payload"])
            ball["commentary"] = commentary
            ball["aiSource"] = ai_source
            self.conn.execute(
                "UPDATE balls SET payload = ? WHERE match_id = ? AND seq = ?",
                (json.dumps(ball), match_id, seq),
            )
            self.conn.commit()

    async def get_balls_since(self, match_id: str, since: int, limit: int = 2000) -> list[dict[str, Any]]:
        async with self._lock:
            rows = self.conn.execute(
                "SELECT payload FROM balls WHERE match_id = ? AND seq > ? ORDER BY seq ASC LIMIT ?",
                (match_id, int(since), limit),
            ).fetchall()
        return [json.loads(r["payload"]) for r in rows]

    async def get_cycle_balls(self, match_id: str, cycle: int) -> list[dict[str, Any]]:
        async with self._lock:
            rows = self.conn.execute(
                "SELECT payload FROM balls WHERE match_id = ? AND cycle = ? ORDER BY seq ASC",
                (match_id, int(cycle)),
            ).fetchall()
        return [json.loads(r["payload"]) for r in rows]

    async def save_innings_summary(self, summary: dict[str, Any]) -> dict[str, Any]:
        async with self._lock:
            self.conn.execute(
                """
                INSERT INTO summaries (match_id, cycle, innings, payload) VALUES (?, ?, ?, ?)
                ON CONFLICT(match_id, cycle, innings) DO UPDATE SET payload = excluded.payload
                """,
                (summary["matchId"], summary["cycle"], summary["innings"], json.dumps(summary)),
            )
            self.conn.commit()
        return summary

    async def get_innings_summaries(self, match_id: str, cycle: int | None = None) -> list[dict[str, Any]]:
        async with self._lock:
            if cycle is not None:
                rows = self.conn.execute(
                    "SELECT payload FROM summaries WHERE match_id = ? AND cycle = ? ORDER BY innings ASC",
                    (match_id, int(cycle)),
                ).fetchall()
            else:
                rows = self.conn.execute(
                    "SELECT payload FROM summaries WHERE match_id = ? ORDER BY cycle DESC, innings ASC",
                    (match_id,),
                ).fetchall()
        return [json.loads(r["payload"]) for r in rows]

    async def create_prediction(
        self,
        *,
        match_id: str,
        cycle: int,
        user_id: str,
        user_name: str,
        innings: int,
        over: int,
        bucket: str,
    ) -> dict[str, Any]:
        doc = {
            "id": str(uuid.uuid4()),
            "matchId": match_id,
            "cycle": int(cycle),
            "userId": user_id,
            "userName": user_name,
            "innings": int(innings),
            "over": int(over),
            "bucket": bucket,
            "scored": False,
            "actualRuns": None,
            "actualBucket": None,
            "points": 0,
            "createdAt": now_iso(),
        }
        async with self._lock:
            try:
                self.conn.execute(
                    """
                    INSERT INTO predictions (
                        id, match_id, cycle, user_id, user_name, innings, over_num,
                        bucket, scored, actual_runs, actual_bucket, points, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, NULL, 0, ?)
                    """,
                    (
                        doc["id"],
                        doc["matchId"],
                        doc["cycle"],
                        doc["userId"],
                        doc["userName"],
                        doc["innings"],
                        doc["over"],
                        doc["bucket"],
                        doc["createdAt"],
                    ),
                )
                self.conn.commit()
            except sqlite3.IntegrityError as exc:
                raise DuplicateError("You already submitted a prediction for this over") from exc
        return doc

    @staticmethod
    def _row_to_pred(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "matchId": row["match_id"],
            "cycle": row["cycle"],
            "userId": row["user_id"],
            "userName": row["user_name"],
            "innings": row["innings"],
            "over": row["over_num"],
            "bucket": row["bucket"],
            "scored": bool(row["scored"]),
            "actualRuns": row["actual_runs"],
            "actualBucket": row["actual_bucket"],
            "points": row["points"],
            "createdAt": row["created_at"],
        }

    async def score_over_predictions(
        self,
        *,
        match_id: str,
        cycle: int,
        innings: int,
        over: int,
        actual_runs: int,
    ) -> list[dict[str, Any]]:
        scored_docs: list[dict[str, Any]] = []
        async with self._lock:
            rows = self.conn.execute(
                """
                SELECT * FROM predictions
                WHERE match_id = ? AND cycle = ? AND innings = ? AND over_num = ? AND scored = 0
                """,
                (match_id, int(cycle), int(innings), int(over)),
            ).fetchall()
            for r in rows:
                points, actual_bucket = score_prediction(r["bucket"], actual_runs)
                self.conn.execute(
                    """
                    UPDATE predictions
                    SET scored = 1, actual_runs = ?, actual_bucket = ?, points = ?
                    WHERE id = ? AND scored = 0
                    """,
                    (actual_runs, actual_bucket, points, r["id"]),
                )
                d = self._row_to_pred(r)
                d["scored"] = True
                d["actualRuns"] = actual_runs
                d["actualBucket"] = actual_bucket
                d["points"] = points
                scored_docs.append(d)
            self.conn.commit()
        return scored_docs

    async def get_user_predictions(self, match_id: str, user_id: str, cycle: int | None = None) -> list[dict[str, Any]]:
        async with self._lock:
            if cycle is not None:
                rows = self.conn.execute(
                    """
                    SELECT * FROM predictions
                    WHERE match_id = ? AND user_id = ? AND cycle = ?
                    ORDER BY cycle DESC, innings DESC, over_num DESC
                    """,
                    (match_id, user_id, int(cycle)),
                ).fetchall()
            else:
                rows = self.conn.execute(
                    """
                    SELECT * FROM predictions
                    WHERE match_id = ? AND user_id = ?
                    ORDER BY cycle DESC, innings DESC, over_num DESC
                    """,
                    (match_id, user_id),
                ).fetchall()
        return [self._row_to_pred(r) for r in rows]

    async def get_leaderboard(self, match_id: str, limit: int = 50) -> list[dict[str, Any]]:
        async with self._lock:
            rows = self.conn.execute(
                """
                SELECT
                    user_id,
                    MAX(user_name) AS user_name,
                    SUM(points) AS points,
                    SUM(CASE WHEN points = 10 THEN 1 ELSE 0 END) AS exact_hits,
                    SUM(CASE WHEN points = 3 THEN 1 ELSE 0 END) AS near_hits,
                    COUNT(*) AS total_predictions,
                    SUM(scored) AS scored_predictions
                FROM predictions
                WHERE match_id = ?
                GROUP BY user_id
                ORDER BY points DESC, exact_hits DESC, total_predictions ASC, user_name ASC
                LIMIT ?
                """,
                (match_id, limit),
            ).fetchall()
        return [
            {
                "rank": idx + 1,
                "userId": r["user_id"],
                "name": r["user_name"],
                "points": int(r["points"] or 0),
                "exactHits": int(r["exact_hits"] or 0),
                "nearHits": int(r["near_hits"] or 0),
                "totalPredictions": int(r["total_predictions"] or 0),
                "scoredPredictions": int(r["scored_predictions"] or 0),
            }
            for idx, r in enumerate(rows)
        ]

    async def insert_chat_message(self, message: dict[str, Any]) -> dict[str, Any]:
        async with self._lock:
            self.conn.execute(
                """
                INSERT INTO chat_messages (id, match_id, user_id, user_name, role, text, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message["id"],
                    message["matchId"],
                    message["userId"],
                    message["userName"],
                    message["role"],
                    message["text"],
                    message["createdAt"],
                ),
            )
            self.conn.commit()
        return message

    async def get_recent_chat(self, match_id: str, limit: int = 50) -> list[dict[str, Any]]:
        async with self._lock:
            rows = self.conn.execute(
                """
                SELECT * FROM chat_messages
                WHERE match_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (match_id, limit),
            ).fetchall()
        docs = [
            {
                "id": r["id"],
                "matchId": r["match_id"],
                "userId": r["user_id"],
                "userName": r["user_name"],
                "role": r["role"],
                "text": r["text"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]
        docs.reverse()
        return docs


async def create_repository(settings: Any) -> BaseRepository:
    """Try MongoDB first; fall back cleanly to persistent SQLite if enabled and MongoDB is unavailable."""
    if settings.mongodb_url:
        mongo = MongoRepository(settings.mongodb_url, settings.mongodb_db)
        try:
            await mongo.init()
            return mongo
        except Exception as exc:
            await mongo.close()
            if not settings.use_sqlite_fallback:
                raise
            logger.warning("MongoDB unreachable (%s); falling back to persistent SQLite.", exc)

    sqlite_repo = SQLiteRepository(settings.sqlite_path)
    await sqlite_repo.init()
    return sqlite_repo
