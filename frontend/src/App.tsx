import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Bell,
  BellOff,
  ClipboardList,
  LogOut,
  MessageSquare,
  Radio,
  RefreshCw,
  Sparkles,
  Target,
  User as UserIcon,
  Wifi,
  WifiOff,
} from "lucide-react";
import { api, loadOfflineSnapshot, saveOfflineSnapshot } from "./api";
import { AdminPanel } from "./components/AdminPanel";
import { AskMatchPanel } from "./components/AskMatchPanel";
import { AuthModal } from "./components/AuthModal";
import { BallFeed } from "./components/BallFeed";
import { ChatPanel } from "./components/ChatPanel";
import { PredictionsPanel } from "./components/PredictionsPanel";
import { ScoreboardHero } from "./components/ScoreboardHero";
import { ScorecardPanel } from "./components/ScorecardPanel";
import { useMatchSocket } from "./hooks/useMatchSocket";
import type {
  AIInningsSummary,
  BallEvent,
  ChatMessage,
  LeaderboardEntry,
  MatchItem,
  Prediction,
  PredictionWindow,
  Scorecard,
  User,
} from "./types";

type MobileTab = "live" | "scorecard" | "predict" | "chat" | "ask";

const TOKEN_KEY = "krikbuzz:token";

export default function App() {
  const [matches, setMatches] = useState<MatchItem[]>([]);
  const [matchId, setMatchId] = useState<string>("demo");
  const [scorecard, setScorecard] = useState<Scorecard | null>(null);
  const [predictionWindow, setPredictionWindow] = useState<PredictionWindow | null>(null);
  const [balls, setBalls] = useState<BallEvent[]>([]);
  const [summaries, setSummaries] = useState<AIInningsSummary[]>([]);
  const [leaderboard, setLeaderboard] = useState<LeaderboardEntry[]>([]);
  const [myPredictions, setMyPredictions] = useState<Prediction[]>([]);
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [metaInfo, setMetaInfo] = useState<{ db?: string; pubsub?: string; aiProvider?: string }>({});

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [offlineCachedAt, setOfflineCachedAt] = useState<string | null>(null);
  const [desktopCenterView, setDesktopCenterView] = useState<"feed" | "scorecard">("feed");
  const [mobileTab, setMobileTab] = useState<MobileTab>("live");

  const [token, setToken] = useState<string | null>(() => localStorage.getItem(TOKEN_KEY));
  const [user, setUser] = useState<User | null>(null);
  const [authOpen, setAuthOpen] = useState(false);
  const [simPaused, setSimPaused] = useState(false);
  const [wicketPulse, setWicketPulse] = useState(false);
  const [wicketAlertsEnabled, setWicketAlertsEnabled] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const lastSeqRef = useRef<number>(0);
  const alertsRef = useRef(wicketAlertsEnabled);
  alertsRef.current = wicketAlertsEnabled;

  const activeMatch = useMemo(
    () => matches.find((m) => m.id === matchId) || matches[0] || null,
    [matches, matchId]
  );

  const showToast = useCallback((message: string) => {
    setToast(message);
    window.setTimeout(() => {
      setToast((prev) => (prev === message ? null : prev));
    }, 3800);
  }, []);

  // Validate stored auth token on boot
  useEffect(() => {
    if (!token) {
      setUser(null);
      return;
    }
    api
      .me(token)
      .then((res) => setUser(res.user))
      .catch(() => {
        localStorage.removeItem(TOKEN_KEY);
        setToken(null);
        setUser(null);
      });
  }, [token]);

  // Initial HTTP hydration with offline cache fallback
  const loadMatchData = useCallback(
    async (id: string) => {
      setLoading(true);
      setLoadError(null);
      setOfflineCachedAt(null);
      lastSeqRef.current = 0;

      try {
        const [healthRes, matchesRes, detailRes, lbRes, chatRes] = await Promise.all([
          api.health(),
          api.listMatches(),
          api.getMatch(id),
          api.getLeaderboard(id, token),
          api.getChat(id),
        ]);
        setMetaInfo({
          db: healthRes.db,
          pubsub: healthRes.pubsub,
          aiProvider: healthRes.aiProvider,
        });
        setMatches(matchesRes.matches);
        setScorecard(detailRes.scorecard);
        setPredictionWindow(detailRes.predictionWindow);
        setSummaries(detailRes.scorecard.inningsSummaries || []);
        setLeaderboard(lbRes.leaderboard);
        setMyPredictions(lbRes.myPredictions || []);
        setChatMessages(chatRes.messages);
        setBalls([]);

        // Fetch existing balls via REST? Let WebSocket replay from 0 OR start from recent REST snapshot.
        // We keep lastSeqRef = 0 so WS immediately replays every ball in exact seq order cleanly.
      } catch {
        const cached = loadOfflineSnapshot(id);
        if (cached && cached.scorecard) {
          if (cached.match) setMatches([cached.match]);
          setScorecard(cached.scorecard);
          setBalls(cached.balls || []);
          setLeaderboard(cached.leaderboard || []);
          setOfflineCachedAt(cached.updatedAt);
          setLoadError(null);
        } else {
          setLoadError("Unable to reach Krikbuzz Live server. Check that the backend API is running.");
        }
      } finally {
        setLoading(false);
      }
    },
    [token]
  );

  useEffect(() => {
    void loadMatchData(matchId);
  }, [matchId, loadMatchData]);

  // Persist offline PWA snapshot whenever scorecard updates
  useEffect(() => {
    if (!scorecard || !activeMatch) return;
    saveOfflineSnapshot(matchId, {
      updatedAt: new Date().toISOString(),
      match: activeMatch,
      scorecard,
      balls: balls.slice(-60),
      leaderboard,
    });
  }, [matchId, activeMatch, scorecard, balls, leaderboard]);

  // Fire browser wicket notification (Bonus)
  const triggerWicketNotification = useCallback(
    (ball: BallEvent) => {
      setWicketPulse(true);
      window.setTimeout(() => setWicketPulse(false), 750);
      if (alertsRef.current && "Notification" in window && Notification.permission === "granted") {
        const title = `WICKET! ${ball.battingTeam} ${ball.scoreAfter.runs}/${ball.scoreAfter.wickets}`;
        const body = `${ball.dismissedBatter || ball.batter} out (${ball.wicketType}) off ${ball.bowler} · ${ball.displayOver} ov`;
        try {
          new Notification(title, { body, icon: "/icon.svg", tag: `wicket-${ball.seq}` });
        } catch {
          // Fallback silently on browsers requiring SW-only notifications
        }
      }
    },
    []
  );

  // Real-time WebSocket hub with race-free reconnect replay
  const { status: wsStatus, replayedBadge } = useMatchSocket(matchId, lastSeqRef, {
    onBall: (ball, isReplay) => {
      setBalls((prev) => {
        if (prev.some((b) => b.seq === ball.seq)) return prev;
        const next = [...prev, ball];
        return next.length > 200 ? next.slice(next.length - 200) : next;
      });
      if (ball.scorecard) setScorecard(ball.scorecard);
      if (ball.predictionWindow) setPredictionWindow(ball.predictionWindow);
      if (!isReplay && ball.isWicket) {
        triggerWicketNotification(ball);
      }
    },
    onCommentary: (seq, commentary, aiSource) => {
      setBalls((prev) =>
        prev.map((b) => (b.seq === seq ? { ...b, commentary, aiSource } : b))
      );
    },
    onSync: (payload) => {
      setScorecard(payload.scorecard);
      setPredictionWindow(payload.predictionWindow);
      setSummaries(payload.scorecard.inningsSummaries || []);
      setMetaInfo((prev) => ({
        db: payload.db || prev.db,
        pubsub: payload.pubsub || prev.pubsub,
        aiProvider: payload.aiProvider || prev.aiProvider,
      }));
    },
    onChat: (msg) => {
      setChatMessages((prev) => (prev.some((m) => m.id === msg.id) ? prev : [...prev.slice(-99), msg]));
    },
    onLeaderboard: (entries, actualRuns, over) => {
      setLeaderboard(entries);
      if (token) {
        api
          .getLeaderboard(matchId, token)
          .then((res) => setMyPredictions(res.myPredictions || []))
          .catch(() => undefined);
      }
      if (typeof actualRuns === "number" && typeof over === "number") {
        showToast(`Over ${over} finished (${actualRuns} runs) — leaderboard updated!`);
      }
    },
    onInningsSummary: (summary) => {
      setSummaries((prev) => {
        const filtered = prev.filter(
          (s) => !(s.cycle === summary.cycle && s.innings === summary.innings)
        );
        return [...filtered, summary].sort((a, b) => a.innings - b.innings);
      });
      showToast(`Innings ${summary.innings} AI summary ready!`);
    },
    onCycleReset: (_cycle, nextScorecard, nextPredWindow) => {
      setScorecard(nextScorecard);
      setPredictionWindow(nextPredWindow);
      setSummaries([]);
      showToast("New match cycle started! Live feed continues seamlessly.");
    },
  });

  const handleToggleWicketAlerts = async () => {
    if (!("Notification" in window)) {
      showToast("Browser notifications are not supported on this device.");
      return;
    }
    if (wicketAlertsEnabled) {
      setWicketAlertsEnabled(false);
      showToast("Wicket alerts muted.");
      return;
    }
    const perm = Notification.permission === "granted" ? "granted" : await Notification.requestPermission();
    if (perm === "granted") {
      setWicketAlertsEnabled(true);
      showToast("Wicket alerts enabled!");
    } else {
      showToast("Notification permission denied by browser.");
    }
  };

  const handleAuthenticated = (newToken: string, newUser: User) => {
    localStorage.setItem(TOKEN_KEY, newToken);
    setToken(newToken);
    setUser(newUser);
    showToast(`Signed in as ${newUser.name}`);
  };

  const handleLogout = () => {
    localStorage.removeItem(TOKEN_KEY);
    setToken(null);
    setUser(null);
    setMyPredictions([]);
    showToast("Signed out.");
  };

  const lastBall = useMemo(() => {
    if (balls.length === 0) return null;
    return balls.reduce((best, cur) => (cur.seq > best.seq ? cur : best), balls[0]);
  }, [balls]);

  const currentCycleBalls = useMemo(() => {
    if (!scorecard) return balls;
    return balls.filter((b) => b.cycle === scorecard.cycle);
  }, [balls, scorecard]);

  const statusBadge = {
    live: { label: "LIVE", cls: "bg-emerald-500/15 text-emerald-300 border-emerald-500/35", icon: Wifi },
    connecting: { label: "SYNCING", cls: "bg-sky-500/15 text-sky-300 border-sky-500/35", icon: RefreshCw },
    reconnecting: { label: "RECONNECTING", cls: "bg-amber-500/15 text-amber-300 border-amber-500/35", icon: RefreshCw },
    offline: { label: "OFFLINE", cls: "bg-red-500/15 text-red-300 border-red-500/35", icon: WifiOff },
  }[wsStatus];
  const StatusIcon = statusBadge.icon;

  return (
    <div className="min-h-screen flex flex-col bg-pitch-950 text-slate-100">
      {/* Top Sticky Header */}
      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-pitch-950/90 backdrop-blur-md">
        <div className="mx-auto max-w-[1440px] px-3 sm:px-5 h-14 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 min-w-0">
            <img src="/icon.svg" alt="" className="h-7 w-7 rounded-lg shrink-0" />
            <div className="hidden sm:block leading-tight">
              <div className="text-sm font-black tracking-tight text-white">
                Krikbuzz <span className="text-emerald-400">Live</span>
              </div>
              <div className="text-[10px] text-slate-400">
                Real-Time AI Match Centre
              </div>
            </div>

            {matches.length > 0 && (
              <select
                aria-label="Select match"
                value={matchId}
                onChange={(e) => setMatchId(e.target.value)}
                className="ml-1 rounded-xl border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs font-semibold text-white focus:border-emerald-500 focus:outline-none max-w-[155px] sm:max-w-[210px] truncate"
              >
                {matches.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.shortTitle} ({m.format})
                  </option>
                ))}
              </select>
            )}
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[10px] font-bold tracking-wider ${statusBadge.cls}`}
              aria-live="polite"
            >
              <StatusIcon className={`h-3 w-3 ${wsStatus === "connecting" || wsStatus === "reconnecting" ? "animate-spin" : ""}`} />
              <span className="hidden xs:inline">{statusBadge.label}</span>
              {replayedBadge > 0 && (
                <span className="ml-0.5 text-emerald-200 tabular-nums">+{replayedBadge}</span>
              )}
            </span>

            <button
              type="button"
              onClick={() => void handleToggleWicketAlerts()}
              aria-label={wicketAlertsEnabled ? "Mute wicket notifications" : "Enable wicket notifications"}
              title={wicketAlertsEnabled ? "Wicket alerts ON" : "Enable wicket alerts"}
              className={`inline-flex h-8 w-8 items-center justify-center rounded-xl border transition-colors ${
                wicketAlertsEnabled
                  ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
                  : "border-slate-700 bg-slate-900 text-slate-400 hover:text-white"
              }`}
            >
              {wicketAlertsEnabled ? <Bell className="h-4 w-4" /> : <BellOff className="h-4 w-4" />}
            </button>

            {user ? (
              <div className="flex items-center gap-1.5">
                <div className="hidden md:flex flex-col items-end leading-tight pr-1">
                  <span className="text-xs font-semibold text-white truncate max-w-[120px]">{user.name}</span>
                  <span className="text-[10px] uppercase tracking-wider text-emerald-400">{user.role}</span>
                </div>
                <button
                  type="button"
                  onClick={handleLogout}
                  aria-label="Log out"
                  title="Log out"
                  className="inline-flex h-8 w-8 items-center justify-center rounded-xl border border-slate-700 bg-slate-900 text-slate-300 hover:border-red-400/60 hover:text-red-300"
                >
                  <LogOut className="h-3.5 w-3.5" />
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setAuthOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-3 py-1.5 text-xs font-bold text-slate-950 transition-colors hover:bg-emerald-400"
              >
                <UserIcon className="h-3.5 w-3.5" />
                <span>Sign in</span>
              </button>
            )}
          </div>
        </div>
      </header>

      {/* Offline Cached Scorecard Banner */}
      {offlineCachedAt && (
        <div
          role="status"
          className="bg-amber-500/15 border-b border-amber-500/35 px-4 py-2 text-center text-xs text-amber-200"
        >
          Offline mode — showing cached scorecard from {new Date(offlineCachedAt).toLocaleTimeString()}. Will replay missed balls when back online.
        </div>
      )}

      {/* Toast Notification */}
      {toast && (
        <div
          role="status"
          aria-live="polite"
          className="fixed top-16 left-1/2 -translate-x-1/2 z-40 rounded-full border border-emerald-500/40 bg-pitch-900/95 px-4 py-1.5 text-xs font-semibold text-emerald-200 shadow-lg backdrop-blur"
        >
          {toast}
        </div>
      )}

      {/* Main Content */}
      <main className="flex-1 mx-auto w-full max-w-[1440px] px-3 sm:px-5 pt-4 pb-24 lg:pb-6">
        {loadError ? (
          <div className="mx-auto max-w-md mt-12 rounded-2xl border border-red-500/35 bg-red-500/10 p-6 text-center space-y-3">
            <h1 className="text-base font-bold text-red-200">Connection Error</h1>
            <p className="text-xs text-slate-300">{loadError}</p>
            <button
              type="button"
              onClick={() => void loadMatchData(matchId)}
              className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-4 py-2 text-xs font-bold text-slate-950 hover:bg-emerald-400"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Retry
            </button>
          </div>
        ) : !activeMatch || !scorecard || !predictionWindow ? (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 animate-pulse">
            <div className="lg:col-span-6 h-60 rounded-2xl bg-pitch-900 border border-slate-800" />
            <div className="lg:col-span-3 h-60 rounded-2xl bg-pitch-900 border border-slate-800" />
            <div className="lg:col-span-3 h-60 rounded-2xl bg-pitch-900 border border-slate-800" />
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
            {/* Primary Column (Hero always visible on mobile; feed/scorecard switched by tab) */}
            <div className="lg:col-span-6 flex flex-col gap-4">
              <ScoreboardHero
                match={activeMatch}
                scorecard={scorecard}
                lastBall={lastBall}
                wicketPulse={wicketPulse}
              />

              {user?.role === "admin" && token && (
                <AdminPanel
                  matchId={matchId}
                  token={token}
                  paused={simPaused}
                  onPausedChange={setSimPaused}
                />
              )}

              {/* Desktop View Toggle */}
              <div className="hidden lg:flex items-center gap-1 rounded-xl bg-pitch-900 border border-slate-800 p-1 w-fit" role="tablist">
                <button
                  type="button"
                  role="tab"
                  aria-selected={desktopCenterView === "feed"}
                  onClick={() => setDesktopCenterView("feed")}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                    desktopCenterView === "feed"
                      ? "bg-emerald-500 text-slate-950"
                      : "text-slate-400 hover:text-white"
                  }`}
                >
                  Ball-by-Ball Feed
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={desktopCenterView === "scorecard"}
                  onClick={() => setDesktopCenterView("scorecard")}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                    desktopCenterView === "scorecard"
                      ? "bg-emerald-500 text-slate-950"
                      : "text-slate-400 hover:text-white"
                  }`}
                >
                  Full Scorecard
                </button>
              </div>

              <div className={`${mobileTab === "live" ? "block" : "hidden"} ${desktopCenterView === "feed" ? "lg:block" : "lg:hidden"}`}>
                <BallFeed
                  balls={currentCycleBalls.length > 0 ? currentCycleBalls : balls}
                  summaries={summaries}
                  loading={loading}
                />
              </div>

              <div className={`${mobileTab === "scorecard" ? "block" : "hidden"} ${desktopCenterView === "scorecard" ? "lg:block" : "lg:hidden"}`}>
                <ScorecardPanel scorecard={scorecard} />
              </div>
            </div>

            {/* Middle Column: Predictions & Leaderboard */}
            <div className={`lg:col-span-3 ${mobileTab === "predict" ? "block" : "hidden"} lg:block`}>
              <PredictionsPanel
                matchId={matchId}
                predictionWindow={predictionWindow}
                leaderboard={leaderboard}
                myPredictions={myPredictions}
                user={user}
                token={token}
                onRequireAuth={() => setAuthOpen(true)}
                onPredictionCreated={(pred) => setMyPredictions((prev) => [pred, ...prev])}
              />
            </div>

            {/* Right Column: Fan Chat & Ask the Match */}
            <div className={`lg:col-span-3 flex flex-col gap-4 ${mobileTab === "chat" || mobileTab === "ask" ? "flex" : "hidden"} lg:flex`}>
              <div className={`${mobileTab === "chat" ? "block" : "hidden"} lg:block`}>
                <ChatPanel
                  matchId={matchId}
                  messages={chatMessages}
                  user={user}
                  token={token}
                  onRequireAuth={() => setAuthOpen(true)}
                  onMessageSent={(msg) =>
                    setChatMessages((prev) =>
                      prev.some((m) => m.id === msg.id) ? prev : [...prev.slice(-99), msg]
                    )
                  }
                />
              </div>
              <div className={`${mobileTab === "ask" ? "block" : "hidden"} lg:block`}>
                <AskMatchPanel matchId={matchId} />
              </div>
            </div>
          </div>
        )}
      </main>

      {/* Subtle System Status Footer on Desktop */}
      <footer className="hidden lg:block border-t border-slate-900 bg-pitch-950 py-2.5 text-[11px] text-slate-500">
        <div className="mx-auto max-w-[1440px] px-5 flex items-center justify-between">
          <span>Krikbuzz Live · FastAPI + React + MongoDB/Fallback + WebSockets</span>
          <span className="tabular-nums font-mono">
            db:{metaInfo.db || "…"} · hub:{metaInfo.pubsub || "…"} · ai:{metaInfo.aiProvider || "…"} · seq:{lastSeqRef.current}
          </span>
        </div>
      </footer>

      {/* Mobile Bottom Navigation */}
      <nav
        aria-label="Match centre sections"
        className="lg:hidden fixed bottom-0 inset-x-0 z-30 border-t border-slate-800/90 bg-pitch-950/95 backdrop-blur-md pb-safe"
      >
        <div className="grid grid-cols-5 h-14">
          {(
            [
              { id: "live", label: "Live", icon: Radio },
              { id: "scorecard", label: "Score", icon: ClipboardList },
              { id: "predict", label: "Predict", icon: Target },
              { id: "chat", label: "Chat", icon: MessageSquare },
              { id: "ask", label: "Ask AI", icon: Sparkles },
            ] as const
          ).map((tab) => {
            const Icon = tab.icon;
            const active = mobileTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                aria-selected={active}
                onClick={() => setMobileTab(tab.id)}
                className={`flex flex-col items-center justify-center gap-0.5 text-[10px] font-semibold transition-colors ${
                  active ? "text-emerald-400" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Icon className="h-4 w-4" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>
      </nav>

      <AuthModal
        open={authOpen}
        onClose={() => setAuthOpen(false)}
        onAuthenticated={handleAuthenticated}
      />
    </div>
  );
}
