export function fmtInt(n: number | null | undefined): string {
  return n === null || n === undefined ? "—" : n.toLocaleString("en-US");
}

export function fmtDays(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  const d = Math.round(n);
  return `${d.toLocaleString("en-US")} day${d === 1 ? "" : "s"}`;
}

export function fmtPct(n: number | null | undefined): string {
  return n === null || n === undefined ? "—" : `${n.toFixed(0)}%`;
}

export function fmtMoney(n: number | null | undefined): string {
  return n === null || n === undefined
    ? "—"
    : n.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
}

export function fmtDate(s: string | null | undefined): string {
  if (!s) return "—";
  // API dates are YYYY-MM-DD; format without timezone shifts.
  const [y, m, d] = s.split("-").map(Number);
  if (!y || !m || !d) return s;
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}
