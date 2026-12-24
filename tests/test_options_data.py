"""Option-chain and crypto-perp data: selection and cleaning, response parsing, and the bundles the Options screen reads."""
import datetime as dt
import importlib.util
import pathlib
import sys

import stockapp
from stockapp import crypto_perps, options

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_options", ROOT / "scripts/build_options.py")
build_options = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_options)


def test_pick_expiries_keeps_near_monthly_quarterly_and_long_dated():
    all_ = ["2026-12-24", "2026-12-28", "2026-12-30", "2027-01-08", "2027-01-15", "2027-01-22", "2027-02-19",
            "2027-03-19", "2027-04-16", "2027-06-17", "2027-09-17", "2027-12-17", "2028-01-21", "2028-12-15", "2029-01-19"]
    got = options.pick_expiries(all_, dt.date(2026, 12, 24))
    assert got[:4] == ["2026-12-24", "2026-12-28", "2026-12-30", "2027-01-15"] or got[:3] == ["2026-12-24", "2026-12-28", "2026-12-30"]
    assert "2027-03-19" in got and "2027-06-17" in got and "2027-09-17" in got and "2027-12-17" in got
    assert "2028-12-15" in got and "2029-01-19" not in got and "2026-12-24" in got
    assert len(got) <= options.MAX_EXPIRY and got == sorted(got)
    assert options.pick_expiries([], dt.date(2026, 12, 24)) == []
    assert options.pick_expiries(["2025-01-01"], dt.date(2026, 12, 24)) == []


def test_clean_rows_keeps_live_nearby_quotes_and_drops_dead_far_ones():
    rows = [
        {"strike": 100, "bid": 2, "ask": 2.2, "lastPrice": 2.1, "volume": 10, "openInterest": 50, "impliedVolatility": .25},
        {"strike": 101, "bid": 0, "ask": 0, "lastPrice": 0, "volume": 0, "openInterest": 0, "impliedVolatility": 0},      # dead
        {"strike": 400, "bid": 1, "ask": 1.1, "lastPrice": 1, "volume": 1, "openInterest": 1, "impliedVolatility": .3},      # too far
        {"strike": 99, "bid": 0, "ask": 0, "lastPrice": .5, "volume": 3, "openInterest": 7, "impliedVolatility": 10},        # bad IV -> 0
        {"strike": None, "bid": 1, "ask": 1, "lastPrice": 1, "volume": 1, "openInterest": 1, "impliedVolatility": .2},
    ]
    got = options.clean_rows(rows, 100)
    assert got == [[99.0, 0.0, 0.0, 0.5, 3, 7, 0.0], [100.0, 2.0, 2.2, 2.1, 10, 50, 0.25]]


def test_okx_parsers_pick_stock_perps_and_flatten_liquidations():
    items = [{"instType": "SWAP", "instId": "AAPL-USDT-SWAP", "ctVal": "1", "lever": "20"},
             {"instType": "SWAP", "instId": "FARTCOIN-USDT-SWAP", "ctVal": "1", "lever": "20"},
             {"instType": "SWAP", "instId": "TSLA-USDT-SWAP", "ctVal": "1", "lever": "50"},
             {"instType": "SPOT", "instId": "AAPL-USDT", "ctVal": "1", "lever": "1"}]
    got = crypto_perps.parse_okx_instruments(items)
    assert [x["base"] for x in got] == ["AAPL", "TSLA"] and got[0] == {"inst": "AAPL-USDT-SWAP", "base": "AAPL", "ct_val": 1.0, "max_lev": 20.0}
    liq = [{"instId": "TSLA-USDT-SWAP", "details": [
        {"ts": "1798101071790", "bkPx": "396.27", "sz": "0.43", "posSide": "short", "side": "buy", "bkLoss": "0"},
        {"ts": "1798089805846", "bkPx": "396.3", "sz": "1.02", "posSide": "short", "side": "buy", "bkLoss": "0"}]}]
    rows = crypto_perps.parse_okx_liquidations(liq)
    assert rows[0][0] == 1798101071790 and rows[0][1] == 396.27 and rows[0][2] == .43 and rows[0][3] == "short"
    assert rows == sorted(rows, key=lambda r: -r[0])


def test_hyperliquid_parser_maps_xyz_markets():
    payload = [{"universe": [{"name": "xyz:AAPL", "maxLeverage": 20}, {"name": "xyz:XYZ100", "maxLeverage": 30}, {"name": "BTC", "maxLeverage": 20}]},
               [{"markPx": "343.2", "oraclePx": "343.1", "openInterest": "42861.26", "funding": "0.00001", "dayNtlVlm": "14717699", "dayBaseVlm": "42861"},
                {"markPx": "27883", "oraclePx": "27890", "openInterest": "25041", "funding": "0", "dayNtlVlm": "286705888", "dayBaseVlm": "10000"},
                {"markPx": "90000", "oraclePx": "90000", "openInterest": "1", "funding": "0", "dayNtlVlm": "1", "dayBaseVlm": "1"}]]
    got = crypto_perps.parse_hyperliquid(payload)
    assert set(got) == {"AAPL", "XYZ100"} and got["AAPL"]["oi"] == 42861.26 and got["AAPL"]["max_lev"] == 20 and got["AAPL"]["vol_usd"] == 14717699
    assert crypto_perps.parse_hyperliquid({"bad": 1}) == {}


