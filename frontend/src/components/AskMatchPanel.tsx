import { useEffect, useRef, useState } from "react";
import { Mic, MicOff, ShieldCheck, Sparkles, Send } from "lucide-react";
import { api, ApiError } from "../api";
import type { AskResponse } from "../types";

interface AskMatchPanelProps {
  matchId: string;
}

interface QAEntry {
  id: string;
  question: string;
  response: AskResponse;
}

const SUGGESTIONS = [
  "Who is the top scorer?",
  "Who is the best bowler?",
  "What is the run rate?",
  "What happened on the last ball?",
  "What is the weather?",
];

interface SpeechRecognitionInstance {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  start: () => void;
  stop: () => void;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
}

export function AskMatchPanel({ matchId }: AskMatchPanelProps) {
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<QAEntry[]>([]);
  const [listening, setListening] = useState(false);
  const [voiceSupported, setVoiceSupported] = useState(false);
  const recognitionRef = useRef<SpeechRecognitionInstance | null>(null);

  useEffect(() => {
    const w = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionInstance;
      webkitSpeechRecognition?: new () => SpeechRecognitionInstance;
    };
    setVoiceSupported(Boolean(w.SpeechRecognition || w.webkitSpeechRecognition));
    return () => {
      recognitionRef.current?.stop();
    };
  }, []);

  const ask = async (rawQ: string) => {
    const q = rawQ.trim();
    if (!q || loading) return;
    setError(null);
    setLoading(true);
    try {
      const response = await api.askMatch(matchId, q);
      setHistory((prev) => [{ id: `${Date.now()}`, question: q, response }, ...prev.slice(0, 7)]);
      setQuestion("");
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Could not ask the match right now.");
      }
    } finally {
      setLoading(false);
    }
  };

  const toggleVoice = () => {
    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
      return;
    }
    const w = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionInstance;
      webkitSpeechRecognition?: new () => SpeechRecognitionInstance;
    };
    const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!Ctor) return;

    const rec = new Ctor();
    rec.lang = "en-IN";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onresult = (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript;
      if (transcript) {
        setQuestion(transcript);
        void ask(transcript);
      }
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    recognitionRef.current = rec;
    setListening(true);
    rec.start();
  };

  return (
    <section className="rounded-2xl border border-slate-800/90 bg-pitch-900/90 p-4 flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-bold text-white flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-emerald-400" />
          Ask the Match
        </h2>
        <span className="inline-flex items-center gap-1 text-[10px] text-emerald-300 bg-emerald-500/10 border border-emerald-500/25 rounded-full px-2 py-0.5">
          <ShieldCheck className="h-3 w-3" />
          Data-grounded
        </span>
      </div>

      {/* Quick Suggestions */}
      <div className="flex flex-wrap gap-1.5">
        {SUGGESTIONS.map((s) => (
          <button
            key={s}
            type="button"
            disabled={loading}
            onClick={() => void ask(s)}
            className="rounded-full border border-slate-700/80 bg-slate-800/70 px-2.5 py-1 text-[11px] text-slate-300 transition-colors hover:border-emerald-400/60 hover:text-emerald-200 disabled:opacity-50"
          >
            {s}
          </button>
        ))}
      </div>

      {/* Input Row with Voice Button (Bonus!) */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void ask(question);
        }}
        className="flex items-center gap-2"
      >
        <label htmlFor="ask-match-input" className="sr-only">
          Ask a question about this match
        </label>
        <input
          id="ask-match-input"
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask any stat from this match..."
          className="flex-1 min-w-0 rounded-xl border border-slate-700 bg-slate-950/70 px-3 py-2 text-xs text-white placeholder:text-slate-500 focus:border-emerald-500 focus:outline-none focus:ring-1 focus:ring-emerald-500"
        />
        {voiceSupported && (
          <button
            type="button"
            onClick={toggleVoice}
            aria-label={listening ? "Stop voice input" : "Ask by voice"}
            title={listening ? "Listening..." : "Ask by voice"}
            className={`inline-flex h-9 w-9 items-center justify-center rounded-xl border transition-colors shrink-0 ${
              listening
                ? "bg-red-500 border-red-400 text-white animate-pulse"
                : "bg-slate-800 border-slate-700 text-slate-200 hover:border-emerald-400"
            }`}
          >
            {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
          </button>
        )}
        <button
          type="submit"
          disabled={loading || !question.trim()}
          aria-label="Submit question"
          className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-500 text-slate-950 transition-colors hover:bg-emerald-400 disabled:opacity-50 shrink-0"
        >
          <Send className="h-4 w-4" />
        </button>
      </form>

      {error && (
        <p className="text-xs text-red-300" role="alert">
          {error}
        </p>
      )}

      {loading && (
        <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-3 text-xs text-slate-400 animate-pulse">
          Verifying stored match facts...
        </div>
      )}

      {/* Answers */}
      {history.length > 0 && (
        <ul className="space-y-2 max-h-60 overflow-y-auto">
          {history.map((item) => (
            <li
              key={item.id}
              className="rounded-xl border border-slate-800 bg-slate-900/80 p-3 text-xs space-y-1.5"
            >
              <div className="font-semibold text-slate-400">Q: {item.question}</div>
              <div className={`leading-relaxed ${item.response.refused ? "text-amber-200" : "text-slate-100"}`}>
                {item.response.answer}
              </div>
              <div className="flex items-center justify-between text-[10px] text-slate-500 pt-0.5">
                <span>
                  {item.response.refused ? "Guardrail refusal (unrecorded data)" : "Verified against stored balls"}
                </span>
                {item.response.provider && (
                  <span className="font-mono text-slate-400">{item.response.provider}</span>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
