import type {
  Candle, CompanyData, IndexData, OhlcRaw, OptionContract, OptionFlowRow, OptionRecord, Performance, RankRow, RanksRaw, Signal,
} from "@/types/market";
import { compactMoney, has, percent, shortDate } from "./format";

const cache = new Map<string, Promise<unknown>>();

function getJson<T>(url: string): Promise<T> {
  let pending = cache.get(url) as Promise<T> | undefined;
  if (!pending) {
    pending = fetch(url).then((response) => {
      if (!response.ok) throw new Error(`${url}: ${response.status}`);
      return response.json() as Promise<T>;
    });
    pending.catch(() => cache.delete(url));
    cache.set(url, pending);
  }
  return pending;
}

export const loadIndex = () => getJson<IndexData>("/stock-data/index.json");
export const loadRanks = () => getJson<RanksRaw>("/stock-data/ranks.json").then(parseRanks);
export const loadPerformance = () => getJson<Performance>("/stock-data/performance.json");
export const loadCompany = (ticker: string) => getJson<CompanyData>(`/stock-data/${encodeURIComponent(ticker)}.json`);
export const loadBars = (ticker: string) => getJson<OhlcRaw>(`/stock-data/ohlc/${encodeURIComponent(ticker)}.json`).then(decodeBars);

export async function loadOptionRecord(ticker: string): Promise<OptionRecord | null> {
  const key = ticker[0]?.toUpperCase() ?? "0";
  try {
    const bundle = await getJson<Record<string, OptionRecord>>(`/stock-data/options/${encodeURIComponent(key)}.json`);
    return bundle[ticker] ?? null;
  } catch {
    return null;
  }
}

/** Daily bars: dates are the first day, then the days from one bar to the next. */
export function decodeBars(raw: OhlcRaw): Candle[] {
  if (!raw || !raw.d0 || !Array.isArray(raw.d)) return [];
  let ms = Date.parse(`${raw.d0}T00:00:00Z`);
  if (!Number.isFinite(ms)) return [];
  const out: Candle[] = [];
  for (let i = 0; i < raw.d.length; i += 1) {
    ms += raw.d[i] * 864e5;
    const close = raw.c?.[i];
    if (!has(close)) continue;
    out.push({
      time: new Date(ms).toISOString().slice(0, 10),
      open: raw.o?.[i] ?? close,
      high: raw.h?.[i] ?? close,
      low: raw.l?.[i] ?? close,
      close,
      volume: raw.v?.[i] ?? 0,
      traded: raw.u?.[i],
    });
  }
  return out;
}

export function parseRanks(raw: RanksRaw): { at: string | null; cols: string[]; rows: RankRow[] } {
  if (!raw || !Array.isArray(raw.cols) || !Array.isArray(raw.rows)) return { at: null, cols: [], rows: [] };
  return {
    at: raw.at ?? null,
    cols: raw.cols,
    rows: raw.rows.map((row) => Object.fromEntries(raw.cols.map((col, index) => [col, row[index] ?? null])) as RankRow),
  };
}

export function optionContracts(symbol: string, record: OptionRecord | null): OptionContract[] {
  if (!record || !record.s || !Array.isArray(record.e)) return [];
  const asOf = record.at ? Date.parse(`${record.at}T00:00:00Z`) : null;
  const out: OptionContract[] = [];
  record.e.forEach((expiry, expiryIndex) => {
    const expiryTime = Date.parse(`${expiry.d}T00:00:00Z`);
    const dte = asOf != null && Number.isFinite(expiryTime) ? Math.max(0, Math.round((expiryTime - asOf) / 864e5)) : null;
    (["C", "P"] as const).forEach((right) => {
      const rows = (right === "C" ? expiry.c : expiry.p) || [];
      rows.forEach((row, rowIndex) => {
        if (!Array.isArray(row) || row.length < 7) return;
        const [strike, bid, ask, last, volume, openInterest, iv] = row as number[];
        if (!has(strike) || strike <= 0) return;
        const vol = has(volume) ? Math.max(0, Math.round(volume)) : 0;
        const oi = has(openInterest) ? Math.max(0, Math.round(openInterest)) : 0;
        if (vol <= 0 && oi <= 0) return;
        const price = has(bid) && has(ask) && bid > 0 && ask > 0 ? (bid + ask) / 2 : has(last) && last > 0 ? last : null;
        const premium = price != null && vol > 0 ? price * vol * 100 : null;
        out.push({
          id: `${symbol}-${expiry.d}-${right}-${strike}-${expiryIndex}-${rowIndex}`,
          symbol, expiry: expiry.d, right, strike,
          bid: has(bid) && bid > 0 ? bid : null,
          ask: has(ask) && ask > 0 ? ask : null,
          last: has(last) && last > 0 ? last : null,
          price,
          iv: has(iv) && iv > 0 ? iv : null,
          volume: vol,
          openInterest: oi,
          premium,
          spot: record.s ?? null,
          dte,
          volumeOi: oi > 0 ? vol / oi : null,
        });
      });
    });
  });
  return out;
}

export interface FlowContract {
  id: string;
  symbol: string;
  expiry: string;
  right: "C" | "P";
  strike: number;
  price: number;
  iv: number | null;
  volume: number;
  openInterest: number;
  premium: number;
  spot: number;
  dte: number | null;
  volumeOi: number | null;
}

