interface BallChipProps {
  label: string;
  size?: "sm" | "md";
}

export function BallChip({ label, size = "md" }: BallChipProps) {
  let colorClass = "bg-slate-800 text-slate-200 border-slate-700";

  if (label === "W") {
    colorClass = "bg-red-600 text-white border-red-400/70 shadow-sm shadow-red-500/40";
  } else if (label === "6") {
    colorClass = "bg-amber-500 text-slate-950 border-amber-300/80 shadow-sm shadow-amber-500/35";
  } else if (label === "4") {
    colorClass = "bg-emerald-500 text-slate-950 border-emerald-300/80 shadow-sm shadow-emerald-500/35";
  } else if (label.startsWith("Wd") || label.startsWith("Nb") || label.endsWith("b") || label.endsWith("lb")) {
    colorClass = "bg-indigo-500/25 text-indigo-200 border-indigo-400/40";
  } else if (label === "0") {
    colorClass = "bg-slate-800/80 text-slate-400 border-slate-700/80";
  } else {
    colorClass = "bg-sky-500/20 text-sky-200 border-sky-400/35";
  }

  const sizeClass =
    size === "sm"
      ? "min-w-[1.65rem] h-6 px-1.5 text-[11px]"
      : "min-w-[2.1rem] h-8 px-2 text-xs";

  return (
    <span
      className={`inline-flex items-center justify-center rounded-full border font-bold tabular-nums tracking-tight ${sizeClass} ${colorClass}`}
      aria-label={label === "W" ? "Wicket" : `${label} runs`}
    >
      {label}
    </span>
  );
}