def test_build_options_bundles_by_first_letter_for_listed_companies_only():
    chains = {"at": "20261224T2200Z", "tickers": {
        "AAPL": {"s": 343.0, "e": [{"d": "2027-01-15", "c": [[340, 1, 1.1, 1.05, 10, 500, .25]], "p": []}]},
        "NOTLISTED": {"s": 10.0, "e": [{"d": "2027-01-15", "c": [], "p": []}]},
    }}
    okx = {"at": "20261224T2200Z", "markets": {"AAPL": {"inst": "AAPL-USDT-SWAP", "last": 343.4, "oi": 42861.26, "oi_usd": 14717699, "funding": 0.0,
                                                                             "vol24": 12646, "vol24_base": 12646, "max_lev": 20, "liquidations": [[1798101071790, 342.1, .5, "long", "sell"]]}}}
    hl = {"at": "20261224T2200Z", "markets": {"AAPL": {"name": "xyz:AAPL", "mark": 343.1, "oracle": 343.2, "oi": 132371.0, "funding": .00001, "vol_usd": 7995292, "vol_base": 23200, "max_lev": 20}}}
    files = build_options.bundle(chains, okx, hl, ["AAPL", "KO"])
    assert list(files) == ["A"] and list(files["A"]) == ["AAPL"]
    rec = files["A"]["AAPL"]
    assert rec["at"] == "20261224T2200Z" and rec["s"] == 343.0 and rec["e"][0]["d"] == "2027-01-15"
    ok = rec["perp"]["okx"]
    assert ok["inst"] == "AAPL-USDT-SWAP" and ok["oiUsd"] == 14717699 and ok["liq"] == [[1798101071790, 342.1, .5, "long", "sell"]]
    assert rec["perp"]["hl"]["name"] == "xyz:AAPL" and rec["perp"]["hl"]["oi"] == 132371.0
    # a ticker with only perpetuals still gets a record, and unlisted tickers are dropped
    only_perp = build_options.bundle({"at": "x", "tickers": {}}, {"at": "y", "markets": {"TSLA": {"inst": "TSLA-USDT-SWAP", "last": 395.0}}}, {}, ["TSLA", "NOPE"])
    assert set(only_perp["T"]) == {"TSLA"} and "okx" in only_perp["T"]["TSLA"]["perp"]
    assert build_options.bundle({"tickers": {}}, {}, {}, ["AAPL"]) == {}


def test_option_part_skips_empty_chains():
    assert build_options.option_part(None, "x") is None
    assert build_options.option_part({"s": 10, "e": [{"d": "2027-01-15", "c": [], "p": []}]}, "x") is None
    part = build_options.option_part({"s": 10, "e": [{"d": "2027-01-15", "c": [[10, 1, 1.1, 1, 1, 1, .2]], "p": []}]}, "x")
    assert part["s"] == 10 and part["e"][0]["c"][0][0] == 10


def test_flow_feed_estimates_premium_and_sorts_unusual():
    chains = {"at": "20261224T2200Z", "tickers": {
        "AAPL": {"s": 100.0, "e": [{"d": "2027-01-15",
                                    "c": [[100, 2.0, 2.2, 2.1, 1000, 500, .25], [110, 0, 0, 1.0, 200, 0, 0]],
                                    "p": [[95, 1.5, 1.7, 1.6, 400, 1000, .3], [90, 0, 0, .5, 100, 100, .35]]}]},
        "TSLA": {"s": 400.0, "e": [{"d": "2027-01-15", "c": [[400, 5, 5.2, 5.1, 500, 100, .4]], "p": []}]},
    }}
    f = options.flow_feed(chains, ["AAPL"])
    assert f["at"] == "2026-12-24" and f["n"] == 1
    (s,) = f["stocks"]
    assert s[0] == "AAPL" and s[1] == 230000 and s[2] == 69000 and s[3] == 1200 and s[4] == 500
    assert abs(s[5] - 500 / 1200) < 1e-4 and s[6] == 500 and s[7] == 1100
    assert len(f["contracts"]) == 4 and f["contracts"][0][0] == "AAPL" and f["contracts"][0][8] == 210000
    assert f["contracts"][0][10] == 22 and f["contracts"][0][11] == 2.0
    assert len(f["unusual"]) == 1 and f["unusual"][0][3] == 100 and f["unusual"][0][2] == "C"
    assert options.flow_feed({"at": "20261224T2200Z", "tickers": {"TSLA": chains["tickers"]["TSLA"]}}, ["AAPL"])["n"] == 0

