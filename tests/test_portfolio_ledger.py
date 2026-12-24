"""The Holdings & P&L ledger (web/ledger.js, run in node): first-in first-out lots, fees, dividends, CSV and storage."""
import json
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = ROOT / "web/ledger.js"


def js(body: str, **data):
    """Run `body` with L (the module) and D (data) in node; returns what it sends back."""
    code = f"const L=require({json.dumps(str(JS))});const D=JSON.parse(require('fs').readFileSync(0));const out=(()=>{{{body}}})();console.log(JSON.stringify(out))"
    r = subprocess.run(["node", "-e", code], input=json.dumps(data), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def tx(kind, ticker, date, shares, price, fee=0, note=""):
    return {"kind": kind, "ticker": ticker, "date": date, "shares": shares, "price": price, "fee": fee, "note": note}


def test_fifo_lots_partial_sells_fees_realized_and_unrealized():
    txs = [
        tx("buy", "AAPL", "2026-01-05", 10, 100, 5, "first lot"),
        tx("buy", "AAPL", "2026-02-02", 5, 120, 5, "second lot"),
        tx("sell", "AAPL", "2026-03-03", 12, 150, 3, "partial sell"),
        tx("dividend", "AAPL", "2026-03-15", 12, 2, 1, "cash dividend"),
    ]
    got = js("return L.compute(D.tx,{close:D.close})", tx=txs, close={"AAPL": 150})
    assert got["errors"] == []
    p = got["positions"][0]
    assert p["ticker"] == "AAPL" and p["shares"] == pytest.approx(3)
    assert p["costBasis"] == pytest.approx(363) and p["avgCost"] == pytest.approx(121)
    assert p["buyCost"] == pytest.approx(1610) and p["sellProceeds"] == pytest.approx(1797)
    assert p["realized"] == pytest.approx(550) and p["dividends"] == pytest.approx(23)
    assert p["marketValue"] == pytest.approx(450) and p["unrealized"] == pytest.approx(87)
    assert p["pnl"] == pytest.approx(660) and p["returnPct"] == pytest.approx(660 / 1610)
    assert p["weight"] == pytest.approx(1)
    assert len(got["lots"]) == 1
    lot = got["lots"][0]
    assert (lot["ticker"], lot["date"]) == ("AAPL", "2026-02-02")
    assert lot["shares"] == pytest.approx(3) and lot["cost"] == pytest.approx(363) and lot["costPerShare"] == pytest.approx(121)
    t = got["totals"]
    assert t["marketValue"] == pytest.approx(450) and t["costBasis"] == pytest.approx(363)
    assert t["unrealized"] == pytest.approx(87) and t["realized"] == pytest.approx(550) and t["dividends"] == pytest.approx(23)
    assert t["pnl"] == pytest.approx(660) and t["pnl"] == pytest.approx(t["marketValue"] + t["sellProceeds"] + t["dividends"] - t["buyCost"])
    assert t["returnPct"] == pytest.approx(660 / 1610)


def test_transactions_apply_by_date_not_by_the_order_given():
    txs = [
        tx("sell", "X", "2026-02-10", 6, 30),
        tx("buy", "X", "2026-01-10", 5, 10),
        tx("buy", "X", "2026-01-20", 5, 20),
    ]
    got = js("return L.compute(D.tx,{close:{X:30}})", tx=txs)
    p = got["positions"][0]
    assert p["realized"] == pytest.approx(110) and p["shares"] == pytest.approx(4)
    assert p["costBasis"] == pytest.approx(80)
    assert len(got["lots"]) == 1 and got["lots"][0]["date"] == "2026-01-20" and got["lots"][0]["shares"] == pytest.approx(4)
    bad = js("return L.compute(D.tx,{close:{X:10}})", tx=[tx("buy", "X", "2026-02-01", 5, 10), tx("sell", "X", "2026-01-15", 1, 12)])
    assert bad["errors"] and "more than" in bad["errors"][0] and bad["positions"] == []


def test_weights_split_by_market_value_and_sorted_largest_first():
    txs = [tx("buy", "MSFT", "2026-01-02", 5, 200), tx("buy", "AAPL", "2026-01-02", 10, 100)]
    got = js("return L.compute(D.tx,{close:D.close})", tx=txs, close={"AAPL": 150, "MSFT": 100})
    by = {p["ticker"]: p for p in got["positions"]}
    assert got["positions"][0]["ticker"] == "AAPL"
    assert by["AAPL"]["marketValue"] == pytest.approx(1500) and by["AAPL"]["weight"] == pytest.approx(.75)
    assert by["MSFT"]["marketValue"] == pytest.approx(500) and by["MSFT"]["weight"] == pytest.approx(.25)
    assert by["AAPL"]["unrealized"] == pytest.approx(500) and by["MSFT"]["unrealized"] == pytest.approx(-500)
    assert sum(p["weight"] for p in got["positions"]) == pytest.approx(1)
    assert got["totals"]["pnl"] == pytest.approx(0)


def test_closed_position_keeps_realized_profit_and_dividends():
    txs = [
        tx("buy", "KO", "2026-01-02", 2, 50, 2),
        tx("sell", "KO", "2026-02-02", 2, 60, 1),
        tx("dividend", "KO", "2026-02-15", 2, 1, 0),
    ]
    got = js("return L.compute(D.tx,{close:{KO:60}})", tx=txs)
    p = got["positions"][0]
    assert p["shares"] == 0 and p["marketValue"] == 0 and p["unrealized"] == 0 and p["weight"] is None
    assert p["avgCost"] is None and p["realized"] == pytest.approx(17) and p["dividends"] == pytest.approx(2)
    assert p["pnl"] == pytest.approx(19) and p["returnPct"] == pytest.approx(19 / 102)
    assert got["lots"] == [] and got["totals"]["marketValue"] == 0 and got["totals"]["returnPct"] == pytest.approx(19 / 102)


def test_missing_latest_close_shows_nulls_not_zero():
    txs = [tx("buy", "AAPL", "2026-01-02", 2, 100), tx("buy", "GONE", "2026-01-03", 1, 200)]
    got = js("return L.compute(D.tx,{close:D.close})", tx=txs, close={"AAPL": 150})
    by = {p["ticker"]: p for p in got["positions"]}
    assert by["AAPL"]["marketValue"] == pytest.approx(300) and by["AAPL"]["weight"] is None
    assert by["GONE"]["close"] is None and by["GONE"]["marketValue"] is None and by["GONE"]["unrealized"] is None
    assert by["GONE"]["pnl"] is None and by["GONE"]["returnPct"] is None
    t = got["totals"]
    assert t["marketValue"] is None and t["unrealized"] is None and t["pnl"] is None and t["returnPct"] is None
    assert t["costBasis"] == pytest.approx(400) and t["realized"] == pytest.approx(0)


def test_invalid_transactions_are_reported_not_computed():
    bad = [
        tx("buy", "AAPL", "2026-02-30", 10, 100),
        tx("buy", "AAPL", "2026-01-02", -1, 100),
        tx("buy", "AAPL", "2026-01-02", 0, 100),
        tx("buy", "", "2026-01-02", 1, 100),
        tx("buy", "AAPL", "2026-01-02", 1, -1),
        tx("buy", "AAPL", "2026-01-02", 1, 100, -2),
        tx("transfer", "AAPL", "2026-01-02", 1, 100),
        tx("buy", "AAPL", "2026/01/02", "abc", "x", "y"),
    ]
    got = js("return [L.compute(D.tx,{close:{}}),L.compute(null,{}),L.compute(D.tx.slice(0,1),{close:{}})]", tx=bad)
    assert len(got[0]["errors"]) >= 9 and got[0]["positions"] == [] and got[0]["totals"] is None
    assert got[1]["errors"] == ["Transactions must be a list."]
    assert got[2]["errors"] and "date must be YYYY-MM-DD" in got[2]["errors"][0]
    shrunk = js("return L.compute([D.one],{close:{}})", one=tx("buy", "AAPL", "2026-01-02", 1, 100))
    assert shrunk["errors"] == [] and shrunk["totals"]["marketValue"] is None
    # empty ledger: zero totals and no return figure
    empty = js("return L.compute([],{close:{}})")
    assert empty["positions"] == [] and empty["lots"] == [] and empty["totals"]["marketValue"] == 0 and empty["totals"]["returnPct"] is None


def test_csv_round_trip_with_quotes_commas_and_newlines():
    txs = [
        tx("buy", "AAPL", "2026-01-05", 10, 100.5, 4.95, 'bought "at the open", first lot'),
        tx("sell", "AAPL", "2026-02-02", 4, 110, 0, "line one\nline two"),
        tx("dividend", "BTC-USD", "2026-02-20", 0.25, 8.5, 0, ""),
    ]
    got = js("const csv=L.toCSV(D.tx),p=L.parseCSV('\\uFEFF'+csv);return {csv,p}", tx=txs)
    assert got["csv"].splitlines()[0] == "Kind,Ticker,Date,Shares,Price,Fee,Note"
    p = got["p"]
    assert p["errors"] == [] and p["rows"] == txs
    plain = js("return L.parseCSV(D.csv)", csv=got["csv"])
    assert plain["errors"] == [] and plain["rows"] == txs


def test_csv_header_aliases_no_header_bad_rows_and_ticker_resolution():
    text = ('\ufeffAction,Symbol,Trade Date,Quantity,Trade Price,Commission,Memo\r\n'
            'buy,BRK-B,2026-01-05,10,"$1,000.50",$4.95,"first, lot"\r\n'
            'Sell,AAPL,2026-02-02,4,1100,2,\r\n'
            'Dividend,BTC,2026-03-01,0.5,2.5,0.15,cash\r\n')
    map_js = "const map=t=>{const m={'BRK-B':'BRK.B','BTC':'BTC-USD',AAPL:'AAPL'};return m[t]||null};"
    got = js(map_js + "return L.parseCSV(D.x,map)", x=text)
    assert got["errors"] == []
    assert got["rows"][0] == {"kind": "buy", "ticker": "BRK.B", "date": "2026-01-05", "shares": 10, "price": 1000.5, "fee": 4.95, "note": "first, lot"}
    assert got["rows"][1]["kind"] == "sell" and got["rows"][1]["ticker"] == "AAPL" and got["rows"][1]["fee"] == 2
    assert got["rows"][2]["ticker"] == "BTC-USD" and got["rows"][2]["shares"] == pytest.approx(.5)
    nohead = js("return L.parseCSV('buy,AAPL,2026-01-05,10,100,1,note\\n# comment\\n\\n')")
    assert nohead["errors"] == [] and nohead["rows"] == [tx("buy", "AAPL", "2026-01-05", 10, 100, 1, "note")]
    bad = js("const map=t=>t==='AAPL'?'AAPL':null;return L.parseCSV(D.x,map)",
             x='Kind,Ticker,Date,Shares,Price,Fee,Note\nBuy,ZZZZ,2026-01-05,10,100,0,\nBuy,AAPL,2026-13-01,10,100,0,\nSell,AAPL,2026-01-06,-2,100,0,\nHold,AAPL,2026-01-07,2,100,-1,x\n')
    assert len(bad["errors"]) == 4 and bad["rows"] == []
    assert "ZZZZ isn't in the data" in bad["errors"][0] and "Row 2" in bad["errors"][0]
    assert "date must be YYYY-MM-DD" in bad["errors"][1] and "shares must be more than 0" in bad["errors"][2]
    assert "kind must be Buy, Sell or Dividend" in bad["errors"][3] and "fee must be 0 or more" in bad["errors"][3]
    missing = js("return L.parseCSV('Kind,Ticker,Date,Price\\nBuy,AAPL,2026-01-05,100')")
    assert missing["rows"] == [] and "CSV needs columns" in missing["errors"][0]
    empty = js("return L.parseCSV('  \\n\\n')")
    assert empty == {"rows": [], "errors": []}


def test_storage_dump_load_and_corrupt_values():
    state = {
        "v": 1, "cur": "b",
        "list": [
            {"id": "a", "name": "My portfolio", "tx": [tx("buy", "AAPL", "2026-01-05", 10, 100, 1, "note")]},
            {"id": "b", "name": "Trading", "tx": [tx("dividend", "SPY", "2026-02-01", 5, 2)]},
        ],
    }
    got = js("const d=L.dump(D.s);return {d,l:L.load(d)}", s=state)
    assert got["l"]["cur"] == "b" and len(got["l"]["list"]) == 2
    assert got["l"]["list"][0]["name"] == "My portfolio" and got["l"]["list"][0]["tx"][0]["shares"] == 10
    assert got["l"]["list"][1]["tx"][0]["kind"] == "dividend"
    x = js("return [L.load('{oops'),L.load(JSON.stringify({v:1})),L.load(''),L.load(JSON.stringify({v:1,cur:'gone',list:[{id:'a',name:'A',tx:[{kind:'buy',ticker:'AAPL',date:'2026-01-05',shares:1,price:2},{kind:'hold',ticker:'AAPL',date:'2026-01-05',shares:1,price:2}]}]}))]")
    assert x[0] is None and x[1] is None and x[2] is None
    assert x[3]["cur"] == "a" and x[3]["list"][0]["tx"] == [{**tx("buy", "AAPL", "2026-01-05", 1, 2), "id": ""}]
    # a ledger with no transactions still round-trips
    empty = js("return L.load(L.dump({v:1,cur:'a',list:[{id:'a',name:'Empty',tx:[]}]}))")
    assert empty == {"v": 1, "cur": "a", "list": [{"id": "a", "name": "Empty", "tx": []}]}


def test_helpers_accept_dollar_signs_and_commas():
    got = js("return [L.toNumber('$1,234.50'),L.toNumber('(12.5)'),L.toNumber('abc'),L.toNumber(''),L.isoDate('2026-02-28'),L.isoDate('2026-02-29'),L.normalizeKind('DIV'),L.normalizeKind('sold')]")
    assert got == [1234.5, -12.5, None, None, True, False, "dividend", "sell"]
