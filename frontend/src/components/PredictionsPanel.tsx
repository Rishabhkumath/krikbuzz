import { useState } from "react";
import { Award, CheckCircle2, Lock, Target, Trophy } from "lucide-react";
import { api, ApiError } from "../api";
import type { LeaderboardEntry, Prediction, PredictionWindow, User } from "../types";

interface PredictionsPanelProps {
  matchId: string;
  predictionWindow: PredictionWindow;
  leaderboard: LeaderboardEntry[];
  myPredictions: Prediction[];
  user: User | null;
  token: string | null;
  onRequireAuth: () => void;
  onPredictionCreated: (pred: Prediction) => void;
}

const BUCKETS: { value: "0-5" | "6-10" | "11+"; label: string; sub: string }[] = [
  { value: "0-5", label: "0–5", sub: "Tight over" },
  { value: "6-10", label: "6–10", sub: "Balanced" },
  { value: "11+", label: "11+", sub: "Big over" },
];

export function PredictionsPanel({
  matchId,
  predictionWindow,
  leaderboard,
  myPredictions,
  user,
  token,
  onRequireAuth,
  onPredictionCreated,
}: PredictionsPanelProps) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const existingForWindow = myPredictions.find(
    (p) =>
      p.cycle === predictionWindow.cycle &&
      p.innings === predictionWindow.innings &&
      p.over === predictionWindow.over
  );

  const handlePredict = async (bucket: "0-5" | "6-10" | "11+") => {
    setError(null);
    setSuccessMsg(null);
    if (!user || !token) {
      onRequireAuth();
      return;
    }
    setSubmitting(true);
    try {
      const res = await api.submitPrediction(
        matchId,
        {
          innings: predictionWindow.innings,
          over: predictionWindow.over,
          bucket,
        },
        token
      );
      onPredictionCreated(res.prediction);
      setSuccessMsg(`Locked in "${bucket}" for Inn ${predictionWindow.innings}, Over ${predictionWindow.over}!`);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Failed to submit prediction. Please retry.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex flex-col gap-3">
      {/* Prediction Card */}
      <section className="rounded-2xl border border-slate-800/90 bg-pitch-900/90 p-4">
        <div className="flex items-center justify-between gap-2 mb-3">
          <h2 className="text-sm font-bold text-white flex items-center gap-2">
            <Target className="h-4 w-4 text-emerald-400" />
            Predict Runs
          </h2>
          <span className="text-[11px] font-medium text-slate-400">
            10 exact · 3 next
          </span>
        </div>

        <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3 mb-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <div className="text-[11px] uppercase tracking-wider text-slate-500">Upcoming Over</div>
              <div className="text-sm font-bold text-white tabular-nums">
                Innings {predictionWindow.innings} · Over {predictionWindow.over}
              </div>
            </div>
            {predictionWindow.isOpen ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 border border-emerald-500/30 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-300">
                OPEN
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-slate-800 border border-slate-700 px-2.5 py-0.5 text-[11px] font-semibold text-slate-400">
                <Lock className="h-3 w-3" />
                LOCKED
              </span>
            )}
          </div>
        </div>

        {existingForWindow ? (
          <div className="flex items-center gap-2.5 rounded-xl border border-emerald-500/35 bg-emerald-500/10 p-3 text-xs text-emerald-200">
            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
            <span>
              Your pick for Inn {existingForWindow.innings} Ov {existingForWindow.over}:{" "}
              <strong className="text-white">{existingForWindow.bucket} runs</strong>. Results score automatically
              when the over finishes.
            </span>
          </div>
        ) : (
          <div className="grid grid-cols-3 gap-2">
            {BUCKETS.map((b) => (
              <button
                key={b.value}
                type="button"
                disabled={submitting || !predictionWindow.isOpen}
                onClick={() => handlePredict(b.value)}
                className="group flex flex-col items-center justify-center rounded-xl border border-slate-700 bg-slate-800/80 py-3 px-2 transition-all hover:border-emerald-400/70 hover:bg-emerald-500/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400 disabled:opacity-45 disabled:cursor-not-allowed"
              >
                <span className="text-base font-black text-white tabular-nums group-hover:text-emerald-300">
                  {b.label}
                </span>
                <span className="text-[10px] text-slate-400 mt-0.5">{b.sub}</span>
              </button>
            ))}
          </div>
        )}

        {!user && (
          <button
            type="button"
            onClick={onRequireAuth}
            className="mt-2.5 w-full text-center text-[11px] text-emerald-400 hover:text-emerald-300 underline-offset-2 hover:underline"
          >
            Sign in as a fan to lock your prediction & climb the leaderboard
          </button>
        )}

        {successMsg && (
          <p className="mt-2.5 text-xs text-emerald-300" role="status">
            {successMsg}
          </p>
        )}
        {error && (
          <p className="mt-2.5 text-xs text-red-300 rounded-lg bg-red-500/10 border border-red-500/30 px-2.5 py-1.5" role="alert">
            {error}
          </p>
        )}

        {/* My Recent Picks */}
        {myPredictions.length > 0 && (
          <div className="mt-3 pt-3 border-t border-slate-800/80">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-2">
              Your Recent Picks
            </div>
            <ul className="space-y-1.5 max-h-36 overflow-y-auto">
              {myPredictions.slice(0, 6).map((p) => (
                <li
                  key={p.id}
                  className="flex items-center justify-between text-xs rounded-lg bg-slate-900/70 px-2.5 py-1.5 tabular-nums"
                >
                  <span className="text-slate-300">
                    I{p.innings}·Ov{p.over} → <strong className="text-white">{p.bucket}</strong>
                  </span>
                  {p.scored ? (
                    <span
                      className={`font-bold ${
                        p.points === 10
                          ? "text-emerald-400"
                          : p.points === 3
                          ? "text-amber-400"
                          : "text-slate-500"
                      }`}
                    >
                      +{p.points} ({p.actualRuns}r)
                    </span>
                  ) : (
                    <span className="text-[10px] text-sky-400">Pending</span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      {/* Leaderboard Card */}
      <section className="rounded-2xl border border-slate-800/90 bg-pitch-900/90 p-4">
        <div className="flex items-center justify-between gap-2 mb-3">
          <h2 className="text-sm font-bold text-white flex items-center gap-2">
            <Trophy className="h-4 w-4 text-amber-400" />
            Live Leaderboard
          </h2>
          <span className="text-[11px] text-slate-500">{leaderboard.length} fans</span>
        </div>

        {leaderboard.length === 0 ? (
          <div className="py-6 text-center text-xs text-slate-400">
            No predictions yet. Be the first to top the match board!
          </div>
        ) : (
          <ol className="space-y-1.5">
            {leaderboard.slice(0, 10).map((entry) => {
              const isMe = user?.id === entry.userId;
              return (
                <li
                  key={entry.userId}
                  className={`flex items-center justify-between gap-2 rounded-xl px-3 py-2 text-xs border ${
                    isMe
                      ? "bg-emerald-500/10 border-emerald-500/40"
                      : "bg-slate-900/60 border-slate-800/70"
                  }`}
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <span
                      className={`inline-flex h-5 w-5 items-center justify-center rounded-full text-[11px] font-black tabular-nums shrink-0 ${
                        entry.rank === 1
                          ? "bg-amber-400 text-slate-950"
                          : entry.rank === 2
                          ? "bg-slate-300 text-slate-950"
                          : entry.rank === 3
                          ? "bg-amber-700 text-white"
                          : "bg-slate-800 text-slate-300"
                      }`}
                    >
                      {entry.rank}
                    </span>
                    <div className="min-w-0">
                      <div className="font-semibold text-white truncate flex items-center gap-1">
                        {entry.name}
                        {isMe && <span className="text-[10px] text-emerald-400">(you)</span>}
                      </div>
                      <div className="text-[10px] text-slate-500 tabular-nums">
                        {entry.exactHits} exact · {entry.nearHits} close · {entry.totalPredictions} picks
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-1 font-black text-amber-300 tabular-nums shrink-0">
                    <Award className="h-3.5 w-3.5" />
                    {entry.points}
                  </div>
                </li>
              );
            })}
          </ol>
        )}
      </section>
    </div>
  );
}
