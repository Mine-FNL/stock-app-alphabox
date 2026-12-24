"""The Data page's numbers (web/data.html): is each source fresh, what does the site show now, and did the refresh runs work?

    python scripts/build_status.py        # writes data/derived/status/status.json; make data runs it last

Reads only what is already here: the raw folders (after `make pull` they hold every fetch anyone stored on S3, from this repo,
the trading project or GitHub Actions, so a folder's name is the day it was fetched), the two built data sets, and the run log
data/status/runs.jsonl (scripts/runs.sh keeps it on S3). Standard library only (stockapp's own helpers aside).
"""
import datetime as dt
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402

NOW = dt.datetime.now(dt.timezone.utc)
DAYS = 120                      # how far back the day-by-day grid goes
TABLES = ("tickers", "sf1", "sep", "daily", "events")
# id, name, what it holds, how often it is meant to arrive, the most days it may go without a fetch before it shows late
SOURCES = [("sharadar", "Sharadar", "Prices, accounts, valuations and 8-K events for every US company (paid)",
             "prices daily, accounts monthly", 5),        # weekday runs Tue-Sat: Saturday to Tuesday is the longest gap
           ("yahoo-risk-funds", "Yahoo funds", "Daily prices of about 125 funds, Bitcoin and Ether", "weekly", 9),
           ("yahoo-funds", "Yahoo fund facts", "Fees, size, yield, category and top holdings of about 120 funds (Funds & ETFs screen)", "weekly", 9),
           ("yahoo-crosslist", "Yahoo cross-listed", "Daily closes of 98 companies listed in New York and abroad, and exchange rates (Arbitrage page)", "every run", 5),
           ("crypto-stocks", "Crypto stock listings", "Daily closes of tokenized US stocks and stock perpetuals on Hyperliquid, xStocks, OKX and Binance (Arbitrage page)", "every run", 5),
           ("yahoo-options", "Yahoo option chains", "Listed option quotes for the liquid names on the Options screen: strikes, bid, ask, volume, open interest, implied volatility", "every run", 5),
           ("yahoo-world", "Yahoo world markets", "Daily closes of US stock indexes, Treasury yields, the dollar index, three exchange rates and six commodities (World page)", "weekdays", 5),
           ("crypto-perps", "Crypto stock perpetuals", "Open interest, funding, and recent forced liquidations on OKX and Hyperliquid stock perpetuals (Options screen)", "every run", 5),
           ("liquidation-heatmap", "Liquidation heatmap", "Stock perpetuals on Binance, Bitget, Bybit, Gate, Hyperliquid, KuCoin, MEXC and OKX, and Yahoo float shares (Liquidation heatmap and Gamma squeeze pages)", "every run", 5),
           ("prediction-markets", "Prediction markets", "Kalshi and Polymarket expectations for each company's next quarterly results: earnings, revenue, guidance and results date", "every run", 5),
           ("congress-trades", "Congressional trading", "House and Senate share disclosures: member, ticker, trade date, amount range, disclosure date and filing link", "every run", 5),
           ("yahoo-estimates", "Yahoo estimates", "Analyst estimates, ratings, price targets, next results and dividend dates, and rating changes for US companies", "twice a week", 8),
           ("yahoo-news", "Yahoo news", "Recent company headlines, publishers and links (Research News screen)", "weekday mornings", 5),
           ("yahoo-profile", "Yahoo profiles", "Company description, employees, headquarters, executives and their pay, and governance risk scores", "weekly", 9),
           ("french-factors", "French factors", "Kenneth French's daily factors and the T-bill rate", "weekly", 9),
           ("fred", "St. Louis Fed (FRED)", "Treasury yields, the policy rate, inflation, jobs and growth (Economy screen)", "weekly", 9),
           ("transcripts", "Motley Fool transcripts", "Recent earnings-call transcript links, titles, dates and publisher (Research Transcripts screen)", "weekly", 9),
           ("chokepoints", "IMF PortWatch shipping", "Daily ship transits and cargo volume through major maritime chokepoints (Shipping page)", "weekly", 9),
           ("sec-nport", "SEC fund data", "Bonds and stocks that US funds report holding, and companies' own bond term sheets", "weekly", 9),
           ("sec-13f", "SEC institutions", "Quarterly holdings of large institutional managers (Form 13F)", "quarterly", 130)]
RUNS = stockapp.DATA / "status" / "runs.jsonl"


def when(name: str) -> dt.datetime | None:
    m = re.fullmatch(r"(\d{8})T(\d{4})Z", name)
    return dt.datetime.strptime("".join(m.groups()), "%Y%m%d%H%M").replace(tzinfo=dt.timezone.utc) if m else None


LISTING = stockapp.DATA / "status" / "s3-raw.json"     # every folder on S3, written by the pull (scripts/pick_raw.py)
META = ("manifest.json", "fetch-log.jsonl", "requests.json")


