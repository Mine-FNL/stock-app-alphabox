export const has = (value: number | null | undefined): value is number =>
  value != null && Number.isFinite(value);

export const number = (value: number | null | undefined, digits = 2) =>
  has(value) ? value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits }) : "–";

export const percent = (value: number | null | undefined, digits = 1) =>
  has(value) ? `${(value * 100).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}%` : "–";

export const signedPercent = (value: number | null | undefined, digits = 1) =>
  has(value) ? `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value * 100).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}%` : "–";

export const points = (value: number | null | undefined, digits = 1) =>
  has(value) ? `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value * 100).toFixed(digits)} pts` : "–";

export const multiple = (value: number | null | undefined, digits = 1) =>
  has(value) ? `${value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}×` : "–";

export const money = (value: number | null | undefined, digits = 2) =>
  has(value) ? new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value) : "–";

export const compact = (value: number | null | undefined, digits = 1) =>
  has(value) ? new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: digits }).format(value) : "–";

export const compactMoney = (value: number | null | undefined) => {
  if (!has(value)) return "–";
  const absolute = Math.abs(value);
  const sign = value < 0 ? "−" : "";
  if (absolute >= 1_000_000_000_000) return `${sign}$${(absolute / 1_000_000_000_000).toFixed(2)}T`;
  if (absolute >= 1_000_000_000) return `${sign}$${(absolute / 1_000_000_000).toFixed(2)}B`;
  if (absolute >= 1_000_000) return `${sign}$${(absolute / 1_000_000).toFixed(2)}M`;
  if (absolute >= 1_000) return `${sign}$${(absolute / 1_000).toFixed(1)}K`;
  return `${sign}$${absolute.toFixed(0)}`;
};

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export const dateLabel = (iso: string | null | undefined) => {
  if (!iso) return "–";
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!match) return iso;
  return `${Number(match[3])} ${MONTHS[Number(match[2]) - 1]} ${match[1]}`;
};

export const shortDate = (iso: string | null | undefined) => {
  if (!iso) return "–";
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!match) return iso;
  return `${Number(match[3])} ${MONTHS[Number(match[2]) - 1]}`;
};

export const signed = (value: number | null | undefined, digits = 2) =>
  has(value) ? `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value).toFixed(digits)}` : "–";

export const toneClass = (value: number | null | undefined) =>
  !has(value) || Math.abs(value) < 1e-6 ? "text-muted-foreground" : value > 0 ? "text-market-up" : "text-market-down";

export const median = (values: Array<number | null | undefined>) => {
  const clean = values.filter(has).sort((a, b) => a - b);
  if (!clean.length) return null;
  const middle = Math.floor(clean.length / 2);
  return clean.length % 2 ? clean[middle] : (clean[middle - 1] + clean[middle]) / 2;
};

export const average = (values: Array<number | null | undefined>) => {
  const clean = values.filter(has);
  return clean.length ? clean.reduce((sum, value) => sum + value, 0) / clean.length : null;
};

export function downloadCsv(filename: string, rows: Array<Record<string, unknown>>) {
  if (!rows.length) return false;
  const headers = Array.from(new Set(rows.flatMap((row) => Object.keys(row))));
  const escape = (value: unknown) => {
    const text = value == null ? "" : typeof value === "object" ? JSON.stringify(value) : String(value);
    return `"${text.replaceAll('"', '""')}"`;
  };
  const csv = [headers.map(escape).join(","), ...rows.map((row) => headers.map((header) => escape(row[header])).join(","))].join("\n");
  const blob = new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
  return true;
}

export function downloadJson(filename: string, data: unknown) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
