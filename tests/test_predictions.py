"""Prediction markets for next quarterly results: parsing Kalshi and Polymarket payloads, matching companies and building "pred"."""
import datetime as dt
import importlib.util
import json
import pathlib

from stockapp import predictions

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bp", ROOT / "scripts" / "build_predictions.py")
bp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bp)


def site_index():
    rows = [["AAPL", "APPLE INC", "Consumer Electronics", 4e12], ["NVDA", "NVIDIA CORP", "Semiconductors", 3e12],
            ["AMD", "ADVANCED MICRO DEVICES INC", "Semiconductors", 2e11], ["TSLA", "TESLA INC", "Auto Manufacturers", 1.5e12],
            ["TSM", "TAIWAN SEMICONDUCTOR MANUFACTURING CO LTD", "Semiconductors", 1.8e12],
            ["AAL", "AMERICAN AIRLINES GROUP INC", "Airlines", 8e9], ["BRK.B", "BERKSHIRE HATHAWAY INC", "Insurance", 1e12],
            ["SPCX", "SPACE EXPLORATION TECHNOLOGIES CORP", "Aerospace & Defense", 2e12], ["ANT", "ANTHROPIC PBC", "Software", 2e12]]
    by_key, by_first = {}, {}
    for t, name, *_ in rows:
        by_key[bp.key(t)] = (t, name)
        toks = [w for w in bp.words(name) if w not in bp.LEGAL] or bp.words(name)
        by_first.setdefault(toks[0], []).append((t, name))
    return rows, by_key, by_first


def kalshi_event(ticker, series, title, sub, tags, markets):
    return {"event_ticker": ticker, "series_ticker": series, "series_title": title, "series_tags": tags, "sub_title": sub,
            "title": title, "markets": markets}


def km(suffix, yes, bid, ask, last=None, strike=None, close="2027-03-31T14:00:00Z", rules=""):
    return {"ticker": suffix, "yes_sub_title": yes, "strike_type": "greater", "floor_strike": strike, "bid": bid, "ask": ask,
            "last": last, "volume": 10.0, "close": close, "rules": rules}


def poly_event(eid, title, tags, markets, end="2027-02-25T23:00:00Z", desc="", slug=None):
    return {"id": str(eid), "title": title, "slug": slug or f"event-{eid}", "endDate": end, "active": True, "closed": False,
            "tags": tags, "series": [], "description": desc, "markets": markets}


def pm(question, prices, group="", volume="100"):
    return {"id": question[:8], "question": question, "groupItemTitle": group, "outcomes": '["Yes", "No"]',
            "outcomePrices": json.dumps([str(prices), str(1 - prices)]), "bestBid": None, "bestAsk": None,
            "lastTradePrice": prices, "volume": volume, "liquidity": "1000", "active": True, "closed": False}


def test_probabilities():
    assert bp.kalshi_prob({"bid": .14, "ask": .99, "last": 0.0}) == .565
    assert bp.kalshi_prob({"bid": 0, "ask": 0, "last": .8}) == .8
    assert bp.kalshi_prob({"bid": None, "ask": None, "last": 0}) is None
    assert bp.poly_prob(pm("q", .765)) == .765
    assert bp.poly_prob({"outcomes": '["No", "Yes"]', "outcomePrices": '["0.25", "0.75"]'}) == .75
    assert bp.poly_prob({"outcomes": '["Yes", "No"]', "outcomePrices": "[]", "bestBid": .4, "bestAsk": .6}) == .5


def test_amounts_median_and_buckets():
    assert bp.amount("$119B") == 119e9 and bp.amount("$4.70B") == 4.7e9 and bp.amount("-0.61") == -.61
    assert bp.amount("70.75%") == 70.75 and bp.amount("13,950") == 13950
    assert bp.median_above([[10, None, .8, ""], [12, None, .6, ""], [14, None, .4, ""], [16, None, .2, ""]]) == 13
    assert bp.median_above([[10, None, .5, ""], [12, None, .5, ""]]) is None
    x, lab = bp.poly_above("Will NVIDIA (NVDA) Q4 Data Center revenue be above $119B?", "$119B")
    assert x == 119e9 and lab == "$119B"
    x, lab = bp.poly_above("Will NVIDIA guide Q1 FY2028 revenue above $137.5B?", "Above $137.5B")
    assert x == 137.5e9 and lab == "$137.5B"
    assert bp.poly_bucket("Will Tesla deliver between 400000 and 425000 vehicles in Q4 2026", "400k to 425k") == (400000, 425000)
    assert bp.poly_bucket("NVIDIA (NVDA) Q4 adjusted gross margin from 70.75% to under 71.25%?", "") == (70.75, 71.25)
    assert bp.poly_bucket("Will Tesla deliver less than 400000 vehicles in Q4 2026", "<400k") == (None, 400000)
    assert bp.poly_consensus("The Street consensus estimate for AMD’s non-GAAP EPS for the relevant quarter is $2.98 as of market creation.") == 2.98


