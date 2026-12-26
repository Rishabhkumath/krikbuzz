import { useState } from "react";
import type { Scorecard } from "../types";

interface ScorecardPanelProps {
  scorecard: Scorecard;
}

export function ScorecardPanel({ scorecard }: ScorecardPanelProps) {
  const inningsKeys = Object.keys(scorecard.inningsDetails).sort();
  const [selectedInn, setSelectedInn] = useState<string>(String(scorecard.currentInnings));
  const activeKey = scorecard.inningsDetails[selectedInn] ? selectedInn : String(scorecard.currentInnings);
  const inn = scorecard.inningsDetails[activeKey];

  if (!inn) {
    return (
      <div className="rounded-2xl border border-slate-800 bg-pitch-900 p-6 text-center text-sm text-slate-400">
        Scorecard will populate as soon as the first ball is bowled.
      </div>
    );
  }

  return (
    <section className="rounded-2xl border border-slate-800/90 bg-pitch-900/90 overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-slate-800/80">
        <h2 className="text-sm font-bold text-white">Full Scorecard</h2>
        <div className="flex gap-1.5" role="tablist" aria-label="Select innings">
          {inningsKeys.map((k) => {
            const detail = scorecard.inningsDetails[k];
            const active = k === activeKey;
            return (
              <button
                key={k}
                role="tab"
                aria-selected={active}
                onClick={() => setSelectedInn(k)}
                className={`rounded-lg px-2.5 py-1 text-xs font-semibold tabular-nums transition-colors ${
                  active
                    ? "bg-emerald-500 text-slate-950"
                    : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                }`}
              >
                {detail.battingTeam.code} {detail.runs}/{detail.wickets}
              </button>
            );
          })}
        </div>
      </div>

      <div className="p-4 space-y-5">
        {/* Batting Table */}
        <div>
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">
            Batting · {inn.battingTeam.name}
          </h3>
          <div className="overflow-x-auto -mx-1">
            <table className="w-full text-xs text-left min-w-[360px]">
              <thead>
                <tr className="text-slate-500 border-b border-slate-800">
                  <th className="py-1.5 px-1 font-medium">Batter</th>
                  <th className="py-1.5 px-1 font-medium text-right">R</th>
                  <th className="py-1.5 px-1 font-medium text-right">B</th>
                  <th className="py-1.5 px-1 font-medium text-right">4s</th>
                  <th className="py-1.5 px-1 font-medium text-right">6s</th>
                  <th className="py-1.5 px-1 font-medium text-right">SR</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/50">
                {inn.battingStats.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-3 text-center text-slate-500">
                      No batters faced a ball yet.
                    </td>
                  </tr>
                ) : (
                  inn.battingStats.map((b) => (
                    <tr key={b.name} className="hover:bg-slate-800/25">
                      <td className="py-2 px-1">
                        <div className="font-semibold text-slate-100">
                          {b.name}
                          {!b.out && b.name === inn.striker ? "*" : ""}
                        </div>
                        <div className="text-[11px] text-slate-500">{b.dismissal}</div>
                      </td>
                      <td className="py-2 px-1 text-right font-bold text-white tabular-nums">{b.runs}</td>
                      <td className="py-2 px-1 text-right text-slate-300 tabular-nums">{b.balls}</td>
                      <td className="py-2 px-1 text-right text-slate-400 tabular-nums">{b.fours}</td>
                      <td className="py-2 px-1 text-right text-slate-400 tabular-nums">{b.sixes}</td>
                      <td className="py-2 px-1 text-right text-slate-300 tabular-nums">
                        {b.strikeRate.toFixed(1)}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-900/70 px-3 py-2 text-xs text-slate-300 tabular-nums">
            <span>
              Extras: <strong>{inn.extras.total}</strong> (wd {inn.extras.wide}, nb {inn.extras.noball}, b{" "}
              {inn.extras.bye}, lb {inn.extras.legbye})
            </span>
            <span className="font-bold text-white">
              Total: {inn.runs}/{inn.wickets} ({inn.overs} ov, RR {inn.runRate.toFixed(2)})
            </span>
          </div>
        </div>

        {/* Bowling Table */}
        <div>
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">
            Bowling · {inn.bowlingTeam.name}
          </h3>
          <div className="overflow-x-auto -mx-1">
            <table className="w-full text-xs text-left min-w-[340px]">
              <thead>
                <tr className="text-slate-500 border-b border-slate-800">
                  <th className="py-1.5 px-1 font-medium">Bowler</th>
                  <th className="py-1.5 px-1 font-medium text-right">O</th>
                  <th className="py-1.5 px-1 font-medium text-right">R</th>
                  <th className="py-1.5 px-1 font-medium text-right">W</th>
                  <th className="py-1.5 px-1 font-medium text-right">Econ</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/50">
                {inn.bowlingStats.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-3 text-center text-slate-500">
                      No overs bowled yet.
                    </td>
                  </tr>
                ) : (
                  inn.bowlingStats.map((bw) => (
                    <tr key={bw.name} className="hover:bg-slate-800/25">
                      <td className="py-2 px-1 font-semibold text-slate-100">{bw.name}</td>
                      <td className="py-2 px-1 text-right text-slate-300 tabular-nums">{bw.overs}</td>
                      <td className="py-2 px-1 text-right text-slate-300 tabular-nums">{bw.runs}</td>
                      <td className="py-2 px-1 text-right font-bold text-emerald-400 tabular-nums">
                        {bw.wickets}
                      </td>
                      <td className="py-2 px-1 text-right text-slate-300 tabular-nums">
                        {bw.economy.toFixed(2)}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Fall of Wickets */}
        {inn.fallOfWickets.length > 0 && (
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">
              Fall of Wickets
            </h3>
            <div className="flex flex-wrap gap-1.5 text-[11px] tabular-nums">
              {inn.fallOfWickets.map((fow) => (
                <span
                  key={fow.wicket}
                  className="rounded-md border border-red-500/25 bg-red-500/10 px-2 py-1 text-red-200"
                >
                  {fow.wicket}-{fow.runs} ({fow.batter}, {fow.overs})
                </span>
              ))}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
