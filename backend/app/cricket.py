from __future__ import annotations

import random
from datetime import datetime, timezone
from typing import Any

BUCKETS: tuple[str, ...] = ("0-5", "6-10", "11+")

DEMO_MATCH_CONFIG: dict[str, Any] = {
    "id": "demo",
    "title": "India vs Australia · Live T5 Thriller",
    "shortTitle": "IND vs AUS",
    "format": "T5",
    "venue": "Wankhede Stadium, Mumbai",
    "totalOvers": 5,
    "status": "live",
    "teamA": {
        "code": "IND",
        "name": "India",
        "color": "#2563eb",
        "batters": [
            "R. Sharma",
            "V. Kohli",
            "S. Yadav",
            "H. Pandya",
            "R. Pant",
            "R. Jadeja",
            "A. Patel",
            "J. Bumrah",
            "M. Siraj",
            "K. Yadav",
            "A. Singh",
        ],
        "bowlers": ["J. Bumrah", "M. Siraj", "H. Pandya", "A. Patel", "K. Yadav"],
    },
    "teamB": {
        "code": "AUS",
        "name": "Australia",
        "color": "#eab308",
        "batters": [
            "T. Head",
            "M. Marsh",
            "G. Maxwell",
            "J. Inglis",
            "T. David",
            "M. Stoinis",
            "P. Cummins",
            "M. Starc",
            "A. Zampa",
            "J. Hazlewood",
            "N. Ellis",
        ],
        "bowlers": ["M. Starc", "P. Cummins", "J. Hazlewood", "A. Zampa", "G. Maxwell"],
    },
}

DEFAULT_MATCHES: list[dict[str, Any]] = [
    DEMO_MATCH_CONFIG,
    {
        "id": "ipl-rcb-csk",
        "title": "Bengaluru vs Chennai · Classic Rivalry",
        "shortTitle": "BLR vs CHE",
        "format": "T5",
        "venue": "M. Chinnaswamy Stadium, Bengaluru",
        "totalOvers": 5,
        "status": "scheduled",
        "teamA": {
            "code": "BLR",
            "name": "Bengaluru",
            "color": "#dc2626",
            "batters": [
                "V. Kohli",
                "F. du Plessis",
                "R. Patidar",
                "G. Maxwell",
                "D. Karthik",
                "C. Green",
                "M. Lomror",
                "K. Sharma",
                "M. Siraj",
                "Y. Dayal",
                "L. Ferguson",
            ],
            "bowlers": ["M. Siraj", "Y. Dayal", "L. Ferguson", "K. Sharma", "C. Green"],
        },
        "teamB": {
            "code": "CHE",
            "name": "Chennai",
            "color": "#f59e0b",
            "batters": [
                "R. Gaikwad",
                "R. Ravindra",
                "S. Dube",
                "D. Mitchell",
                "MS Dhoni",
                "R. Jadeja",
                "M. Ali",
                "D. Chahar",
                "S. Thakur",
                "M. Pathirana",
                "T. Deshpande",
            ],
            "bowlers": ["D. Chahar", "M. Pathirana", "R. Jadeja", "S. Thakur", "M. Ali"],
        },
    },
]

WICKET_TYPES = ("caught", "bowled", "lbw", "run out", "stumped")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def format_overs(legal_balls: int) -> str:
    return f"{legal_balls // 6}.{legal_balls % 6}"


def calc_run_rate(runs: int, legal_balls: int) -> float:
    if legal_balls <= 0:
        return 0.0
    return round((runs * 6.0) / legal_balls, 2)


def runs_to_bucket(runs: int) -> str:
    if runs <= 5:
        return "0-5"
    if runs <= 10:
        return "6-10"
    return "11+"


def score_prediction(predicted_bucket: str, actual_runs: int) -> tuple[int, str]:
    """Score a prediction: 10 for exact bucket, 3 for adjacent bucket, 0 otherwise."""
    actual_bucket = runs_to_bucket(actual_runs)
    pred_idx = BUCKETS.index(predicted_bucket)
    actual_idx = BUCKETS.index(actual_bucket)
    diff = abs(pred_idx - actual_idx)
    if diff == 0:
        return 10, actual_bucket
    if diff == 1:
        return 3, actual_bucket
    return 0, actual_bucket


