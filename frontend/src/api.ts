import type {
  AskResponse,
  BallEvent,
  ChatMessage,
  LeaderboardEntry,
  MatchItem,
  Prediction,
  PredictionWindow,
  Scorecard,
  User,
} from "./types";

const API_BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") || "";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data?.detail === "string") {
        message = data.detail;
      } else if (Array.isArray(data?.detail) && data.detail[0]?.msg) {
        message = data.detail[0].msg;
      }
    } catch {
      // ignore json error
    }
    throw new ApiError(message, res.status);
  }

  return (await res.json()) as T;
}

export const api = {
  health: () => request<{ status: string; db?: string; pubsub?: string; aiProvider?: string }>("/api/health"),

  signup: (payload: { email: string; password: string; name: string }) =>
    request<{ token: string; user: User }>("/api/auth/signup", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: (payload: { email: string; password: string }) =>
    request<{ token: string; user: User }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  me: (token: string) => request<{ user: User }>("/api/auth/me", {}, token),

  listMatches: () => request<{ matches: MatchItem[] }>("/api/matches"),

  getMatch: (matchId: string) =>
    request<{ match: MatchItem; scorecard: Scorecard; predictionWindow: PredictionWindow }>(
      `/api/matches/${encodeURIComponent(matchId)}`
    ),

  getBallsSince: (matchId: string, since = 0) =>
    request<{ balls: BallEvent[]; lastSeq: number }>(
      `/api/matches/${encodeURIComponent(matchId)}/balls?since=${since}`
    ),

  getLeaderboard: (matchId: string, token?: string | null) =>
    request<{ leaderboard: LeaderboardEntry[]; myPredictions: Prediction[] }>(
      `/api/matches/${encodeURIComponent(matchId)}/leaderboard`,
      {},
      token
    ),

  submitPrediction: (
    matchId: string,
    payload: { innings: number; over: number; bucket: "0-5" | "6-10" | "11+" },
    token: string
  ) =>
    request<{ prediction: Prediction }>(
      `/api/matches/${encodeURIComponent(matchId)}/predictions`,
      { method: "POST", body: JSON.stringify(payload) },
      token
    ),

  getChat: (matchId: string) =>
    request<{ messages: ChatMessage[] }>(`/api/matches/${encodeURIComponent(matchId)}/chat`),

  postChat: (matchId: string, text: string, token: string) =>
    request<{ message: ChatMessage }>(
      `/api/matches/${encodeURIComponent(matchId)}/chat`,
      { method: "POST", body: JSON.stringify({ text }) },
      token
    ),

  askMatch: (matchId: string, question: string) =>
    request<AskResponse>(`/api/matches/${encodeURIComponent(matchId)}/ask`, {
      method: "POST",
      body: JSON.stringify({ question }),
    }),

  simulate: (
    matchId: string,
    payload: { count?: number; outcome?: string; paused?: boolean; reset_cycle?: boolean },
    token: string
  ) =>
    request<{
      ok: boolean;
      paused: boolean;
      generated: number;
      scoredPredictions: number;
      scorecard: Scorecard;
      predictionWindow: PredictionWindow;
    }>(
      `/api/matches/${encodeURIComponent(matchId)}/simulate`,
      { method: "POST", body: JSON.stringify(payload) },
      token
    ),
};

export function getWsUrl(matchId: string, since: number): string {
  const configured = (import.meta.env.VITE_WS_URL as string | undefined)?.replace(/\/$/, "");
  if (configured) {
    return `${configured}/ws?matchId=${encodeURIComponent(matchId)}&since=${since}`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/ws?matchId=${encodeURIComponent(matchId)}&since=${since}`;
}

export interface OfflineCachePayload {
  updatedAt: string;
  match?: MatchItem;
  scorecard?: Scorecard;
  balls: BallEvent[];
  leaderboard: LeaderboardEntry[];
}

export function saveOfflineSnapshot(matchId: string, payload: OfflineCachePayload): void {
  try {
    localStorage.setItem(`krikbuzz:cache:${matchId}`, JSON.stringify(payload));
  } catch {
    // ignore storage quota errors
  }
}

export function loadOfflineSnapshot(matchId: string): OfflineCachePayload | null {
  try {
    const raw = localStorage.getItem(`krikbuzz:cache:${matchId}`);
    if (!raw) return null;
    return JSON.parse(raw) as OfflineCachePayload;
  } catch {
    return null;
  }
}
