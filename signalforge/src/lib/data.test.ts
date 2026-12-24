import { describe, expect, it } from "vitest";
import {
  buildSignals, decodeBars, flowContracts, optionContracts, parseRanks, resolveTicker, returnOver, searchCompanies, sparklineFromCompany,
} from "./data";
import type { CompanyData, IndexData, OptionRecord, OhlcRaw } from "@/types/market";

const index: IndexData = {
  prices: "2026-12-22",
  alias: { "BRK.B": "BRK-B" },
  list: [
    ["NVDA", "NVIDIA CORP", "Semiconductors", 3_200_000_000_000],
    ["NVDL", "GRANITESHARES 2X LONG NVDA", "Trading", 5_000_000_000],
    ["AAPL", "APPLE INC", "Consumer Electronics", 4_000_000_000_000],
    ["BRK-B", "BERKSHIRE HATHAWAY INC", "Insurance", 1_000_000_000_000],
  ],
  notable: [["2026-12-11", "AAPL", "8-K", ["Signed a major agreement"], "https://www.sec.gov/x"]],
  insiders: [["NVDA", 2, 625_000_000, "2026-12-18", true]],
  shorted: [["AAPL", 0.042, 2.5, 0.01]],
  flow: {
    at: "2026-12-22",
    n: 1,
    stocks: [["NVDA", 1_000_000, 500_000, 1000, 800, 0.8, 5000, 4000]],
    contracts: [["NVDA", "2026-12-26", "C", 150, 2.5, 0.45, 1000, 500, 250_000, 140, 4, 2]],
    unusual: [["NVDA", "2026-12-26", "C", 150, 2.5, 0.45, 1000, 500, 250_000, 140, 4, 2]],
  },
  dark: [["NVDA", 0.42, 0.4, 0.02, 0.18]],
  dark_market: { r20: 0.35 },
};

describe("decodeBars", () => {
  it("turns day gaps into ordered dates with prices and volume", () => {
    const raw: OhlcRaw = { d0: "2026-01-02", d: [0, 1, 3], o: [10, 11, 12], h: [11, 12, 13], l: [9, 10, 11], c: [10.5, 11.5, 12.5], v: [100, 200, 300], u: [10.5, 11.5, 12.5] };
    const bars = decodeBars(raw);
    expect(bars.map((bar) => bar.time)).toEqual(["2026-01-02", "2026-01-03", "2026-01-06"]);
    expect(bars[2]).toMatchObject({ open: 12, high: 13, low: 11, close: 12.5, volume: 300 });
  });

  it("returns an empty list when the raw bars are missing or malformed", () => {
    expect(decodeBars(null as unknown as OhlcRaw)).toEqual([]);
    expect(decodeBars({ d0: "not-a-date", d: [0], o: [], h: [], l: [], c: [], v: [], u: [] })).toEqual([]);
  });
});

describe("parseRanks", () => {
  it("names every column and keeps nulls as null", () => {
    const parsed = parseRanks({ at: "2026-12-22", cols: ["t", "name", "cap", "y1"], rows: [["NVDA", "NVIDIA CORP", 3.2e12, null]] });
    expect(parsed.at).toBe("2026-12-22");
    expect(parsed.rows).toEqual([{ t: "NVDA", name: "NVIDIA CORP", cap: 3.2e12, y1: null }]);
  });

  it("handles an empty or malformed file", () => {
    expect(parseRanks({ cols: [], rows: [] })).toEqual({ at: null, cols: [], rows: [] });
    expect(parseRanks(null as never)).toEqual({ at: null, cols: [], rows: [] });
  });
});

describe("optionContracts", () => {
  const record: OptionRecord = {
    at: "2026-12-22",
    s: 140,
    e: [{
      d: "2026-12-26",
      c: [[150, 2.4, 2.6, 2.5, 100, 50, 0.5], [155, 0, 0, 0, 0, 0, 0]],
      p: [[135, 0, 0, 1.1, 20, 10, 0.4]],
    }],
  };

  it("computes midpoint price, estimated premium, days to expiry and volume against open interest", () => {
    const contracts = optionContracts("NVDA", record);
    expect(contracts).toHaveLength(2);
    const call = contracts.find((item) => item.right === "C")!;
    expect(call.price).toBe(2.5);
    expect(call.premium).toBe(2.5 * 100 * 100);
    expect(call.dte).toBe(4);
    expect(call.volumeOi).toBe(2);
    const put = contracts.find((item) => item.right === "P")!;
    expect(put.price).toBe(1.1);
    expect(put.volumeOi).toBe(2);
  });

  it("skips contracts with neither volume nor open interest and handles missing chains", () => {
    expect(optionContracts("NVDA", null)).toEqual([]);
    expect(optionContracts("NVDA", { at: "2026-12-22", s: 140, e: [{ d: "2026-12-26", c: [[100, 0, 0, 0, 0, 0, 0]], p: [] }] })).toEqual([]);
  });
});

describe("flowContracts", () => {
  it("maps market-wide option rows into named fields", () => {
    const rows = flowContracts(index.flow!.unusual);
    expect(rows[0]).toMatchObject({ symbol: "NVDA", right: "C", strike: 150, volume: 1000, openInterest: 500, premium: 250_000, volumeOi: 2 });
  });
});

describe("ticker lookup and search", () => {
  it("resolves exact tickers, aliases and squashed forms", () => {
    expect(resolveTicker(index, "nvda")).toBe("NVDA");
    expect(resolveTicker(index, "BRK.B")).toBe("BRK-B");
    expect(resolveTicker(index, "BRK-B")).toBe("BRK-B");
    expect(resolveTicker(index, "NOPE")).toBeNull();
  });

  it("puts ticker prefix matches before name matches and respects the limit", () => {
    expect(searchCompanies(index, "nv").map((row) => row[0])).toEqual(["NVDA", "NVDL"]);
    expect(searchCompanies(index, "apple").map((row) => row[0])).toEqual(["AAPL"]);
    expect(searchCompanies(index, "n", 1)).toHaveLength(1);
    expect(searchCompanies(index, "")).toEqual([]);
  });
});

describe("company helpers", () => {
  it("takes the last closes for a sparkline and skips non-finite values", () => {
    const company = { t: "NVDA", px: { end: ["a", "b", "c", "d"], v: [1, null as unknown as number, 2, 3] } } as CompanyData;
    expect(sparklineFromCompany(company, 3)).toEqual([2, 3]);
    expect(sparklineFromCompany(null)).toEqual([]);
  });

  it("works out a return over a period and returns null when it cannot", () => {
    expect(returnOver([100, 110, 121], 1)).toBeCloseTo(0.1);
    expect(returnOver([0, 100], 0)).toBeNull();
    expect(returnOver(null, 0)).toBeNull();
  });
});

describe("buildSignals", () => {
  it("turns stored index rows into dated signals with plain details", () => {
    const signals = buildSignals(index);
    expect(signals.map((signal) => signal.kind).sort()).toEqual(["filing", "insider", "off-exchange", "options", "short"]);
    const insider = signals.find((signal) => signal.kind === "insider")!;
    expect(insider.detail).toContain("2 insiders bought");
    expect(insider.detail).toContain("cluster");
    const option = signals.find((signal) => signal.kind === "options")!;
    expect(option.detail).toContain("$250.0K estimated premium");
    expect(option.detail).toContain("2.0× open interest");
    expect(buildSignals(null)).toEqual([]);
  });

  it("leaves out groups that are missing from the index", () => {
    const signals = buildSignals({ prices: "2026-12-22", list: [] });
    expect(signals).toEqual([]);
  });
});
