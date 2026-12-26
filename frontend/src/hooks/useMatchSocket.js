import { useEffect, useRef, useState } from "react";
import { getWsUrl } from "../api";

export function useMatchSocket(matchId, initialSinceRef, handlers) {
  const [status, setStatus] = useState("connecting");
  const [replayedBadge, setReplayedBadge] = useState(0);
  const handlersRef = useRef(handlers);
  handlersRef.current = handlers;

  useEffect(() => {
    let disposed = false;
    let ws = null;
    let reconnectTimer = null;
    let heartbeatTimer = null;
    let attempt = 0;
    let syncedOnce = false;

    const cleanupTimers = () => {
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
      if (heartbeatTimer !== null) {
        window.clearInterval(heartbeatTimer);
        heartbeatTimer = null;
      }
    };

    const scheduleReconnect = () => {
      if (disposed || reconnectTimer !== null) return;
      const delay = Math.min(8000, 600 * Math.pow(1.6, attempt));
      attempt += 1;
      reconnectTimer = window.setTimeout(() => {
        reconnectTimer = null;
        connect();
      }, delay);
    };

    const connect = () => {
      if (disposed) return;
      if (!navigator.onLine) {
        setStatus("offline");
        return;
      }

      const since = Math.max(0, initialSinceRef.current || 0);
      setStatus(attempt === 0 ? "connecting" : "reconnecting");
      let inReplayPhase = true;

      try {
        ws = new WebSocket(getWsUrl(matchId, since));
      } catch {
        setStatus("reconnecting");
        scheduleReconnect();
        return;
      }

      ws.onopen = () => {
        if (disposed) {
          ws?.close();
          return;
        }
        attempt = 0;
        heartbeatTimer = window.setInterval(() => {
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send("ping");
          }
        }, 20000);
      };

      ws.onmessage = (event) => {
        if (disposed) return;
        try {
          const data = JSON.parse(event.data);
          if (data.type === "pong") return;

          if (data.type === "ball") {
            const seq = Number(data.seq || 0);
            if (seq > initialSinceRef.current) {
              initialSinceRef.current = seq;
            }
            handlersRef.current.onBall(data, inReplayPhase);
            return;
          }

          if (data.type === "sync") {
            inReplayPhase = false;
            syncedOnce = true;
            const lastSeq = Number(data.lastSeq || 0);
            if (lastSeq > initialSinceRef.current) {
              initialSinceRef.current = lastSeq;
            }
            const replayed = Number(data.replayedCount || 0);
            if (replayed > 0 && since > 0) {
              setReplayedBadge(replayed);
              window.setTimeout(() => setReplayedBadge(0), 4500);
            }
            setStatus("live");
            handlersRef.current.onSync({
              lastSeq,
              replayedCount: replayed,
              scorecard: data.scorecard,
              predictionWindow: data.predictionWindow,
              aiProvider: data.aiProvider,
              db: data.db,
              pubsub: data.pubsub,
            });
            return;
          }

          if (data.type === "commentary") {
            handlersRef.current.onCommentary(
              Number(data.seq),
              String(data.commentary || ""),
              String(data.aiSource || "")
            );
            return;
          }

          if (data.type === "chat") {
            handlersRef.current.onChat(data);
            return;
          }

          if (data.type === "leaderboard") {
            handlersRef.current.onLeaderboard(
              data.leaderboard || [],
              data.actualRuns,
              data.over
            );
            return;
          }

          if (data.type === "innings_summary") {
            handlersRef.current.onInningsSummary(data.summary);
            return;
          }

          if (data.type === "cycle_reset") {
            handlersRef.current.onCycleReset(
              data.cycle,
              data.scorecard,
              data.predictionWindow
            );
          }
        } catch {
          // ignore malformed event
        }
      };

      ws.onerror = () => {
        ws?.close();
      };

      ws.onclose = () => {
        cleanupTimers();
        if (disposed) return;
        setStatus(navigator.onLine ? (syncedOnce ? "reconnecting" : "connecting") : "offline");
        scheduleReconnect();
      };
    };

    const onOnline = () => {
      if (disposed) return;
      attempt = 0;
      cleanupTimers();
      ws?.close();
      connect();
    };

    const onOffline = () => {
      if (disposed) return;
      cleanupTimers();
      setStatus("offline");
      ws?.close();
    };

    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    connect();

    return () => {
      disposed = true;
      cleanupTimers();
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
      ws?.close();
    };
  }, [matchId, initialSinceRef]);

  return { status, replayedBadge };
}
