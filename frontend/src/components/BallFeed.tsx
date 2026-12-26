import { Sparkles, Radio } from "lucide-react";
import type { AIInningsSummary, BallEvent } from "../types";
import { BallChip } from "./BallChip";

interface BallFeedProps {
  balls: BallEvent[];
  summaries: AIInningsSummary[];
  loading: boolean;
}

export function BallFeed({ balls, summaries, loading }: BallFeedProps) {
  const ordered = [...balls].sort((a, b) => b.seq - a.seq);

  return (
    <div className="flex flex-col gap-3">
      {/* G2: AI Innings Summary Card(s) */}
      {summaries.length > 0 && (
        <div className="flex flex-col gap-2.5">
          {summaries.map((s) => (
            <div
              key={`${s.cycle}-${s.innings}`}
              className="rounded-2xl border border-amber-500/35 bg-gradient-to-br from-amber-500/10 via-pitch-900 to-pitch-900 p-4"
            >
              <div className="flex items-center justify-between gap-2 mb-2">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-amber-300">
                  <Sparkles className="h-3.5 w-3.5" />
                  Innings {s.innings} AI Summary
                </div>
                <span className="text-[10px] text-slate-400 rounded-full border border-slate-700 px-2 py-0.5">
                  {s.provider}
                </span>
              </div>
              <p className="text-sm font-bold text-white mb-2">{s.headline}</p>
              <ul className="space-y-1.5 text-xs text-slate-300">
                {s.highlights.map((h, i) => (
                  <li key={i} className="flex items-start gap-2">
                    <span className="mt-1 h-1.5 w-1.5 rounded-full bg-amber-400 shrink-0" />
                    <span>{h}</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}

      {/* Ball-by-Ball Card */}
      <section className="rounded-2xl border border-slate-800/90 bg-pitch-900/90 overflow-hidden">
        <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800/80">
          <h2 className="text-sm font-bold text-white flex items-center gap-2">
            <Radio className="h-4 w-4 text-emerald-400" />
            Ball-by-Ball Commentary
          </h2>
          <span className="text-[11px] text-slate-400 tabular-nums">
            {ordered.length} {ordered.length === 1 ? "ball" : "balls"}
          </span>
        </div>

        {loading && ordered.length === 0 ? (
          <div className="p-4 space-y-3" aria-busy="true" aria-label="Loading ball feed">
            {[1, 2, 3, 4].map((i) => (
              <div key={i} className="flex gap-3 animate-pulse">
                <div className="h-8 w-8 rounded-full bg-slate-800" />
                <div className="flex-1 space-y-2 py-1">
                  <div className="h-3 w-1/3 rounded bg-slate-800" />
                  <div className="h-3 w-4/5 rounded bg-slate-800/70" />
                </div>
              </div>
            ))}
          </div>
        ) : ordered.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-400">
            No deliveries yet. Live balls will appear here automatically in real time.
          </div>
        ) : (
          <ul className="divide-y divide-slate-800/70 max-h-[540px] overflow-y-auto">
            {ordered.slice(0, 80).map((ball, idx) => (
              <li
                key={`${ball.matchId}-${ball.seq}`}
                className={`px-4 py-3 flex items-start gap-3 transition-colors ${
                  idx === 0 ? "animate-ball-pop bg-emerald-500/[0.04]" : "hover:bg-slate-800/30"
                }`}
              >
                <div className="flex flex-col items-center gap-1 shrink-0 pt-0.5">
                  <BallChip label={ball.shortLabel} />
                  <span className="text-[10px] font-mono text-slate-500 tabular-nums">
                    {ball.displayOver}
                  </span>
                </div>

                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5 mb-1">
                    <div className="text-xs font-semibold text-slate-200 truncate">
                      {ball.bowler} to {ball.batter}
                    </div>
                    <div className="flex items-center gap-1.5 text-[10px] text-slate-400 tabular-nums shrink-0">
                      <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-slate-300">
                        {ball.scoreAfter.runs}/{ball.scoreAfter.wickets}
                      </span>
                      <span className="text-slate-600">#{ball.seq}</span>
                    </div>
                  </div>

                  {ball.commentary ? (
                    <p className="text-xs sm:text-[13px] leading-relaxed text-slate-300">
                      {ball.commentary}
                    </p>
                  ) : (
                    <p className="text-xs italic text-slate-500 flex items-center gap-1.5">
                      <span className="inline-block h-1.5 w-1.5 rounded-full bg-emerald-500/60 animate-pulse" />
                      Generating grounded AI commentary...
                    </p>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