def test_company_matching_and_periods():
    rows, by_key, by_first = site_index()
    assert bp.name_matches("NVDA", "NVIDIA CORP", "Will Nvidia (NVDA) beat Q4 FY2027 quarterly earnings?")
    assert bp.name_matches("TSLA", "TESLA INC", "How many Tesla deliveries in Q4 2026?")
    assert bp.name_matches("AAL", "AMERICAN AIRLINES GROUP INC", "Will Anglo American (AAL) Q4 2026 revenue be above __?") is False
    assert bp.poly_ticker(poly_event(1, "Will Anglo American (AAL) Q4 2026 revenue be above __?", ["kpis", "aal"], [pm("q", .5)]), by_key, by_first) is None
    assert bp.poly_ticker(poly_event(2, "How many Tesla deliveries in Q4 2026?", ["kpis", "tesla"], [pm("q", .5)]), by_key, by_first)[0] == "TSLA"
    assert bp.poly_ticker(poly_event(3, "TSMC 2027 capex guidance above __?", ["kpis", "tsm"], [pm("q", .5)]), by_key, by_first)[0] == "TSM"
    assert bp.kalshi_ticker("KXNVDADCREV", {"Revenue"}, by_key) == "NVDA"
    assert bp.kalshi_ticker("KXBRKBEPS", {"EPS"}, by_key) == "BRK.B"
    assert bp.kalshi_ticker("KXWFCREV", {"Revenue"}, by_key) is None          # Wells Fargo not in this test's site
    assert bp.poly_period({"title": "Will Nvidia (NVDA) beat Q4 FY2027 quarterly earnings?", "description": ""}) == "Q4 FY2027"
    assert bp.poly_period({"title": "NVIDIA (NVDA) Q4 Data Center revenue be above __?",
                           "description": "for the upcoming fourth fiscal quarter (NVIDIA's fourth quarter of fiscal year 2027)"}) == "Q4 FY2027"
    assert bp.poly_period({"title": "Anthropic (ANT) FY2027 revenue guidance above __?",
                           "description": "given in fourth quarter of fiscal year 2026"}) == "2027"


