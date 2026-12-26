import { useEffect, useRef, useState } from "react";
import { MessageSquare, Send, ShieldAlert } from "lucide-react";
import { api, ApiError } from "../api";
import type { ChatMessage, User } from "../types";

interface ChatPanelProps {
  matchId: string;
  messages: ChatMessage[];
  user: User | null;
  token: string | null;
  onRequireAuth: () => void;
  onMessageSent: (msg: ChatMessage) => void;
}

export function ChatPanel({
  matchId,
  messages,
  user,
  token,
  onRequireAuth,
  onMessageSent,
}: ChatPanelProps) {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<{ status?: number; message: string } | null>(null);
  const listRef = useRef<HTMLUListElement>(null);

  useEffect(() => {
    if (listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [messages.length]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const trimmed = text.trim();
    if (!trimmed) return;
    if (!user || !token) {
      onRequireAuth();
      return;
    }
    setSending(true);
    try {
      const res = await api.postChat(matchId, trimmed, token);
      onMessageSent(res.message);
      setText("");
    } catch (err) {
      if (err instanceof ApiError) {
        setError({ status: err.status, message: err.message });
      } else {
        setError({ message: "Unable to send message right now." });
      }
    } finally {
      setSending(false);
    }
  };

  return (
    <section className="rounded-2xl border border-slate-800/90 bg-pitch-900/90 flex flex-col overflow-hidden h-[360px]">
      <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800/80 shrink-0">
        <h2 className="text-sm font-bold text-white flex items-center gap-2">
          <MessageSquare className="h-4 w-4 text-sky-400" />
          Fan Chat
        </h2>
        <span className="text-[10px] text-slate-400">AI moderated · 5 msg / 10s</span>
      </div>

      <ul ref={listRef} className="flex-1 overflow-y-auto px-3 py-2.5 space-y-2">
        {messages.length === 0 ? (
          <li className="h-full flex items-center justify-center text-xs text-slate-500 text-center px-4">
            Start the banter! Cheer your team respectfully.
          </li>
        ) : (
          messages.map((m) => {
            const isMe = user?.id === m.userId;
            return (
              <li
                key={m.id}
                className={`rounded-xl px-2.5 py-2 text-xs ${
                  isMe
                    ? "bg-emerald-500/15 border border-emerald-500/30 ml-6"
                    : "bg-slate-800/60 border border-slate-700/50 mr-4"
                }`}
              >
                <div className="flex items-center justify-between gap-2 mb-0.5">
                  <span className="font-bold text-slate-200 flex items-center gap-1 truncate">
                    {m.userName}
                    {m.role === "admin" && (
                      <span className="rounded bg-amber-500/20 px-1 py-px text-[9px] font-bold uppercase text-amber-300 border border-amber-500/30">
                        Admin
                      </span>
                    )}
                  </span>
                  <span className="text-[10px] text-slate-500 tabular-nums shrink-0">
                    {new Date(m.createdAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                  </span>
                </div>
                <p className="text-slate-300 break-words leading-snug">{m.text}</p>
              </li>
            );
          })
        )}
      </ul>

      {error && (
        <div
          role="alert"
          className={`mx-3 mb-2 flex items-start gap-2 rounded-lg border px-2.5 py-1.5 text-[11px] ${
            error.status === 422
              ? "border-red-500/40 bg-red-500/15 text-red-200"
              : "border-amber-500/40 bg-amber-500/15 text-amber-200"
          }`}
        >
          <ShieldAlert className="h-3.5 w-3.5 shrink-0 mt-0.5" />
          <span>{error.message}</span>
        </div>
      )}

      <form onSubmit={handleSubmit} className="p-2.5 border-t border-slate-800/80 flex items-center gap-2 shrink-0">
        <label htmlFor="fan-chat-input" className="sr-only">
          Chat message
        </label>
        <input
          id="fan-chat-input"
          type="text"
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={500}
          placeholder={user ? "Say something about the match..." : "Sign in to join fan chat..."}
          className="flex-1 min-w-0 rounded-xl border border-slate-700 bg-slate-950/70 px-3 py-2 text-xs text-white placeholder:text-slate-500 focus:border-emerald-500 focus:outline-none focus:ring-1 focus:ring-emerald-500"
        />
        <button
          type="submit"
          disabled={sending}
          aria-label="Send message"
          className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-500 text-slate-950 transition-colors hover:bg-emerald-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400 disabled:opacity-50 shrink-0"
        >
          <Send className="h-4 w-4" />
        </button>
      </form>
    </section>
  );
}
