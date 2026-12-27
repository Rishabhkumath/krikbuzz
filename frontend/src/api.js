const API_BASE = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function request(path, options = {}, token = null) {
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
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
      // ignore json parse error
    }
    throw new ApiError(message, res.status);
  }

  return res.json();
}

export const api = {
  health: () => request("/api/health"),

  signup: (payload) =>
    request("/api/auth/signup", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: (payload) =>
    request("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  me: (token) => request("/api/auth/me", {}, token),

  listMatches: () => request("/api/matches"),

  getMatch: (matchId) => request(`/api/matches/${encodeURIComponent(matchId)}`),

  getBallsSince: (matchId, since = 0) =>
    request(`/api/matches/${encodeURIComponent(matchId)}/balls?since=${since}`),

  getLeaderboard: (matchId, token = null) =>
    request(`/api/matches/${encodeURIComponent(matchId)}/leaderboard`, {}, token),

  submitPrediction: (matchId, payload, token) =>
    request(
      `/api/matches/${encodeURIComponent(matchId)}/predictions`,
      { method: "POST", body: JSON.stringify(payload) },
      token
    ),

  getChat: (matchId) => request(`/api/matches/${encodeURIComponent(matchId)}/chat`),

  postChat: (matchId, text, token) =>
    request(
      `/api/matches/${encodeURIComponent(matchId)}/chat`,
      { method: "POST", body: JSON.stringify({ text }) },
      token
    ),

  askMatch: (matchId, question) =>
    request(`/api/matches/${encodeURIComponent(matchId)}/ask`, {
      method: "POST",
      body: JSON.stringify({ question }),
    }),

  simulate: (matchId, payload, token) =>
    request(
      `/api/matches/${encodeURIComponent(matchId)}/simulate`,
      { method: "POST", body: JSON.stringify(payload) },
      token
    ),
};

export function getWsUrl(matchId, since) {
  const configured = (import.meta.env.VITE_WS_URL || "").replace(/\/$/, "");
  const websocketBase = configured || (API_BASE
    ? API_BASE.replace(/^http:/i, "ws:").replace(/^https:/i, "wss:")
    : `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}`);
  return `${websocketBase}/ws?matchId=${encodeURIComponent(matchId)}&since=${since}`;
}

export function saveOfflineSnapshot(matchId, payload) {
  try {
    localStorage.setItem(`krikbuzz:cache:${matchId}`, JSON.stringify(payload));
  } catch {
    // ignore storage quota errors
  }
}

export function loadOfflineSnapshot(matchId) {
  try {
    const raw = localStorage.getItem(`krikbuzz:cache:${matchId}`);
    if (!raw) return null;
    return JSON.parse(raw);
  } catch {
    return null;
  }
}