def snapshots(source: str) -> dict[str, dict[str, int]]:
    """{folder: {file: size}} for every fetch of a source: from the pull's S3 listing when there is one (a pull brings down only
    the newest folders, so the local copy would lose the history), else from the local folders."""
    if LISTING.is_file():
        return json.loads(LISTING.read_text()).get(source, {})
    return {f.name: {p.name: p.stat().st_size for p in f.iterdir() if p.is_file()} for f in (stockapp.RAW / source).glob("*/")}


def whole_market_tables(folder: pathlib.Path, names: set[str]) -> list[str]:
    """The Sharadar tables a snapshot holds for the whole market: <table>.zip, or the pages of a fetch whose requests.json gives
    "names" as a count. The trading project's S&P 500-only snapshots list their names, so they don't count."""
    got = [t for t in TABLES if f"{t}.zip" in names]
    req = folder / "requests.json"
    if req.is_file():
        try:
            r = json.loads(req.read_text())
        except ValueError:
            r = {}
        if isinstance(r.get("names"), int):
            got += [t for t in TABLES if t not in got and any(re.fullmatch(rf"{t}-\d+-p\d+\.csv", f.get("file", "")) for f in r.get("files", []))]
    return got


def fetches(source: str) -> list[dict]:
    out = []
    for name, listed in sorted(snapshots(source).items()):
        t = when(name)
        if not t:
            continue
        files = {k: v for k, v in listed.items() if k not in META}
        if source == "sharadar":
            tables = whole_market_tables(stockapp.RAW / source / name, set(files))
            if not tables:
                continue
        else:
            tables = None
            if not files:
                continue
        out.append({"folder": name, "at": t.isoformat(), "files": len(files), "bytes": sum(files.values()),
                    **({"tables": tables} if tables is not None else {})})
    return out


def newest_used(table: str) -> str | None:
    """The folder the build read the newest rows of a table from: the full snapshot, or the last daily fetch on top of it."""
    try:
        return stockapp.sharadar_parts(table)[-1]["folder"].name
    except SystemExit:
        return None


def site(path: pathlib.Path) -> dict:
    p = stockapp.DERIVED / path / "site" / "index.json"
    return json.loads(p.read_text()) if p.is_file() else {}


def main() -> None:
    sources = []
    for sid, name, what, every, limit in SOURCES:
        f = fetches(sid)
        last = dt.datetime.fromisoformat(f[-1]["at"]) if f else None
        age = (NOW - last).total_seconds() / 86400 if last else None
        row = {"id": sid, "name": name, "what": what, "every": every, "limit_days": limit, "fetches": f,
               "status": "missing" if last is None else "late" if age > limit else "fresh", "age_days": age}
        if sid == "sharadar":       # each table can come from a different snapshot, SEP and DAILY topped up by daily fetches:
            row["tables"] = {t: newest_used(t) for t in TABLES}     # say which folder the build's newest rows came from
            if any(v is None for v in row["tables"].values()):
                row["status"] = "missing"
        sources.append(row)
    stock, risk = site(pathlib.Path("stock-lookup")), site(pathlib.Path("risk-page"))
    fp = stockapp.DERIVED / "stock-lookup/site/funds.json"
    funds = json.loads(fp.read_text()) if fp.is_file() else None
    runs = [json.loads(x) for x in RUNS.read_text().splitlines() if x.strip()] if RUNS.is_file() else []
    gh = os.environ.get("GITHUB_RUN_ID")
    out = {"built": NOW.isoformat(timespec="seconds"), "days": DAYS,
           "by": f"GitHub Actions run {os.environ.get('GITHUB_RUN_NUMBER', '')}".strip() if gh else "by hand",
           "run_url": f"{os.environ.get('GITHUB_SERVER_URL')}/{os.environ.get('GITHUB_REPOSITORY')}/actions/runs/{gh}" if gh else None,
           "sources": sources,
           "site": {"companies": len(stock.get("list", [])), "prices": stock.get("prices"), "filings": stock.get("filings"),
                    "assets": len(risk.get("assets", [])), "risk_prices": risk.get("prices"), "factors_to": risk.get("factors_to"),
                    "left_out": risk.get("dropped"), "funds": len(funds.get("funds", [])) if funds else None,
                    "funds_as_of": funds.get("as_of") if funds else None},
           "runs": runs[-200:]}
    bad = [s["name"] for s in sources if s["status"] != "fresh"]
    last_run = runs[-1] if runs else None
    out["health"] = "fail" if any(s["status"] == "missing" for s in sources) or (last_run and last_run.get("result") != "ok") else \
                    "late" if bad else "ok"
    dest = stockapp.DERIVED / "status"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "status.json").write_text(json.dumps(out, separators=(",", ":")))
    print(f"status: {out['health']}" + (f" ({', '.join(bad)} not fresh)" if bad else "") + f"; {len(runs)} runs on record")


if __name__ == "__main__":
    main()