def test_groups_kalshi_and_polymarket():
    rows, by_key, by_first = site_index()
    today = dt.date(2026, 12, 22)
    payload = {"events": [
        kalshi_event("KXAAPLREV-27Q1", "KXAAPLREV", "Apple total revenue", "Total revenue in Q1 2027", ["Revenue"], [
            km("KXAAPLREV-27Q1-150B", "Above $150 billion", .7, .9, strike=150e9),
            km("KXAAPLREV-27Q1-155B", "Above $155 billion", .3, .5, strike=155e9)]),
        kalshi_event("KXAAPLREV-27FY", "KXAAPLREV", "Apple total revenue", "Total revenue in fiscal 2027", ["Revenue"], [
            km("KXAAPLREV-27FY-300B", "Above $300 billion", .4, .6, strike=300e9)]),
        kalshi_event("KXAAPLEARN-Q42026", "KXAAPLEARN", "Apple earnings release date", "Q4 FY2026", ["Earnings date"], [
            {"ticker": "KXAAPLEARN-Q42026-29JAN27", "yes_sub_title": "week ending Jan 29", "strike_type": "custom", "floor_strike": None,
             "bid": .8, "ask": .9, "last": None, "volume": 5.0, "close": "2027-02-19T15:00:00Z", "rules": ""}]),
        kalshi_event("KXANTGUIDREV-Q1FY27", "KXANTGUIDREV", "Anthropic revenue guidance", "Q1 2027", ["Guidance"], [
            km("KXANTGUIDREV-Q1FY27-26B", "Above $26 billion", .2, .4, strike=26e9)]),
    ]}
    kg = bp.kalshi_groups(payload, by_key, today)
    assert set(kg) == {"AAPL", "ANT"}
    aapl = {g["n"]: g for g in kg["AAPL"]}
    assert set(aapl) == {"Revenue", "Results date"}
    rev = aapl["Revenue"]
    assert rev["q"] == "Q1 2027" and rev["t"] == "above" and rev["u"] == "usd" and abs(rev["med"] - 153.75e9) < 1e6
    assert rev["rows"] == [[150e9, None, .8, "$150B"], [155e9, None, .4, "$155B"]]
    assert aapl["Results date"]["t"] == "date" and aapl["Results date"]["rows"][0][3] == "Week ending Jan 29"
    assert kg["ANT"][0]["n"] == "Revenue guidance" and kg["ANT"][0]["q"] == "Q1 2027"

    poly = {"events": [
        poly_event(10, "Will Nvidia (NVDA) beat Q4 FY2027 quarterly earnings?", ["earnings", "nvda"], [pm("Will NVIDIA beat?", .765)],
                   desc="The Street consensus estimate for Nvidia’s non-GAAP EPS for the relevant quarter is $2.94 as of market creation."),
        poly_event(11, "Will NVIDIA (NVDA) Q4 Data Center revenue be above __?", ["kpis", "nvda"], [
            pm("Will NVIDIA (NVDA) Q4 Data Center revenue be above $119B?", .95, "$119B"),
            pm("Will NVIDIA (NVDA) Q4 Data Center revenue be above $121B?", .85, "$121B"),
            pm("Will NVIDIA (NVDA) Q4 Data Center revenue be above $123B?", .55, "$123B"),
            pm("Will NVIDIA (NVDA) Q4 Data Center revenue be above $125B?", .30, "$125B")],
            desc="fourth quarter of fiscal year 2027"),
        poly_event(12, "NVIDIA (NVDA) Q4 adjusted gross margin (non-GAAP)?", ["kpis", "nvda"], [
            pm("NVIDIA (NVDA) Q4 adjusted gross margin under 70.75%?", .06, "<70.75%"),
            pm("NVIDIA (NVDA) Q4 adjusted gross margin from 70.75% to under 71.25%?", .45, "70.75% to 71.25%"),
            pm("NVIDIA (NVDA) Q4 adjusted gross margin 72.25% or more?", .15, "72.25%+")], desc="fourth quarter of fiscal year 2027"),
        poly_event(13, "How many Tesla deliveries in Q4 2026?", ["kpis", "tesla"], [
            pm("Will Tesla deliver less than 400000 vehicles in Q4 2026", .005, "<400k"),
            pm("Will Tesla deliver between 400000 and 425000 vehicles in Q4 2026", .05, "400k to 425k")]),
        poly_event(14, "Amazon 2026 capex above ___?", ["kpis", "amzn"], [pm("Amazon 2026 capex above $170B?", .5)], end="2027-05-01T03:59:00Z"),
        poly_event(15, "Will Nvidia (NVDA) beat Q4 FY2027 quarterly earnings?", ["earnings", "nvda"], [pm("Will NVIDIA beat?", .5)],
                   end="2026-11-09T21:00:00Z"),
    ]}
    pg = bp.polymarket_groups(poly, by_key, by_first, today)
    assert set(pg) == {"NVDA", "TSLA"}
    nvda = {g["n"]: g for g in pg["NVDA"]}
    assert nvda["Earnings a share, non-GAAP"]["t"] == "beat" and nvda["Earnings a share, non-GAAP"]["rows"][0][0] == 2.94
    assert nvda["Earnings a share, non-GAAP"]["rows"][0][2] == .765
    dc = nvda["Data Center revenue"]
    assert dc["q"] == "Q4 FY2027" and dc["u"] == "usd" and abs(dc["med"] - 123.4e9) < 1e6
    assert dc["rows"][0][0] == 119e9 and dc["rows"][0][3] == "$119B"
    gm = nvda["Adjusted gross margin (non-GAAP)"]
    assert gm["t"] == "range" and gm["u"] == "pct" and gm["rows"][0][0] is None and gm["rows"][0][1] == 70.75
    assert gm["rows"][1][0] == 70.75 and gm["rows"][1][1] == 71.25 and gm["rows"][2][1] is None
    deliveries = pg["TSLA"][0]
    assert deliveries["n"] == "Deliveries" and deliveries["q"] == "Q4 2026" and deliveries["u"] == "num"
    assert deliveries["rows"][0][0] is None and deliveries["rows"][0][1] == 400000
    assert deliveries["rows"][1][0] == 400000 and deliveries["rows"][1][1] == 425000


def test_main_writes_pred(tmp_path, monkeypatch):
    site = tmp_path / "site"
    site.mkdir()
    rows, *_ = site_index()
    (site / "index.json").write_text(json.dumps({"prices": "2026-12-22", "list": rows}))
    for t, *_ in rows:
        (site / f"{t}.json").write_text(json.dumps({"t": t, "name": t}))
    monkeypatch.setattr(bp, "SITE", site)
    ev = kalshi_event("KXAAPLREV-27Q1", "KXAAPLREV", "Apple total revenue", "Total revenue in Q1 2027", ["Revenue"], [
        km("KXAAPLREV-27Q1-150B", "Above $150 billion", .7, .9, strike=150e9)])
    monkeypatch.setattr(bp.predictions, "load", lambda name: {"at": "20261224T1000Z", "events": [ev]} if name.startswith("kalshi") else {})
    bp.main()
    aapl = json.loads((site / "AAPL.json").read_text())["pred"]
    assert aapl["at"] == "2026-12-24" and aapl["g"][0]["n"] == "Revenue" and aapl["g"][0]["med"] is None
    assert json.loads((site / "NVDA.json").read_text())["pred"] is None


def test_pull_takes_newest_prediction_markets():
    spec2 = importlib.util.spec_from_file_location("pick_raw", ROOT / "scripts" / "pick_raw.py")
    pr = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(pr)
    assert "prediction-markets" in pr.DATASETS
    s3 = {d: {} for d in pr.DATASETS}
    s3["prediction-markets"] = {"20261223T1000Z": {"kalshi.json.gz": 1, "polymarket.json.gz": 1},
                                "20261224T1000Z": {"kalshi.json.gz": 1, "polymarket.json.gz": 1}}
    want = {k: v for k, v in pr.pick(s3).items() if k.startswith("prediction-markets/")}
    assert want == {"prediction-markets/20261224T1000Z": {"*"}}
