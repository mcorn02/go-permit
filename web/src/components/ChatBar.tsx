"use client";

import { type FormEvent, useEffect, useRef, useState } from "react";

import { activeFilters, type ChatGroup, type ChatResponse, type Filters, postJSON } from "@/lib/api";
import { chipsFor } from "@/lib/chips";
import { fmtDays, fmtInt, fmtPct } from "@/lib/format";

interface Turn {
  role: "user" | "assistant";
  text: string;
  res?: ChatResponse;
  error?: boolean;
}

interface Props {
  filters: Filters;
  onFilters: (f: Filters) => void;
  onResult: (res: ChatResponse) => void;
}

const EXAMPLES = [
  "Show me ADUs issued in 2025",
  "How long do detached ADUs take in RS zones vs RM zones?",
  "Which areas had the most stalled ADU projects?",
];

/** Plain-English context under a group name: zone type + where, or the community. */
function groupDetail(g: ChatGroup): string {
  const parts: string[] = [];
  if (g.zone_label) parts.push(g.zone_label);
  if (g.top_neighborhoods?.length) parts.push(g.top_neighborhoods.slice(0, 2).join(", "));
  if (g.community && g.community !== g.group) parts.push(g.community);
  return parts.join(" · ");
}

function GroupsTable({ res }: { res: ChatResponse }) {
  if (!res.groups || res.groups.groups.length === 0) return null;
  return (
    <table className="mt-1 w-full text-[11px]">
      <thead className="text-gray-500">
        <tr>
          <th className="text-left font-normal">{res.groups.group_by.replace("_", " ")}</th>
          <th className="text-right font-normal">Projects</th>
          <th className="text-right font-normal">Median</th>
          <th className="text-right font-normal">Stalled</th>
        </tr>
      </thead>
      <tbody>
        {res.groups.groups.slice(0, 6).map((g) => (
          <tr key={String(g.group)} className={g.small_sample ? "text-gray-400" : ""}>
            <td>
              {g.group}
              {groupDetail(g) && <div className="text-[10px] leading-tight text-gray-500">{groupDetail(g)}</div>}
            </td>
            <td className="text-right">{fmtInt(g.n)}</td>
            <td className="text-right">{fmtDays(g.median_days_to_issue)}</td>
            <td className="text-right">
              {fmtInt(g.n_stalled)} ({fmtPct(g.pct_stalled)})
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function ChatBar({ filters, onFilters, onResult }: Props) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(true);
  const endRef = useRef<HTMLDivElement>(null);
  const chips = chipsFor(filters);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [turns, busy]);

  async function send(message: string) {
    const text = message.trim();
    if (!text || busy) return;
    setTurns((t) => [...t, { role: "user", text }]);
    setInput("");
    setBusy(true);
    try {
      const res = await postJSON<ChatResponse>("/chat", { message: text, current_filters: activeFilters(filters) });
      setTurns((t) => [...t, { role: "assistant", text: res.answer, res }]);
      if (res.filter_spec) onResult(res);
    } catch {
      setTurns((t) => [...t, { role: "assistant", text: "Couldn't reach the API. Is it running?", error: true }]);
    } finally {
      setBusy(false);
    }
  }

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    send(input);
  };

  return (
    <section
      aria-label="Ask about permits"
      className="absolute right-3 bottom-9 flex max-h-[60%] w-[26rem] flex-col rounded-lg bg-white text-sm shadow-lg"
    >
      <header className="flex items-center justify-between border-b border-gray-200 px-3 py-2">
        <h2 className="font-semibold">Ask about permits</h2>
        <button type="button" className="text-xs text-gray-500 hover:text-gray-800" onClick={() => setOpen(!open)}>
          {open ? "Hide" : "Show"}
        </button>
      </header>

      {open && (
        <div className="min-h-0 flex-1 space-y-2 overflow-y-auto px-3 py-2">
          {turns.length === 0 && (
            <div className="space-y-1 text-xs text-gray-500">
              <p>Ask in plain English. Answers use only the City data on this map.</p>
              {EXAMPLES.map((ex) => (
                <button
                  key={ex}
                  type="button"
                  className="block text-left text-gray-700 underline decoration-gray-300 hover:decoration-gray-700"
                  onClick={() => send(ex)}
                >
                  {ex}
                </button>
              ))}
            </div>
          )}
          {turns.map((t, i) =>
            t.role === "user" ? (
              <div key={i} className="ml-8 rounded-lg bg-gray-800 px-2.5 py-1.5 text-white">
                {t.text}
              </div>
            ) : (
              <div key={i} className={`mr-4 rounded-lg px-2.5 py-1.5 ${t.error ? "bg-red-50 text-red-800" : "bg-gray-100"}`}>
                <p className="leading-snug">{t.text}</p>
                {t.res && <GroupsTable res={t.res} />}
                {t.res?.model_used && (
                  <p className="mt-1 text-[10px] text-gray-400">
                    {t.res.model_used}
                    {t.res.fallback_used ? " (fallback)" : ""} · {(t.res.latency_ms / 1000).toFixed(1)}s
                  </p>
                )}
              </div>
            ),
          )}
          {busy && <div className="text-xs text-gray-500">Thinking…</div>}
          <div ref={endRef} />
        </div>
      )}

      {chips.length > 0 && (
        <div className="border-t border-gray-200 px-3 py-1.5">
          <div className="mb-1 text-[10px] font-semibold tracking-wide text-gray-500 uppercase">Filters applied</div>
          <div className="flex flex-wrap gap-1">
            {chips.map((c) => (
              <button
                key={c.id}
                type="button"
                onClick={() => onFilters(c.remove(filters))}
                className="flex items-center gap-1 rounded-full border border-gray-300 bg-white px-2 py-0.5 text-xs hover:border-gray-600"
                aria-label={`Remove filter ${c.label}`}
              >
                {c.label} <span className="text-gray-400">×</span>
              </button>
            ))}
          </div>
        </div>
      )}

      <form onSubmit={onSubmit} className="flex gap-2 border-t border-gray-200 p-2">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="e.g. ADUs issued in 2025 in North Park"
          aria-label="Your question"
          className="min-w-0 flex-1 rounded border border-gray-300 px-2 py-1"
          maxLength={1000}
        />
        <button
          type="submit"
          disabled={busy || !input.trim()}
          className="rounded bg-gray-800 px-3 py-1 text-white disabled:opacity-40"
        >
          Ask
        </button>
      </form>
    </section>
  );
}