export function flowContracts(rows: OptionFlowRow[]): FlowContract[] {
  return (rows || []).map((row, index) => {
    const [symbol, expiry, right, strike, price, iv, volume, openInterest, premium, spot, dte, volumeOi] = row;
    return {
      id: `flow-${symbol}-${expiry}-${right}-${strike}-${index}`,
      symbol, expiry, right, strike, price, iv, volume, openInterest, premium, spot, dte, volumeOi,
    };
  });
}

export function resolveTicker(index: IndexData | null, input: string): string | null {
  if (!index?.list) return null;
  const wanted = input.trim().toUpperCase();
  if (!wanted) return null;
  const alias = index.alias?.[wanted] ?? wanted;
  const exact = index.list.find((row) => row[0] === alias || row[0] === wanted);
  if (exact) return exact[0];
  const squashed = alias.replace(/[^A-Z0-9]/g, "");
  const loose = index.list.find((row) => row[0].replace(/[^A-Z0-9]/g, "") === squashed);
  return loose ? loose[0] : null;
}

export function searchCompanies(index: IndexData | null, query: string, limit = 12): Array<[string, string, string, number]> {
  if (!index?.list) return [];
  const wanted = query.trim().toUpperCase();
  if (!wanted) return [];
  const starts: Array<[string, string, string, number]> = [];
  const contains: Array<[string, string, string, number]> = [];
  for (const row of index.list) {
    if (row[0].startsWith(wanted)) starts.push(row);
    else if (row[0].includes(wanted) || row[1].toUpperCase().includes(wanted)) contains.push(row);
    if (starts.length >= limit) break;
  }
  return [...starts, ...contains].slice(0, limit);
}

export function companySector(company: CompanyData | null, ranks: Map<string, RankRow>, ticker: string) {
  return company?.sector || (ranks.get(ticker)?.sector as string | undefined) || "";
}

export function sparklineFromCompany(company: CompanyData | null, points = 40): number[] {
  const values = company?.px?.v;
  if (!Array.isArray(values) || !values.length) return [];
  return values.slice(-points).filter(has);
}

export function returnOver(series: number[] | null | undefined, from: number): number | null {
  if (!Array.isArray(series) || !series.length) return null;
  const start = series[from];
  const end = series[series.length - 1];
  if (!has(start) || !has(end) || start === 0) return null;
  return end / start - 1;
}

export function buildSignals(index: IndexData | null): Signal[] {
  if (!index) return [];
  const signals: Signal[] = [];
  const names = new Map((index.list || []).map((row) => [row[0], row[1]]));

  (index.notable || []).slice(0, 24).forEach((row, i) => {
    const [date, ticker, form, items] = row;
    const what = (items || []).join(", ") || "filing";
    const label = form === "13D" ? "Activist stake reported" : form === "13G" ? "Large holder reported" : form === "NT" ? "Late report filed" : form === "TO" ? "Tender offer" : `${form} filing`;
    signals.push({
      id: `filing-${i}-${ticker}`,
      kind: "filing", symbol: ticker, date,
      title: label,
      detail: `${names.get(ticker) || ticker}: ${what}`,
      tone: "neutral",
    });
  });

  (index.insiders || []).slice(0, 12).forEach((row, i) => {
    const [ticker, count, dollars, date, many] = row;
    signals.push({
      id: `insider-${i}-${ticker}`,
      kind: "insider", symbol: ticker, date,
      title: "Insider buying",
      detail: `${names.get(ticker) || ticker}: ${count} insider${count === 1 ? "" : "s"} bought ${compactMoney(dollars)}${many ? " (cluster of buyers)" : ""}`,
      tone: "bullish",
    });
  });

  (index.shorted || []).slice(0, 12).forEach((row, i) => {
    const [ticker, share, days] = row;
    signals.push({
      id: `short-${i}-${ticker}`,
      kind: "short", symbol: ticker, date: index.prices || "",
      title: "High short interest",
      detail: `${names.get(ticker) || ticker}: ${percent(share)} of shares sold short, ${has(days) ? days.toFixed(1) : "–"} days to buy back`,
      tone: "bearish",
    });
  });

  (index.flow?.unusual || []).slice(0, 16).forEach((row, i) => {
    const [ticker, expiry, right, strike, , , volume, oi, premium, , , ratio] = row;
    signals.push({
      id: `option-${i}-${ticker}`,
      kind: "options", symbol: ticker, date: index.flow?.at || "",
      title: "Unusual options activity",
      detail: `${ticker} ${shortDate(expiry)} $${strike}${right}: ${volume.toLocaleString("en-US")} contracts traded, ${compactMoney(premium)} estimated premium${has(ratio) ? `, ${ratio.toFixed(1)}× open interest` : ""} (open interest ${oi.toLocaleString("en-US")})`,
      tone: "neutral",
    });
  });

  (index.dark || []).slice(0, 12).forEach((row, i) => {
    const [ticker, r20] = row;
    signals.push({
      id: `dark-${i}-${ticker}`,
      kind: "off-exchange", symbol: ticker, date: index.prices || "",
      title: "Heavy off-exchange trading",
      detail: `${names.get(ticker) || ticker}: ${percent(r20)} of trading reported off-exchange over the last 20 days`,
      tone: "neutral",
    });
  });

  return signals.sort((a, b) => (b.date || "").localeCompare(a.date || ""));
}
