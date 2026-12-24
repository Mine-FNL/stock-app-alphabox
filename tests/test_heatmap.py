"""The Liquidation heatmap's sums and build (stockapp/liquidation_heatmap.py, scripts/build_heatmap.py)."""
import datetime as dt
import gzip
import importlib.util
import json
import pathlib

import pandas as pd
import pytest

from stockapp import liquidation_heatmap as LH

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bh", ROOT / "scripts" / "build_heatmap.py")
bh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bh)


def test_leverage_mix_capped_at_market_maximum():
    m20 = LH.leverage_mix(20)
    assert [lev for lev, _ in m20] == [5, 10, 20]
    assert sum(w for _, w in m20) == pytest.approx(1)
    assert m20[0][1] == pytest.approx(.35 / .85) and m20[-1][1] == pytest.approx(.20 / .85)
    m10 = LH.leverage_mix(10)
    assert [lev for lev, _ in m10] == [5, 10] and m10[1][1] == pytest.approx(.30 / .65)
    assert LH.leverage_mix(50) == [(5, .35), (10, .30), (20, .20), (50, .15)]
    assert LH.leverage_mix(5) == [(5, 1.0)]
    assert LH.leverage_mix(2) == [(2, 1.0)]


def test_crypto_buckets_at_each_move():
    b = LH.crypto_buckets(100.0, .5, 20)
    assert len(b) == len(LH.MOVES)
    # moves: -20 -10 -5 -2 +2 +5 +10 +20
    assert b[0] == pytest.approx(50)                           # 20% fall wipes out all long tiers (5x+)
    assert b[1] == pytest.approx(50 * (.30 + .20) / .85)       # 10% fall: 10x and 20x
    assert b[2] == pytest.approx(50 * .20 / .85)               # 5% fall: 20x only
    assert b[3] == 0 and b[4] == 0                             # no 50x stock perps
    assert b[5] == pytest.approx(50 * .20 / .85)
    assert b[6] == pytest.approx(50 * (.30 + .20) / .85)
    assert b[7] == pytest.approx(50)
    b2 = LH.crypto_buckets(100.0, .6, 10)
    assert b2[0] == pytest.approx(60) and b2[7] == pytest.approx(40)
    assert b2[1] == pytest.approx(60 * .30 / .65) and b2[2] == 0
    assert LH.crypto_buckets(0, .5, 20) == [0.0] * 8
    assert LH.crypto_buckets(None, .5, 20) == [0.0] * 8


def test_long_short_share_proxies():
    assert LH.hl_long_share(100, 100) == .5
    assert LH.hl_long_share(101, 100) == pytest.approx(.55)
    assert LH.hl_long_share(110, 100) == .6
    assert LH.hl_long_share(90, 100) == .4
    assert LH.hl_long_share(100, 0) == .5
    assert LH.okx_long_share(0) == .5
    assert LH.okx_long_share(.0005) == pytest.approx(.525)
    assert LH.okx_long_share(.01) == .6
    assert LH.okx_long_share(-.01) == .4
    assert LH.okx_long_share(None) == .5


def test_option_buckets_reach_strikes_each_side():
    strikes = [[90, 10, 20], [95, 5, 10], [100, 7, 30], [105, 12, 4], [110, 8, 1]]
    b = LH.option_buckets(100, strikes)
    # -2% reaches strike 100 puts: 30 contracts * 100 shares * $100
    assert b[3] == pytest.approx(30 * 100 * 100)
    # -5%: puts at 95 and 100 -> 10 + 30
    assert b[2] == pytest.approx(40 * 100 * 100)
    # -10%: puts at 90, 95, 100 -> 20 + 10 + 30
    assert b[1] == pytest.approx(60 * 100 * 100)
    assert b[0] == pytest.approx(60 * 100 * 100)               # same band
    # +2%: calls at 100 only -> 7
    assert b[4] == pytest.approx(7 * 100 * 100)
    # +5%: 100 and 105 -> 7 + 12
    assert b[5] == pytest.approx(19 * 100 * 100)
    # +10%: 100, 105, 110 -> 27
    assert b[6] == pytest.approx(27 * 100 * 100)
    assert b[7] == pytest.approx(27 * 100 * 100)
    assert LH.option_buckets(0, strikes) == [0.0] * 8
    assert LH.option_buckets(100, []) == [0.0] * 8


