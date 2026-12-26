from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

logger = logging.getLogger("krikbuzz.ai")

# Layer 1 deterministic moderation patterns (obfuscation-normalized)
_BANNED_PATTERNS: list[tuple[str, str]] = [
    (r"\b(f+u+c+k|s+h+i+t|b+i+t+c+h|a+s+s+h+o+l+e|b+a+s+t+a+r+d|c+u+n+t|m+o+t+h+e+r+f+u+c+k|d+i+c+k+h+e+a+d)\w*\b", "profanity"),
    (r"\b(i+d+i+o+t|m+o+r+o+n|s+t+u+p+i+d|l+o+s+e+r|t+r+a+s+h|c+l+o+w+n)\s+(fan|you|bro|guy|player|team)\b", "harassment"),
    (r"\b(go\s+die|kill\s+yourself|kys|i\s+will\s+kill|murder\s+you|hurt\s+you)\b", "threat"),
    (r"\b(hate\s+you|disgusting\s+scum|piece\s+of\s+garbage|scum\s+of)\b", "abuse"),
    (r"\b(match\s*fix\w*|scammer|fraud|stupid\s+cheat)\b", "abuse"),
    (r"\b(madarchod|bhenchod|chutiya|harami|gaandu|bc|mc)\b", "profanity"),
    (r"\b(n+i+g+g+a|n+i+g+g+e+r|f+a+g+g+o+t|r+e+t+a+r+d)\w*\b", "hate speech"),
]

_LEET_MAP = str.maketrans(
    {
        "@": "a",
        "4": "a",
        "3": "e",
        "1": "i",
        "!": "i",
        "0": "o",
        "$": "s",
        "5": "s",
        "7": "t",
        "+": "t",
        "*": "",
        ".": " ",
        "_": " ",
        "-": " ",
    }
)

_OUT_OF_SCOPE_PATTERNS = [
    (r"\b(weather|rain|temperature|humidity|wind|forecast)\b", "weather conditions"),
    (r"\b(umpire|referee|commentator name|broadcaster)\b", "match officials or broadcast crew"),
    (r"\b(stadium capacity|tickets?|price|parking|attendance|crowd size)\b", "venue ticketing or crowd figures"),
    (r"\b(career|world cup|ipl history|test match|odi record|all[- ]time|last year|previous series|ranking)\b", "historical or career statistics outside this match"),
    (r"\b(injur\w*|fitness|net worth|salary|wife|girlfriend|age|birthday|height|jersey number)\b", "personal or medical player details"),
    (r"\b(ball speed|kmph|mph|exit velocity|pitch report|dew|toss|drs|ultraedge|snicko|hawkeye)\b", "tracking, toss, or pitch data"),
    (r"\b(who will win|predict the winner|guarantee|betting|odds)\b", "future match outcomes or betting odds"),
]


def _normalize_text(text: str) -> str:
    lowered = text.lower().translate(_LEET_MAP)
    collapsed = re.sub(r"(.)\1{2,}", r"\1\1", lowered)
    return re.sub(r"\s+", " ", collapsed).strip()


def _extract_numbers(text: str) -> set[str]:
    nums = set()
    for match in re.findall(r"\b\d+(?:\.\d+)?\b", text):
        nums.add(match)
        # Normalize 5.0 -> 5, 10.00 -> 10
        try:
            f = float(match)
            if f.is_integer():
                nums.add(str(int(f)))
        except ValueError:
            pass
    return nums


