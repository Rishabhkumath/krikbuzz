import { useState } from "react";
import { Pause, Play, RotateCcw, SlidersHorizontal } from "lucide-react";
import { api, ApiError } from "../api";

interface AdminPanelProps {
  matchId: string;
  token: string;
  paused: boolean;
  onPausedChange: (paused: boolean) => void;
}

export function AdminPanel({ matchId, token, paused, onPausedChange }: AdminPanelProps) {
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const run = async (payload: { count?: number; outcome?: string; paused?: boolean; reset_cycle?: boolean }, label: string) => {
    setBusy(true);
    setFeedback(null);
    try {
      const res = await api.simulate(matchId, payload, token);
      onPausedChange(res.paused);
      setFeedback(`${label} OK (${res.generated} ball${res.generated === 1 ? "" : "s"})`);
    } catch (err) {
      setFeedback(err instanceof ApiError ? err.message : "Action failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="rounded-2xl border border-amber-500/35 bg-amber-500/[0.06] p-3.5 space-y-2.5">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xs font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1.5">
          <SlidersHorizontal className="h-3.5 w-3.5" />
          Admin Simulator Controls
        </h2>
        <button
          type="button"
          disabled={busy}
          onClick={() => void run({ paused: !paused, count: 1 }, paused ? "Resumed" : "Paused")}
          className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/15 px-2.5 py-1 text-[11px] font-semibold text-amber-200 hover:bg-amber-500/25"
        >
          {paused ? <Play className="h-3 w-3" /> : <Pause className="h-3 w-3" />}
          {paused ? "Resume Auto" : "Pause Auto"}
        </button>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {[
          { label: "Next Ball", payload: { count: 1, outcome: "auto" } },
          { label: "Over (6)", payload: { count: 6, outcome: "auto" } },
          { label: "Four (4)", payload: { count: 1, outcome: "4" } },
          { label: "Six (6)", payload: { count: 1, outcome: "6" } },
          { label: "Wicket (W)", payload: { count: 1, outcome: "wicket" } },
          { label: "Wide", payload: { count: 1, outcome: "wide" } },
        ].map((btn) => (
          <button
            key={btn.label}
            type="button"
            disabled={busy}
            onClick={() => void run(btn.payload, btn.label)}
            className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-[11px] font-semibold text-slate-200 hover:border-amber-400/60 hover:text-amber-200 disabled:opacity-50"
          >
            {btn.label}
          </button>
        ))}
        <button
          type="button"
          disabled={busy}
          onClick={() => void run({ reset_cycle: true }, "New Cycle")}
          className="inline-flex items-center gap-1 rounded-lg border border-red-500/35 bg-red-500/10 px-2.5 py-1 text-[11px] font-semibold text-red-200 hover:bg-red-500/20 disabled:opacity-50"
        >
          <RotateCcw className="h-3 w-3" />
          New Cycle
        </button>
      </div>

      {feedback && (
        <p className="text-[11px] text-amber-200/90 tabular-nums" role="status">
          {feedback}
        </p>
      )}
    </section>
  );
}