def test_okx_parsing_and_recent_liquidations():
    items = [
        {"instId": "AAPL-USDT-SWAP", "instType": "SWAP", "instCategory": "3", "state": "live", "lever": "20", "ctVal": "1"},
        {"instId": "BTC-USDT-SWAP", "instType": "SWAP", "instCategory": "1", "state": "live", "lever": "100", "ctVal": "0.01"},
        {"instId": "SPY-USDT-SWAP", "instType": "SWAP", "instCategory": "3", "state": "suspend", "lever": "20", "ctVal": "1"},
    ]
    parsed = LH.parse_okx_instruments(items)
    assert parsed == [{"inst": "AAPL-USDT-SWAP", "base": "AAPL", "ct_val": 1.0, "max_lev": 20.0, "ts": 0}]
    data = [{"details": [{"ts": "2000", "bkPx": "100", "sz": "2", "posSide": "long", "side": "sell", "bkLoss": "0"},
                         {"ts": "1500", "bkPx": "110", "sz": "1", "posSide": "", "side": "buy", "bkLoss": "0"},
                         {"ts": "500", "bkPx": "90", "sz": "3", "posSide": "", "side": "sell", "bkLoss": "0"}]}]
    rows = LH.parse_okx_liquidations(data)
    assert [r[0] for r in rows] == [2000, 1500, 500]
    assert rows[1][3] == "short" and rows[2][3] == "long"
    m = {"ct_val": 2, "liq": [[2500, 10, 3, "long"], [1500, 20, 1, "short"], [200, 99, 9, "long"]]}
    q = LH.recent_liquidations(m, at_ms=3000, window_ms=1500)       # window starts at 1500, inclusive
    assert q["long"] == pytest.approx(10 * 3 * 2) and q["short"] == pytest.approx(20 * 1 * 2) and q["n"] == 2
    assert LH.recent_liquidations({"liq": []}, 1000) == {"long": 0.0, "short": 0.0, "n": 0}


def test_venue_market_record_filters_non_stocks():
    assert LH._market("GOLD", 100, oi_usd=1) is None and LH._market("CL", 100, oi_usd=1) is None
    rec = LH._market("aapl", 100.123456789, oracle=99.5, oi_usd=1234.567, funding=.0001,
                     max_lev=20, vol_usd=10, liq=[[1, 2, 3, "long"]])
    assert rec["base"] == "AAPL" and rec["oi_usd"] == 1234.57 and rec["liq"] == [[1, 2, 3, "long"]]
    assert LH.long_share(100, 99, 0) > .5 and LH.long_share(100, 0, .002) > .5


def test_pull_takes_the_newest_heatmap_folder():
    spec = importlib.util.spec_from_file_location("pick_raw", ROOT / "scripts" / "pick_raw.py")
    pr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pr)
    s3 = {d: {} for d in pr.DATASETS}
    s3["liquidation-heatmap"] = {"20261224T0000Z": {"hyperliquid.json": 1}, "20261224T0900Z": {"okx.json": 2, "options.json.gz": 3}}
    want = {k: v for k, v in pr.pick(s3).items() if k.startswith("liquidation-heatmap/")}
    assert want == {"liquidation-heatmap/20261224T0900Z": {"*"}}