def get_innings_teams(match: dict[str, Any], innings: int) -> tuple[dict[str, Any], dict[str, Any]]:
    if innings == 1:
        return match["teamA"], match["teamB"]
    return match["teamB"], match["teamA"]


def compute_innings_state(
    match: dict[str, Any],
    innings: int,
    balls: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute exact cricket state for a single innings strictly from stored deliveries."""
    batting_team, bowling_team = get_innings_teams(match, innings)
    batters_order: list[str] = batting_team["batters"]
    bowlers_order: list[str] = bowling_team["bowlers"]
    total_overs = int(match.get("totalOvers", 5))

    runs = 0
    wickets = 0
    legal_balls = 0
    extras = {"wide": 0, "noball": 0, "bye": 0, "legbye": 0, "total": 0}
    fours = 0
    sixes = 0
    over_runs: dict[int, int] = {}
    over_balls: dict[int, list[dict[str, Any]]] = {}
    over_legal_counts: dict[int, int] = {}
    fall_of_wickets: list[dict[str, Any]] = []

    batting_stats: dict[str, dict[str, Any]] = {}
    bowling_stats: dict[str, dict[str, Any]] = {}

    def ensure_batter(name: str) -> dict[str, Any]:
        if name not in batting_stats:
            batting_stats[name] = {
                "name": name,
                "runs": 0,
                "balls": 0,
                "fours": 0,
                "sixes": 0,
                "strikeRate": 0.0,
                "out": False,
                "dismissal": "not out",
            }
        return batting_stats[name]

    def ensure_bowler(name: str) -> dict[str, Any]:
        if name not in bowling_stats:
            bowling_stats[name] = {
                "name": name,
                "legalBalls": 0,
                "overs": "0.0",
                "runs": 0,
                "wickets": 0,
                "wides": 0,
                "noballs": 0,
                "economy": 0.0,
            }
        return bowling_stats[name]

    striker = batters_order[0]
    non_striker = batters_order[1]
    next_batter_idx = 2

    # Replay every delivery in order to derive exact striker/non-striker and stats
    for ball in balls:
        b_name = ball["batter"]
        ns_name = ball.get("nonStriker", non_striker)
        bw_name = ball["bowler"]
        over_num = int(ball["over"])  # 1-indexed
        runs_bat = int(ball.get("runsBat", 0))
        runs_extras = int(ball.get("runsExtras", 0))
        runs_total = int(ball.get("runsTotal", runs_bat + runs_extras))
        extra_type = ball.get("extraType")
        is_legal = bool(ball.get("isLegal", extra_type not in {"wide", "noball"}))
        is_wicket = bool(ball.get("isWicket", False))

        striker = b_name
        non_striker = ns_name

        bs = ensure_batter(b_name)
        ensure_batter(ns_name)
        bw = ensure_bowler(bw_name)

        runs += runs_total
        over_runs[over_num] = over_runs.get(over_num, 0) + runs_total
        over_balls.setdefault(over_num, []).append(ball)

        if is_legal:
            legal_balls += 1
            over_legal_counts[over_num] = over_legal_counts.get(over_num, 0) + 1
            bw["legalBalls"] += 1

        if extra_type in {"wide", "noball", "bye", "legbye"}:
            extras[extra_type] += runs_extras
            extras["total"] += runs_extras
            if extra_type == "wide":
                bw["wides"] += runs_extras
            elif extra_type == "noball":
                bw["noballs"] += runs_extras

        # Batter balls faced: all except wides
        if extra_type != "wide":
            bs["balls"] += 1
        bs["runs"] += runs_bat
        if runs_bat == 4:
            bs["fours"] += 1
            fours += 1
        elif runs_bat == 6:
            bs["sixes"] += 1
            sixes += 1

        # Bowler runs conceded: bat runs + wide + noball (not bye/legbye)
        if extra_type in {"bye", "legbye"}:
            bw["runs"] += runs_bat
        else:
            bw["runs"] += runs_total

        if is_wicket:
            wickets += 1
            dismissed = ball.get("dismissedBatter") or b_name
            w_type = ball.get("wicketType") or "caught"
            ds = ensure_batter(dismissed)
            ds["out"] = True
            if w_type == "bowled":
                ds["dismissal"] = f"b {bw_name}"
            elif w_type == "lbw":
                ds["dismissal"] = f"lbw b {bw_name}"
            elif w_type == "run out":
                ds["dismissal"] = "run out"
            elif w_type == "stumped":
                ds["dismissal"] = f"st b {bw_name}"
            else:
                ds["dismissal"] = f"c & b {bw_name}"

            if w_type != "run out":
                bw["wickets"] += 1

            fall_of_wickets.append(
                {
                    "wicket": wickets,
                    "runs": runs,
                    "overs": format_overs(legal_balls),
                    "batter": dismissed,
                    "bowler": bw_name,
                    "type": w_type,
                }
            )

            if next_batter_idx < len(batters_order):
                new_batter = batters_order[next_batter_idx]
                next_batter_idx += 1
                if dismissed == striker:
                    striker = new_batter
                else:
                    non_striker = new_batter
        else:
            # Rotate strike on odd runs running between wickets (not wides of 1)
            runs_for_swap = runs_bat if extra_type in {"wide", "noball"} else runs_total
            if runs_for_swap % 2 == 1:
                striker, non_striker = non_striker, striker

        # End of over strike swap
        if is_legal and over_legal_counts.get(over_num, 0) == 6:
            striker, non_striker = non_striker, striker

    for bs in batting_stats.values():
        bs["strikeRate"] = round((bs["runs"] * 100.0) / bs["balls"], 2) if bs["balls"] > 0 else 0.0

    for bw in bowling_stats.values():
        bw["overs"] = format_overs(bw["legalBalls"])
        bw["economy"] = round((bw["runs"] * 6.0) / bw["legalBalls"], 2) if bw["legalBalls"] > 0 else 0.0

    current_over = min((legal_balls // 6) + 1, total_overs)
    current_bowler = bowlers_order[(current_over - 1) % len(bowlers_order)]
    is_complete = wickets >= 10 or legal_balls >= total_overs * 6

    recent_overs = []
    for ov in sorted(over_balls.keys(), reverse=True)[:4]:
        chips = [b.get("shortLabel", str(b.get("runsTotal", 0))) for b in over_balls[ov]]
        recent_overs.append(
            {
                "over": ov,
                "runs": over_runs.get(ov, 0),
                "balls": chips,
                "complete": over_legal_counts.get(ov, 0) >= 6,
            }
        )

    return {
        "innings": innings,
        "battingTeam": {"code": batting_team["code"], "name": batting_team["name"], "color": batting_team["color"]},
        "bowlingTeam": {"code": bowling_team["code"], "name": bowling_team["name"], "color": bowling_team["color"]},
        "runs": runs,
        "wickets": wickets,
        "legalBalls": legal_balls,
        "overs": format_overs(legal_balls),
        "runRate": calc_run_rate(runs, legal_balls),
        "extras": extras,
        "fours": fours,
        "sixes": sixes,
        "striker": striker,
        "nonStriker": non_striker,
        "currentBowler": current_bowler,
        "currentOver": current_over,
        "isComplete": is_complete,
        "battingStats": list(batting_stats.values()),
        "bowlingStats": list(bowling_stats.values()),
        "overRuns": {str(k): v for k, v in sorted(over_runs.items())},
        "overLegalCounts": {str(k): v for k, v in sorted(over_legal_counts.items())},
        "fallOfWickets": fall_of_wickets,
        "recentOvers": recent_overs,
    }


def compute_match_snapshot(
    match: dict[str, Any],
    cycle_balls: list[dict[str, Any]],
    *,
    cycle: int = 1,
    last_seq: int = 0,
    summaries: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build full authoritative match scorecard & prediction window from stored balls."""
    total_overs = int(match.get("totalOvers", 5))
    inn1_balls = [b for b in cycle_balls if int(b["innings"]) == 1]
    inn2_balls = [b for b in cycle_balls if int(b["innings"]) == 2]

    inn1 = compute_innings_state(match, 1, inn1_balls)
    inn2 = compute_innings_state(match, 2, inn2_balls) if inn2_balls or inn1["isComplete"] else None

    target = inn1["runs"] + 1 if inn1["isComplete"] else None
    result_text: str | None = None
    match_complete = False
    current_innings = 1
    active = inn1

    if inn2 is not None and inn1["isComplete"]:
        current_innings = 2
        active = inn2
        if target is not None and inn2["runs"] >= target:
            inn2["isComplete"] = True
            match_complete = True
            wickets_left = max(1, 10 - inn2["wickets"])
            result_text = f"{inn2['battingTeam']['name']} won by {wickets_left} wicket{'s' if wickets_left != 1 else ''}"
        elif inn2["isComplete"]:
            match_complete = True
            if inn2["runs"] == inn1["runs"]:
                result_text = "Match tied!"
            else:
                margin = inn1["runs"] - inn2["runs"]
                result_text = f"{inn1['battingTeam']['name']} won by {margin} run{'s' if margin != 1 else ''}"

    required_runs = None
    balls_remaining = None
    required_run_rate = None
    if current_innings == 2 and target is not None and not match_complete:
        required_runs = max(0, target - active["runs"])
        balls_remaining = max(0, total_overs * 6 - active["legalBalls"])
        if balls_remaining > 0:
            required_run_rate = round((required_runs * 6.0) / balls_remaining, 2)

    # Prediction window: fans predict the next over that hasn't started yet!
    started_overs_in_active = {int(b["over"]) for b in (inn2_balls if current_innings == 2 else inn1_balls)}
    next_pred_innings = current_innings
    next_pred_over = 1
    is_pred_open = True

    if match_complete:
        is_pred_open = False
        next_pred_over = total_overs
    else:
        for ov in range(1, total_overs + 1):
            if ov not in started_overs_in_active:
                next_pred_over = ov
                break
        else:
            # All overs in innings 1 have started; allow predicting innings 2 over 1 early!
            if current_innings == 1:
                next_pred_innings = 2
                next_pred_over = 1
            else:
                is_pred_open = False
                next_pred_over = total_overs

    # Current partnership (runs & balls since last wicket in active innings)
    active_balls = inn2_balls if current_innings == 2 else inn1_balls
    p_runs = 0
    p_balls = 0
    for b in reversed(active_balls):
        if b.get("isWicket"):
            break
        p_runs += int(b.get("runsTotal", 0))
        if b.get("extraType") != "wide":
            p_balls += 1

    innings_list = [
        {
            "innings": 1,
            "battingTeam": inn1["battingTeam"],
            "runs": inn1["runs"],
            "wickets": inn1["wickets"],
            "overs": inn1["overs"],
            "runRate": inn1["runRate"],
            "isComplete": inn1["isComplete"],
        }
    ]
    if inn2 is not None:
        innings_list.append(
            {
                "innings": 2,
                "battingTeam": inn2["battingTeam"],
                "runs": inn2["runs"],
                "wickets": inn2["wickets"],
                "overs": inn2["overs"],
                "runRate": inn2["runRate"],
                "isComplete": inn2["isComplete"],
            }
        )

    scorecard = {
        "cycle": cycle,
        "lastSeq": last_seq,
        "currentInnings": current_innings,
        "totalOvers": total_overs,
        "battingTeam": active["battingTeam"],
        "bowlingTeam": active["bowlingTeam"],
        "runs": active["runs"],
        "wickets": active["wickets"],
        "legalBalls": active["legalBalls"],
        "overs": active["overs"],
        "runRate": active["runRate"],
        "extras": active["extras"],
        "fours": active["fours"],
        "sixes": active["sixes"],
        "target": target,
        "requiredRuns": required_runs,
        "ballsRemaining": balls_remaining,
        "requiredRunRate": required_run_rate,
        "striker": active["striker"],
        "nonStriker": active["nonStriker"],
        "currentBowler": active["currentBowler"],
        "partnership": {"runs": p_runs, "balls": p_balls},
        "battingStats": active["battingStats"],
        "bowlingStats": active["bowlingStats"],
        "fallOfWickets": active["fallOfWickets"],
        "recentOvers": active["recentOvers"],
        "overRuns": active["overRuns"],
        "innings": innings_list,
        "inningsDetails": {
            "1": inn1,
            **({"2": inn2} if inn2 is not None else {}),
        },
        "isMatchComplete": match_complete,
        "resultText": result_text,
        "inningsSummaries": summaries or [],
    }

    prediction_window = {
        "cycle": cycle,
        "innings": next_pred_innings,
        "over": next_pred_over,
        "isOpen": is_pred_open,
        "buckets": list(BUCKETS),
        "scoring": {"exact": 10, "adjacent": 3, "miss": 0},
        "lockedOvers": [
            {"innings": current_innings, "over": ov} for ov in sorted(started_overs_in_active)
        ],
    }

    return {
        "scorecard": scorecard,
        "predictionWindow": prediction_window,
        "activeInningsComplete": active["isComplete"],
        "matchComplete": match_complete,
    }


def generate_delivery(
    match: dict[str, Any],
    snapshot: dict[str, Any],
    *,
    seq: int,
    cycle: int,
    forced_outcome: str = "auto",
) -> dict[str, Any]:
    """Generate the next realistic cricket delivery document."""
    sc = snapshot["scorecard"]
    innings = sc["currentInnings"]
    active = sc["inningsDetails"][str(innings)]
    legal_balls_before = active["legalBalls"]
    over_num = (legal_balls_before // 6) + 1  # 1-indexed
    ball_in_over_before = legal_balls_before % 6

    batter = active["striker"]
    non_striker = active["nonStriker"]
    bowler = active["currentBowler"]

    if forced_outcome == "auto":
        outcomes = ["0", "1", "2", "3", "4", "6", "wide", "noball", "bye", "legbye", "wicket"]
        weights = [26, 30, 9, 2, 13, 7, 3, 1, 1, 1, 7]
        # Slightly raise scoring intensity in death overs (final 2 overs)
        if over_num >= max(1, int(match.get("totalOvers", 5)) - 1):
            weights = [18, 25, 9, 2, 16, 12, 4, 2, 1, 1, 10]
        outcome = random.choices(outcomes, weights=weights, k=1)[0]
    else:
        outcome = forced_outcome

    runs_bat = 0
    runs_extras = 0
    extra_type: str | None = None
    is_legal = True
    is_wicket = False
    wicket_type: str | None = None
    dismissed_batter: str | None = None
    short_label = "0"

    if outcome in {"0", "1", "2", "3", "4", "6"}:
        runs_bat = int(outcome)
        short_label = outcome
    elif outcome == "wide":
        runs_extras = 1
        extra_type = "wide"
        is_legal = False
        short_label = "Wd"
    elif outcome == "noball":
        runs_extras = 1
        extra_type = "noball"
        is_legal = False
        runs_bat = random.choice([0, 1, 4]) if forced_outcome == "auto" else 0
        short_label = f"Nb+{runs_bat}" if runs_bat else "Nb"
    elif outcome == "bye":
        runs_extras = 1
        extra_type = "bye"
        short_label = "1b"
    elif outcome == "legbye":
        runs_extras = 1
        extra_type = "legbye"
        short_label = "1lb"
    elif outcome == "wicket":
        is_wicket = True
        wicket_type = random.choice(WICKET_TYPES)
        dismissed_batter = batter
        short_label = "W"

    runs_total = runs_bat + runs_extras
    legal_balls_after = legal_balls_before + (1 if is_legal else 0)
    runs_after = active["runs"] + runs_total
    wickets_after = active["wickets"] + (1 if is_wicket else 0)
    display_over = (
        f"{(legal_balls_after - 1) // 6}.{((legal_balls_after - 1) % 6) + 1}"
        if is_legal
        else f"{legal_balls_before // 6}.{ball_in_over_before + 1}"
    )

    ball = {
        "matchId": match["id"],
        "cycle": cycle,
        "seq": seq,
        "innings": innings,
        "over": over_num,
        "ballInOver": (ball_in_over_before + 1) if is_legal else ball_in_over_before,
        "displayOver": display_over,
        "isLegal": is_legal,
        "runsBat": runs_bat,
        "runsExtras": runs_extras,
        "runsTotal": runs_total,
        "extraType": extra_type,
        "isWicket": is_wicket,
        "wicketType": wicket_type,
        "dismissedBatter": dismissed_batter,
        "batter": batter,
        "nonStriker": non_striker,
        "bowler": bowler,
        "battingTeam": active["battingTeam"]["code"],
        "bowlingTeam": active["bowlingTeam"]["code"],
        "shortLabel": short_label,
        "scoreAfter": {
            "runs": runs_after,
            "wickets": wickets_after,
            "legalBalls": legal_balls_after,
            "overs": format_overs(legal_balls_after),
            "runRate": calc_run_rate(runs_after, legal_balls_after),
        },
        "commentary": None,
        "aiSource": None,
        "createdAt": now_iso(),
    }
    return ball


def is_over_just_completed(ball: dict[str, Any]) -> bool:
    return bool(ball.get("isLegal")) and int(ball.get("ballInOver", 0)) == 6