class AIService:
    """Provider-agnostic AI service with strict grounding, verification, and local fallbacks."""

    def __init__(self, settings: Any) -> None:
        self.settings = settings
        self.provider, self.model = self._detect_provider()

    def _detect_provider(self) -> tuple[str, str]:
        if self.settings.gemini_api_key:
            return "gemini", self.settings.gemini_model
        if self.settings.groq_api_key:
            return "groq", self.settings.groq_model
        if self.settings.openrouter_api_key:
            return "openrouter", self.settings.openrouter_model
        if self.settings.openai_api_key:
            return "openai", self.settings.openai_model
        return "grounded-fallback", "deterministic-v1"

    async def _call_llm(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 180, timeout: float = 8.0) -> str | None:
        if self.provider == "grounded-fallback":
            return None
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                if self.provider == "gemini":
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
                    resp = await client.post(
                        url,
                        params={"key": self.settings.gemini_api_key},
                        json={
                            "systemInstruction": {"parts": [{"text": system_prompt}]},
                            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                            "generationConfig": {"temperature": 0.2, "maxOutputTokens": max_tokens},
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                    text = "".join(p.get("text", "") for p in parts).strip()
                    return text or None

                if self.provider == "groq":
                    url = "https://api.groq.com/openai/v1/chat/completions"
                    key = self.settings.groq_api_key
                elif self.provider == "openrouter":
                    url = "https://openrouter.ai/api/v1/chat/completions"
                    key = self.settings.openrouter_api_key
                else:
                    url = f"{self.settings.openai_base_url.rstrip('/')}/chat/completions"
                    key = self.settings.openai_api_key

                resp = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    json={
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                        "temperature": 0.2,
                        "max_tokens": max_tokens,
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                text = data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
                return text or None
        except Exception as exc:
            logger.warning("LLM call failed (%s): %s", self.provider, exc)
            return None

    # ------------------------------------------------------------------
    # M5: Chat Moderation
    # ------------------------------------------------------------------
    def check_rules_moderation(self, text: str) -> dict[str, Any]:
        """Fast deterministic safety filter (zero cost, runs before consuming chat rate limit)."""
        normalized = _normalize_text(text)

        for pattern, reason in _BANNED_PATTERNS:
            if re.search(pattern, normalized, flags=re.IGNORECASE):
                return {"allowed": False, "reason": f"Message blocked for {reason}. Keep fan chat respectful.", "source": "rules"}

        if len(text) > 12 and len(set(text.lower().replace(" ", ""))) <= 2:
            return {"allowed": False, "reason": "Message blocked as spam.", "source": "rules"}

        return {"allowed": True, "reason": "ok", "source": "rules"}

    async def moderate_chat(self, text: str, *, skip_rules: bool = False) -> dict[str, Any]:
        if not skip_rules:
            rule_check = self.check_rules_moderation(text)
            if not rule_check["allowed"]:
                return rule_check

        # Layer 2: LLM semantic moderation when configured
        if self.provider != "grounded-fallback":
            system_prompt = (
                "You are a strict cricket fan chat moderator. "
                "Reply ONLY with valid JSON: {\"allowed\": true|false, \"reason\": \"short reason\"}. "
                "Block hate speech, profanity, harassment, personal abuse, threats, and spam. "
                "Allow enthusiastic cricket banter, team cheering, and mild frustration about shots/wickets."
            )
            raw = await self._call_llm(system_prompt, f"Message: {text}", max_tokens=60, timeout=4.0)
            if raw:
                try:
                    match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
                    if match:
                        parsed = json.loads(match.group(0))
                        if "allowed" in parsed:
                            return {
                                "allowed": bool(parsed["allowed"]),
                                "reason": str(parsed.get("reason") or ("OK" if parsed["allowed"] else "Blocked by AI moderation.")),
                                "source": self.provider,
                            }
                except Exception:
                    pass

        return {"allowed": True, "reason": "ok", "source": "rules"}

    # ------------------------------------------------------------------
    # M6(a): One-line grounded live ball commentary (async, non-blocking)
    # ------------------------------------------------------------------
    def _fallback_commentary(self, ball: dict[str, Any]) -> str:
        over = ball["displayOver"]
        bowler = ball["bowler"]
        batter = ball["batter"]
        score = ball["scoreAfter"]
        score_str = f"{score['runs']}/{score['wickets']}"

        if ball["isWicket"]:
            w_type = ball.get("wicketType") or "out"
            return f"{over} — WICKET! {bowler} removes {batter} ({w_type}); {ball['battingTeam']} move to {score_str}."
        if ball["extraType"] == "wide":
            return f"{over} — Wide from {bowler}, {ball['runsExtras']} extra run added; score is {score_str}."
        if ball["extraType"] == "noball":
            return f"{over} — No-ball by {bowler}! {ball['runsTotal']} total runs on the delivery, {score_str}."
        if ball["extraType"] in {"bye", "legbye"}:
            label = "bye" if ball["extraType"] == "bye" else "leg-bye"
            return f"{over} — {ball['runsExtras']} {label} off {bowler}'s delivery; {ball['battingTeam']} {score_str}."
        runs = ball["runsBat"]
        if runs == 6:
            return f"{over} — SIX! {batter} launches {bowler} over the ropes, taking {ball['battingTeam']} to {score_str}."
        if runs == 4:
            return f"{over} — FOUR! Crisp boundary by {batter} off {bowler}; {ball['battingTeam']} reach {score_str}."
        if runs == 0:
            return f"{over} — Dot ball: {bowler} keeps {batter} quiet, {ball['battingTeam']} stay at {score_str}."
        plural = "run" if runs == 1 else "runs"
        return f"{over} — {batter} picks up {runs} {plural} off {bowler}; score moves to {score_str}."

    async def generate_commentary(self, ball: dict[str, Any]) -> tuple[str, str]:
        fallback = self._fallback_commentary(ball)
        if self.provider == "grounded-fallback":
            return fallback, "grounded-fallback"

        facts = {
            "over": ball["displayOver"],
            "bowler": ball["bowler"],
            "batter": ball["batter"],
            "battingTeam": ball["battingTeam"],
            "runsBat": ball["runsBat"],
            "runsExtras": ball["runsExtras"],
            "runsTotal": ball["runsTotal"],
            "extraType": ball["extraType"],
            "isWicket": ball["isWicket"],
            "wicketType": ball["wicketType"],
            "scoreAfter": ball["scoreAfter"],
        }
        system_prompt = (
            "Write exactly ONE punchy line (max 22 words) of live cricket commentary using ONLY the JSON facts provided. "
            "Do not invent shot zones, ball speeds, crowd reactions, or unstated numbers."
        )
        text = await self._call_llm(system_prompt, json.dumps(facts), max_tokens=60, timeout=5.0)
        if not text:
            return fallback, "grounded-fallback"

        # Verify no fabricated numbers entered commentary
        allowed_nums = _extract_numbers(json.dumps(facts))
        if not _extract_numbers(text).issubset(allowed_nums):
            return fallback, "grounded-fallback"

        return text.splitlines()[0].strip(), self.provider

    # ------------------------------------------------------------------
    # G2: Innings summary with 3 highlights
    # ------------------------------------------------------------------
    def _fallback_innings_summary(self, inn: dict[str, Any]) -> dict[str, Any]:
        team = inn["battingTeam"]["name"]
        batters = sorted(inn["battingStats"], key=lambda b: (-b["runs"], b["balls"]))
        bowlers = sorted(inn["bowlingStats"], key=lambda b: (-b["wickets"], b["runs"]))

        h1 = f"{team} finished on {inn['runs']}/{inn['wickets']} in {inn['overs']} overs (run rate {inn['runRate']})."
        if batters:
            top = batters[0]
            h2 = f"Top scorer: {top['name']} made {top['runs']} off {top['balls']} balls ({top['fours']} fours, {top['sixes']} sixes)."
        else:
            h2 = "No batting data recorded for this innings."

        if bowlers:
            best = bowlers[0]
            h3 = f"Bowling pick: {best['name']} took {best['wickets']}/{best['runs']} in {best['overs']} overs (econ {best['economy']})."
        else:
            h3 = "No bowling data recorded for this innings."

        return {
            "headline": f"{team} posted {inn['runs']}/{inn['wickets']} ({inn['overs']} ov)",
            "highlights": [h1, h2, h3],
            "provider": "grounded-fallback",
        }

    async def generate_innings_summary(self, inn: dict[str, Any]) -> dict[str, Any]:
        fallback = self._fallback_innings_summary(inn)
        if self.provider == "grounded-fallback":
            return fallback

        facts = {
            "battingTeam": inn["battingTeam"]["name"],
            "runs": inn["runs"],
            "wickets": inn["wickets"],
            "overs": inn["overs"],
            "runRate": inn["runRate"],
            "fours": inn["fours"],
            "sixes": inn["sixes"],
            "extras": inn["extras"],
            "topBatters": sorted(inn["battingStats"], key=lambda b: (-b["runs"], b["balls"]))[:3],
            "topBowlers": sorted(inn["bowlingStats"], key=lambda b: (-b["wickets"], b["runs"]))[:3],
        }
        system_prompt = (
            "Summarize the completed cricket innings as JSON {\"headline\": \"...\", \"highlights\": [\"...\", \"...\", \"...\"]} "
            "with EXACTLY 3 highlights. Every stat and number MUST come verbatim from the JSON facts."
        )
        raw = await self._call_llm(system_prompt, json.dumps(facts), max_tokens=200, timeout=8.0)
        if not raw:
            return fallback
        try:
            m = re.search(r"\{.*\}", raw, flags=re.DOTALL)
            if not m:
                return fallback
            parsed = json.loads(m.group(0))
            highlights = parsed.get("highlights")
            headline = parsed.get("headline")
            if isinstance(highlights, list) and len(highlights) == 3 and isinstance(headline, str):
                combined = headline + " " + " ".join(str(x) for x in highlights)
                if _extract_numbers(combined).issubset(_extract_numbers(json.dumps(facts))):
                    return {
                        "headline": headline.strip(),
                        "highlights": [str(x).strip() for x in highlights],
                        "provider": self.provider,
                    }
        except Exception:
            pass
        return fallback

    # ------------------------------------------------------------------
    # M6(b): "Ask the match" — strictly grounded QA + hallucination guard
    # ------------------------------------------------------------------
    def _build_match_facts(self, match: dict[str, Any], snapshot: dict[str, Any], cycle_balls: list[dict[str, Any]]) -> dict[str, Any]:
        sc = snapshot["scorecard"]
        all_batters = []
        all_bowlers = []
        for inn_key, inn in sc["inningsDetails"].items():
            for b in inn["battingStats"]:
                all_batters.append({"innings": int(inn_key), "team": inn["battingTeam"]["code"], **b})
            for bw in inn["bowlingStats"]:
                all_bowlers.append({"innings": int(inn_key), "team": inn["bowlingTeam"]["code"], **bw})

        last_ball = cycle_balls[-1] if cycle_balls else None
        return {
            "matchId": match["id"],
            "title": match["title"],
            "venue": match["venue"],
            "format": match["format"],
            "totalOvers": match["totalOvers"],
            "cycle": sc["cycle"],
            "totalBallsRecorded": len(cycle_balls),
            "currentInnings": sc["currentInnings"],
            "battingTeam": sc["battingTeam"]["name"],
            "bowlingTeam": sc["bowlingTeam"]["name"],
            "score": f"{sc['runs']}/{sc['wickets']}",
            "runs": sc["runs"],
            "wickets": sc["wickets"],
            "overs": sc["overs"],
            "legalBalls": sc["legalBalls"],
            "runRate": sc["runRate"],
            "target": sc["target"],
            "requiredRuns": sc["requiredRuns"],
            "ballsRemaining": sc["ballsRemaining"],
            "requiredRunRate": sc["requiredRunRate"],
            "fours": sc["fours"],
            "sixes": sc["sixes"],
            "extras": sc["extras"],
            "partnership": sc["partnership"],
            "resultText": sc["resultText"],
            "inningsSummary": sc["innings"],
            "batters": all_batters,
            "bowlers": all_bowlers,
            "overRunsCurrentInnings": sc["overRuns"],
            "fallOfWickets": sc["fallOfWickets"],
            "lastBall": {
                "seq": last_ball["seq"],
                "over": last_ball["displayOver"],
                "batter": last_ball["batter"],
                "bowler": last_ball["bowler"],
                "runsTotal": last_ball["runsTotal"],
                "isWicket": last_ball["isWicket"],
                "extraType": last_ball["extraType"],
            }
            if last_ball
            else None,
        }

    def _deterministic_answer(self, question: str, facts: dict[str, Any]) -> tuple[str, list[str]]:
        q = question.lower().strip()

        # Check out-of-scope questions first
        for pattern, label in _OUT_OF_SCOPE_PATTERNS:
            if re.search(pattern, q):
                return (
                    f"I can't answer that from the stored match data — information about {label} is not recorded in this match feed.",
                    ["guardrail:out-of-scope"],
                )

        if facts["totalBallsRecorded"] == 0:
            return (
                "No deliveries have been bowled in the current match cycle yet, so there are no stats to report.",
                ["scorecard"],
            )

        batters = facts["batters"]
        bowlers = facts["bowlers"]

        # Top scorer / highest runs
        if any(k in q for k in ("top scorer", "highest scorer", "most runs", "leading run", "best batter", "best batsman", "who scored the most")):
            if not batters:
                return "No batting stats are available yet.", ["batters"]
            top = max(batters, key=lambda b: (b["runs"], -b["balls"]))
            return (
                f"{top['name']} ({top['team']}) is the top scorer with {top['runs']} runs off {top['balls']} balls "
                f"({top['fours']} fours, {top['sixes']} sixes, SR {top['strikeRate']}).",
                ["battingStats"],
            )

        # Best bowler / most wickets
        if any(k in q for k in ("best bowler", "top bowler", "most wickets", "leading wicket", "highest wicket", "who took the most")):
            if not bowlers:
                return "No bowling stats are available yet.", ["bowlers"]
            top = max(bowlers, key=lambda b: (b["wickets"], -b["runs"], b["legalBalls"]))
            if top["wickets"] == 0:
                econ_best = min((b for b in bowlers if b["legalBalls"] > 0), key=lambda b: b["economy"], default=top)
                return (
                    f"No wickets have fallen yet. {econ_best['name']} ({econ_best['team']}) has the best economy "
                    f"at {econ_best['economy']} ({econ_best['runs']} runs in {econ_best['overs']} overs).",
                    ["bowlingStats"],
                )
            return (
                f"{top['name']} ({top['team']}) is the leading wicket-taker with {top['wickets']} wicket(s) for "
                f"{top['runs']} runs in {top['overs']} overs (economy {top['economy']}).",
                ["bowlingStats"],
            )

        # Specific over lookup e.g. "over 2"
        over_match = re.search(r"\bover\s+(\d+)\b", q)
        if over_match:
            ov = over_match.group(1)
            ov_map = facts["overRunsCurrentInnings"]
            if ov in ov_map:
                return (
                    f"In over {ov} of the current innings ({facts['battingTeam']}), {ov_map[ov]} run(s) were scored.",
                    ["overRuns"],
                )
            return (
                f"Over {ov} has no deliveries recorded yet in the current innings.",
                ["overRuns"],
            )

        # Last ball
        if any(k in q for k in ("last ball", "previous ball", "latest ball", "just happened")):
            lb = facts["lastBall"]
            if not lb:
                return "No ball has been bowled yet.", ["balls"]
            if lb["isWicket"]:
                return (
                    f"The last ball ({lb['over']}, seq {lb['seq']}) was a WICKET: {lb['bowler']} dismissed {lb['batter']}.",
                    ["lastBall"],
                )
            extra = f" ({lb['extraType']})" if lb["extraType"] else ""
            return (
                f"On the last ball ({lb['over']}, seq {lb['seq']}), {lb['bowler']} bowled to {lb['batter']} for {lb['runsTotal']} run(s){extra}.",
                ["lastBall"],
            )

        # Boundaries (fours / sixes)
        if any(k in q for k in ("six", "sixes", "four", "fours", "boundar")):
            return (
                f"In the current innings, {facts['battingTeam']} have hit {facts['fours']} four(s) and {facts['sixes']} six(es).",
                ["scorecard"],
            )

        # Extras
        if "extra" in q or "wide" in q or "no ball" in q or "noball" in q or "bye" in q:
            ex = facts["extras"]
            return (
                f"{facts['battingTeam']} have {ex['total']} extra run(s) in the current innings "
                f"(wides: {ex['wide']}, no-balls: {ex['noball']}, byes: {ex['bye']}, leg-byes: {ex['legbye']}).",
                ["extras"],
            )

        # Partnership
        if "partnership" in q:
            p = facts["partnership"]
            return (
                f"The current unbroken partnership is {p['runs']} run(s) off {p['balls']} ball(s).",
                ["partnership"],
            )

        # Target / required run rate
        if any(k in q for k in ("target", "need to win", "required", "chase", "rrr")):
            if facts["target"] is None:
                return (
                    f"No target is set yet — it is still innings 1 ({facts['battingTeam']} are {facts['score']} in {facts['overs']} overs).",
                    ["scorecard"],
                )
            if facts["resultText"]:
                return f"The match is complete: {facts['resultText']}.", ["scorecard"]
            return (
                f"Target is {facts['target']}. {facts['battingTeam']} need {facts['requiredRuns']} run(s) from "
                f"{facts['ballsRemaining']} legal ball(s) (RRR {facts['requiredRunRate']}).",
                ["scorecard"],
            )

        # Run rate
        if "run rate" in q or "crr" in q or "scoring rate" in q:
            return (
                f"{facts['battingTeam']}'s current run rate is {facts['runRate']} ({facts['score']} in {facts['overs']} overs).",
                ["scorecard"],
            )

        # Fall of wickets / wickets
        if any(k in q for k in ("wicket", "who got out", "dismiss", "fall of")):
            fow = facts["fallOfWickets"]
            if not fow:
                return f"No wickets have fallen in the current innings ({facts['battingTeam']} are {facts['score']}).", ["fallOfWickets"]
            details = ", ".join(f"{w['batter']} ({w['type']} off {w['bowler']} at {w['runs']} in {w['overs']})" for w in fow)
            return f"{len(fow)} wicket(s) have fallen in the current innings: {details}.", ["fallOfWickets"]

        # Current score / general match status
        if any(k in q for k in ("score", "status", "summary", "who is batting", "who is bowling", "overs", "match")):
            if facts["resultText"]:
                return f"Match complete: {facts['resultText']}. Final active score: {facts['battingTeam']} {facts['score']} ({facts['overs']} ov).", ["scorecard"]
            return (
                f"{facts['battingTeam']} are {facts['score']} in {facts['overs']} overs (run rate {facts['runRate']}) "
                f"in innings {facts['currentInnings']}.",
                ["scorecard"],
            )

        # Unknown / specific stat not directly matched — refuse cleanly rather than inventing!
        return (
            "I can only answer questions backed by the stored ball-by-ball data (scores, overs, run rate, top scorer, "
            "best bowler, wickets, boundaries, extras, partnership, over totals, target, or last ball). "
            "I can't answer that question from the available match data.",
            ["guardrail:insufficient-data"],
        )

    async def ask_match(
        self,
        question: str,
        match: dict[str, Any],
        snapshot: dict[str, Any],
        cycle_balls: list[dict[str, Any]],
    ) -> dict[str, Any]:
        facts = self._build_match_facts(match, snapshot, cycle_balls)
        q_lower = question.lower()

        # Hard guardrail: always refuse out-of-scope questions before calling any LLM.
        for pattern, label in _OUT_OF_SCOPE_PATTERNS:
            if re.search(pattern, q_lower):
                return {
                    "answer": f"I can't answer that from the stored match data — information about {label} is not recorded in this match feed.",
                    "grounded": True,
                    "refused": True,
                    "sources": ["guardrail:out-of-scope"],
                    "provider": "guardrail",
                }

        det_answer, det_sources = self._deterministic_answer(question, facts)
        is_det_refusal = any(s.startswith("guardrail:") for s in det_sources)

        if self.provider == "grounded-fallback" or facts["totalBallsRecorded"] == 0:
            return {
                "answer": det_answer,
                "grounded": True,
                "refused": is_det_refusal,
                "sources": det_sources,
                "provider": "grounded-fallback",
            }

        system_prompt = (
            "You are Krikbuzz Live's match data assistant. Answer ONLY using the JSON MATCH_FACTS provided. "
            "CRITICAL RULES: "
            "1) Every single number you output MUST appear verbatim in MATCH_FACTS. "
            "2) If the question cannot be answered strictly from MATCH_FACTS, reply starting with 'I cannot answer that from the stored match data'. "
            "3) Keep your answer concise (1-3 sentences)."
        )
        user_prompt = f"MATCH_FACTS:\n{json.dumps(facts)}\n\nQUESTION: {question}"
        llm_answer = await self._call_llm(system_prompt, user_prompt, max_tokens=160, timeout=8.0)
        if not llm_answer:
            return {
                "answer": det_answer,
                "grounded": True,
                "refused": is_det_refusal,
                "sources": det_sources,
                "provider": "grounded-fallback",
            }

        # Post-generation numeric grounding verifier: reject any number not present in facts or question!
        allowed_nums = _extract_numbers(json.dumps(facts)) | _extract_numbers(question)
        answer_nums = _extract_numbers(llm_answer)
        if not answer_nums.issubset(allowed_nums):
            logger.warning(
                "AI Ask guardrail rejected ungrounded numbers %s in answer: %s",
                answer_nums - allowed_nums,
                llm_answer,
            )
            return {
                "answer": det_answer,
                "grounded": True,
                "refused": is_det_refusal,
                "sources": det_sources + ["verifier:fallback"],
                "provider": "grounded-verifier-fallback",
            }

        refused = llm_answer.lower().startswith("i cannot answer") or llm_answer.lower().startswith("i can't answer")
        return {
            "answer": llm_answer,
            "grounded": True,
            "refused": refused,
            "sources": ["matchFacts", self.provider],
            "provider": self.provider,
        }