def test_build_rows_from_raw_fixtures(tmp_path):
    folder = tmp_path / "raw"
    site = tmp_path / "site"
    folder.mkdir(parents=True)
    site.mkdir(parents=True)
    (site / "index.json").write_text(json.dumps({"list": [["AAPL", "Apple"], ["MSFT", "Microsoft"]]}))
    (site / "AAPL.json").write_text(json.dumps({"short": {"date": "2026-12-15", "shares": 1000, "pct": .02}}))
    (folder / "hyperliquid.json").write_text(json.dumps({"at": "20261224T0000Z", "markets": [
        {"base": "AAPL", "mark": 100, "oracle": 100, "oi": 1000, "oi_usd": 100000, "max_lev": 20, "funding": 0, "vol_usd": 5},
        {"base": "AAPL", "dex": "flx", "mark": 100, "oracle": 100, "oi": 500, "oi_usd": 50000, "max_lev": 10, "funding": 0, "vol_usd": 2},
        {"base": "GOLD", "mark": 100, "oracle": 100, "oi": 999, "oi_usd": 99900, "max_lev": 20}]}))
    (folder / "okx.json").write_text(json.dumps({"at": "20261224T0000Z", "at_ms": 1000000, "markets": [
        {"base": "AAPL", "mark": 100, "oracle": 0, "oi": 2000, "oi_usd": 200000, "funding": .001, "max_lev": 10, "ct_val": 1, "vol_usd": 10,
         "liq": [[999000, 100, 5, "long"], [500000, 100, 5, "short"]]},
        {"base": "MSFT", "mark": 200, "oracle": 0, "oi": 2500, "oi_usd": 500000, "funding": 0, "max_lev": 20, "ct_val": 1, "vol_usd": 20, "liq": []}]}))
    (folder / "binance.json").write_text(json.dumps({"at": "20261224T0000Z", "markets": [
        {"base": "MSFT", "mark": 200, "oracle": 199, "oi": 1000, "oi_usd": 200000, "funding": 0, "max_lev": 25, "vol_usd": 50}]}))
    chains = {"at": "20261224T2200Z", "tickers": {
        "AAPL": {"s": 100, "e": [{"d": "2027-01-15",
            "c": [[90, 0, 0, 0, 0, 1, .5], [100, 0, 0, 0, 0, 2, .5], [110, 0, 0, 0, 0, 4, .5]],
            "p": [[90, 0, 0, 0, 0, 5, .5], [100, 0, 0, 0, 0, 3, .5], [110, 0, 0, 0, 0, 1, .5]]}]},
        "MSFT": {"s": 200, "e": [{"d": "2027-01-15", "c": [[190, 0, 0, 0, 0, 0, .5]], "p": []}]}}}
    floats = {"at": "20261224T0000Z", "tickers": {"AAPL": {"float": 200000, "shares": 250000}}}
    names = bh.companies(site)
    cr = bh.crypto_rows(folder, names)
    assert [(v["id"], v["name"]) for v in cr["venues"]] == [("binance", "Binance"), ("hyperliquid", "Hyperliquid"), ("okx", "OKX")]
    assert [r["t"] for r in cr["rows"]] == ["AAPL", "MSFT"]             # GOLD is not a company on the site
    a = next(r for r in cr["rows"] if r["t"] == "AAPL")["v"]
    assert a["hyperliquid"]["oiUsd"] == pytest.approx(150000)           # xyz + flx markets added together
    assert a["hyperliquid"]["maxLev"] == 20 and a["hyperliquid"]["mark"] == 100
    assert a["okx"]["liq24h"] == {"long": 500, "short": 500, "n": 2}
    assert a["okx"]["longShare"] == pytest.approx(.55)                  # funding .001 * 50 = .05
    m = next(r for r in cr["rows"] if r["t"] == "MSFT")["v"]
    assert m["binance"]["oiUsd"] == pytest.approx(200000) and m["binance"]["maxLev"] == 25
    tr = bh.tradfi_rows(chains, floats, site, names)
    assert [r["t"] for r in tr["rows"]] == ["AAPL"]
    row = tr["rows"][0]
    assert row["shortUsd"] == pytest.approx(100000) and row["shortPct"] == .02 and row["shortDate"] == "2026-12-15"
    assert row["floatShares"] == 200000 and row["floatUsd"] == pytest.approx(20000000)
    assert row["shortShares"] == 1000 and row["shortPctFloat"] == pytest.approx(.005) and row["squeezeScore"] is None
    assert row["buckets"][3] == pytest.approx(3 * 100 * 100)            # -2% reaches the 100 put
    assert row["buckets"][1] == pytest.approx((3 + 5) * 100 * 100)      # -10% reaches the 90 and 100 puts
    assert row["buckets"][5] == pytest.approx(2 * 100 * 100)            # +5% reaches the 100 call
    assert row["buckets"][6] == pytest.approx((2 + 4) * 100 * 100)      # +10% reaches the 100 and 110 calls


def test_squeeze_scores_rank_short_float_and_cover():
    rows = [
        {"t": "A", "shortShares": 100, "floatShares": 1000, "shortPctFloat": .10, "floatUsd": 1e8, "shortCover": 5.0, "shortChg": .1},
        {"t": "B", "shortShares": 20, "floatShares": 1000, "shortPctFloat": .02, "floatUsd": 1e9, "shortCover": 1.0, "shortChg": -.1},
        {"t": "C", "shortShares": 150, "floatShares": 1000, "shortPctFloat": .15, "floatUsd": 1e7, "shortCover": 10.0, "shortChg": .3},
        {"t": "D", "shortShares": 0, "floatShares": 1000, "shortPctFloat": 0, "floatUsd": 1e7, "shortCover": None},
    ]
    bh.add_squeeze_scores(rows)
    assert rows[3]["squeezeScore"] is None
    assert rows[2]["squeezeScore"] > rows[0]["squeezeScore"] > rows[1]["squeezeScore"]
    assert 0 <= rows[1]["squeezeScore"] <= 100
