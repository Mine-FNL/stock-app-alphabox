import { useEffect, useState } from "react";
import { loadBars, loadCompany, loadOptionRecord } from "@/lib/data";
import type { Candle, CompanyData, OptionRecord } from "@/types/market";

export function useCompany(ticker: string | null) {
  const [state, setState] = useState<{ ticker: string; company: CompanyData | null; error: string | null } | null>(null);
  useEffect(() => {
    if (!ticker) return;
    let alive = true;
    loadCompany(ticker)
      .then((company) => { if (alive) setState({ ticker, company, error: null }); })
      .catch(() => { if (alive) setState({ ticker, company: null, error: "No company data on file." }); });
    return () => { alive = false; };
  }, [ticker]);
  const current = ticker && state?.ticker === ticker ? state : null;
  return { company: current?.company ?? null, loading: Boolean(ticker) && !current, error: current?.error ?? null };
}

export function useCompanies(symbols: string[]) {
  const key = symbols.join(",");
  const [state, setState] = useState<{ key: string; companies: Record<string, CompanyData | null> }>({ key: "", companies: {} });
  useEffect(() => {
    if (!key) return;
    const list = key.split(",");
    let alive = true;
    Promise.all(list.map((symbol) => loadCompany(symbol).catch(() => null)))
      .then((results) => {
        if (!alive) return;
        const companies: Record<string, CompanyData | null> = {};
        list.forEach((symbol, index) => { companies[symbol] = results[index]; });
        setState({ key, companies });
      });
    return () => { alive = false; };
  }, [key]);
  const current = state.key === key;
  return { companies: current ? state.companies : {}, loading: Boolean(key) && !current };
}

export function useBars(ticker: string | null) {
  const [state, setState] = useState<{ ticker: string; candles: Candle[]; error: string | null } | null>(null);
  useEffect(() => {
    if (!ticker) return;
    let alive = true;
    loadBars(ticker)
      .then((candles) => { if (alive) setState({ ticker, candles, error: null }); })
      .catch(() => { if (alive) setState({ ticker, candles: [], error: "No price history on file for this company." }); });
    return () => { alive = false; };
  }, [ticker]);
  const current = ticker && state?.ticker === ticker ? state : null;
  return { candles: current?.candles ?? [], loading: Boolean(ticker) && !current, error: current?.error ?? null };
}

export function useOptionRecord(ticker: string | null) {
  const [state, setState] = useState<{ ticker: string; record: OptionRecord | null } | null>(null);
  useEffect(() => {
    if (!ticker) return;
    let alive = true;
    loadOptionRecord(ticker).then((record) => { if (alive) setState({ ticker, record }); });
    return () => { alive = false; };
  }, [ticker]);
  const current = ticker && state?.ticker === ticker ? state : null;
  return { record: current?.record ?? null, loading: Boolean(ticker) && !current };
}
