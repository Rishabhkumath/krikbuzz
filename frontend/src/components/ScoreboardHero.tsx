import { Activity, Flame, ShieldAlert, Trophy } from "lucide-react";
import type { BallEvent, MatchItem, Scorecard } from "../types";
import { BallChip } from "./BallChip";

interface ScoreboardHeroProps {
  match: MatchItem;
  scorecard: Scorecard;
  lastBall: BallEvent | null;
  wicketPulse: boolean;
}

export function ScoreboardHero({ match, scorecard, lastBall, wicketPulse }: ScoreboardHeroProps) {
  const strikerStat = scorecard.battingStats.find((b) => b.name === scorecard.striker);
  const nonStrikerStat = scorecard.battingStats.find((b) => b.name === scorecard.nonStriker);
  const bowlerStat = scorecard.bowlingStats.find((b) => b.name === scorecard.currentBowler);
  const currentOverGroup = scorecard.recentOvers[0];

  return (
    <section
      aria-label="Live scoreboard"
      className={`relative overflow-hidden rounded-2xl border border-slate-800/90 bg-gradient-to-br from-pitch-850 via-pitch-900 to-pitch-950 p-4 sm:p-5 shadow-xl ${
        wicketPulse ? "animate-wicket-flash border-red-500/70" : ""
      }`}
    >
      {/* Subtle stadium floodlight glow */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -top-24 -right-24 h-56 w-56 rounded-full bg-emerald-500/10 blur-3xl"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -bottom-24 -left-16 h-48 w-48 rounded-full bg-sky-500/10 blur-3xl"
      />

      <div className="relative flex flex-col gap-4">
        {/* Match Meta Row */}
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
          <div className="flex items-center gap-2 min-w-0">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/15 px-2.5 py-0.5 font-semibold text-emerald-300 border border-emerald-500/30">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
              {scorecard.isMatchComplete ? "COMPLETE" : `INN ${scorecard.currentInnings}`}
            </span>
            <span className="truncate font-medium text-slate-300">{match.title}</span>
          </div>
          <span className="tabular-nums text-[11px] text-slate-400 shrink-0">
            Cycle #{scorecard.cycle} · {match.venue}
          </span>
        </div>

        {/* Main Score Row */}
        <div className="flex items-end justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2.5 mb-1">
              <span
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-xs font-extrabold text-white shadow-inner shrink-0"
                style={{ backgroundColor: scorecard.battingTeam.color || "#10b981" }}
              >
                {scorecard.battingTeam.code}
              </span>
              <span className="text-sm sm:text-base font-semibold text-slate-200 truncate">
                {scorecard.battingTeam.name}
              </span>
              <span className="text-xs text-slate-500">vs {scorecard.bowlingTeam.code}</span>
            </div>

            <div className="flex items-baseline gap-2.5" aria-live="polite" aria-atomic="true">
              <span className="text-4xl sm:text-5xl font-black tracking-tight text-white tabular-nums">
                {scorecard.runs}/{scorecard.wickets}
              </span>
              <span className="text-base sm:text-lg font-semibold text-slate-300 tabular-nums">
                ({scorecard.overs} / {scorecard.totalOvers}.0 ov)
              </span>
            </div>
          </div>

          <div className="flex flex-col items-end gap-1 shrink-0">
            <div className="rounded-xl bg-slate-900/90 border border-slate-800 px-3 py-1.5 text-right">
              <div className="text-[10px] uppercase tracking-wider text-slate-400">CRR</div>
              <div className="text-lg font-bold text-emerald-400 tabular-nums leading-tight">
                {scorecard.runRate.toFixed(2)}
              </div>
            </div>
            {lastBall && (
              <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
                <span>Last:</span>
                <BallChip label={lastBall.shortLabel} size="sm" />
              </div>
            )}
          </div>
        </div>

        {/* Innings chips / Target / Result Bar */}
        {scorecard.resultText ? (
          <div
            role="status"
            className="flex items-center gap-2 rounded-xl bg-amber-500/15 border border-amber-400/35 px-3 py-2 text-xs sm:text-sm font-semibold text-amber-200"
          >
            <Trophy className="h-4 w-4 shrink-0 text-amber-400" />
            <span>{scorecard.resultText} · Next cycle starts shortly</span>
          </div>
        ) : scorecard.target !== null && !scorecard.isMatchComplete ? (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-sky-500/10 border border-sky-400/25 px-3 py-2 text-xs text-sky-200">
            <span className="font-semibold tabular-nums">
              Target {scorecard.target} · Need {scorecard.requiredRuns} runs in {scorecard.ballsRemaining} balls
            </span>
            <span className="font-bold text-sky-300 tabular-nums">
              RRR {scorecard.requiredRunRate?.toFixed(2) ?? "—"}
            </span>
          </div>
        ) : scorecard.innings.length > 0 && scorecard.legalBalls === 0 ? (
          <div className="flex items-center gap-2 rounded-xl bg-slate-800/60 border border-slate-700/60 px-3 py-2 text-xs text-slate-300">
            <Activity className="h-3.5 w-3.5 text-emerald-400" />
            <span>Waiting for first delivery of innings {scorecard.currentInnings}...</span>
          </div>
        ) : null}

        {/* Previous innings summary strip when in 2nd innings */}
        {scorecard.innings.length > 1 && (
          <div className="flex flex-wrap gap-2 text-xs">
            {scorecard.innings.map((inn) => (
              <div
                key={inn.innings}
                className={`inline-flex items-center gap-2 rounded-lg border px-2.5 py-1 tabular-nums ${
                  inn.innings === scorecard.currentInnings
                    ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
                    : "border-slate-800 bg-slate-900/70 text-slate-400"
                }`}
              >
                <span className="font-bold">{inn.battingTeam.code}</span>
                <span>
                  {inn.runs}/{inn.wickets} ({inn.overs})
                </span>
              </div>
            ))}
          </div>
        )}

        {/* Crease & Bowler Strip */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-2 border-t border-slate-800/80">
          <div className="rounded-xl bg-slate-900/70 border border-slate-800/80 px-3 py-2">
            <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-slate-500 mb-1">
              <span>At the crease</span>
              <span className="tabular-nums text-slate-400">
                P&apos;ship {scorecard.partnership.runs}({scorecard.partnership.balls})
              </span>
            </div>
            <div className="flex flex-col gap-1 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-white truncate flex items-center gap-1">
                  <Flame className="h-3 w-3 text-emerald-400 shrink-0" />
                  {scorecard.striker}*
                </span>
                <span className="tabular-nums text-slate-200 font-semibold">
                  {strikerStat ? `${strikerStat.runs} (${strikerStat.balls})` : "0 (0)"}
                </span>
              </div>
              <div className="flex items-center justify-between text-slate-400">
                <span className="truncate">{scorecard.nonStriker}</span>
                <span className="tabular-nums">
                  {nonStrikerStat ? `${nonStrikerStat.runs} (${nonStrikerStat.balls})` : "0 (0)"}
                </span>
              </div>
            </div>
          </div>

          <div className="rounded-xl bg-slate-900/70 border border-slate-800/80 px-3 py-2 flex flex-col justify-between gap-2">
            <div>
              <div className="text-[10px] uppercase tracking-wider text-slate-500 mb-0.5">Bowling</div>
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-slate-100 truncate">{scorecard.currentBowler}</span>
                <span className="tabular-nums text-slate-300 font-semibold">
                  {bowlerStat
                    ? `${bowlerStat.wickets}/${bowlerStat.runs} (${bowlerStat.overs})`
                    : "0/0 (0.0)"}
                </span>
              </div>
            </div>

            {currentOverGroup && (
              <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5">
                <span className="text-[10px] uppercase tracking-wider text-slate-500 shrink-0">
                  Ov {currentOverGroup.over}:
                </span>
                {currentOverGroup.balls.map((chip, idx) => (
                  <BallChip key={idx} label={chip} size="sm" />
                ))}
                <span className="ml-auto text-[11px] font-semibold text-slate-400 tabular-nums shrink-0">
                  {currentOverGroup.runs}r
                </span>
              </div>
            )}
          </div>
        </div>

        {/* Accessible assertive wicket announcement */}
        {lastBall?.isWicket && (
          <div
            role="alert"
            aria-live="assertive"
            className="flex items-center gap-2 rounded-xl bg-red-500/15 border border-red-500/40 px-3 py-1.5 text-xs font-semibold text-red-200"
          >
            <ShieldAlert className="h-3.5 w-3.5 text-red-400 shrink-0" />
            <span>
              WICKET! {lastBall.dismissedBatter || lastBall.batter} out ({lastBall.wicketType}) off {lastBall.bowler}
            </span>
          </div>
        )}
      </div>
    </section>
  );
}
