"""Print-level option tape: classification of real OPRA prints, flow aggregation, and the hit-rate study."""
import importlib.util
import pathlib

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tape", ROOT / "stockapp" / "tape.py")
tape = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tape)


def _frame(rows):
    df = pd.DataFrame(rows)
    df["ts"] = pd.to_datetime(df["ts"], format="mixed")
    df["canceled"] = df.get("canceled", False)
    df["flags"] = None
    return df


def test_condition_vocabulary_is_ours_not_the_vendors():
    allowed = {"auto", "iso", "auction", "cross", "floor", "spread-leg", "spread-leg-equity",
               "reopening", "late", "out-of-sequence", "cancel", "unknown"}
    assert set(tape.CONDITION.values()) <= allowed


def test_contract_id_parses_to_underlying_expiry_strike():
    p = tape.contract_parts("SPY251218C00687000")
    assert p == {"underlying": "SPY", "expiry": tape.dt.date(2025, 12, 18), "kind": "C", "strike": 687.0}
    assert tape.contract_parts("QQQ251219P00450000")["kind"] == "P"
    assert tape.contract_parts("nonsense") is None


def test_side_comes_from_the_quote_not_from_the_print():
    df = _frame([
        # at the ask -> buy; at the bid -> sell; strictly inside -> unknown
        {"ts": "2025-12-05 15:00:00", "underlying": "SPY", "contract": "SPY251218C00687000", "price": 3.30,
         "size": 5, "exchange": "XCBO", "condition": "auto", "bid": 3.20, "ask": 3.30, "spot": 100.0,
         "oi": 100.0, "size2": 0},
        {"ts": "2025-12-05 15:00:01", "underlying": "SPY", "contract": "SPY251218C00687000", "price": 3.20,
         "size": 5, "exchange": "XCBO", "condition": "auto", "bid": 3.20, "ask": 3.30, "spot": 100.0,
         "oi": 100.0},
        {"ts": "2025-12-05 15:00:02", "underlying": "SPY", "contract": "SPY251218C00687000", "price": 3.25,
         "size": 5, "exchange": "XCBO", "condition": "auto", "bid": 3.20, "ask": 3.30, "spot": 100.0,
         "oi": 100.0},
        # a spread leg carries no direction even when it prints at the ask
        {"ts": "2025-12-05 15:00:03", "underlying": "SPY", "contract": "SPY251218C00687000", "price": 3.30,
         "size": 5, "exchange": "XCBO", "condition": "mlet", "bid": 3.20, "ask": 3.30, "spot": 100.0,
         "oi": 100.0},
    ])
    out = tape.classify(df)
    assert list(out["side"]) == ["buy", "sell", "unknown", "unknown"]
    assert list(out["cond"]) == ["auto", "auto", "auto", "spread-leg"]


def test_sweep_block_and_split_are_told_apart():
    rows = [
        # two exchanges in the same second on the same side -> sweep
        {"ts": "2025-12-05 15:00:00", "underlying": "SPY", "contract": "SPY251218C00687000", "price": 3.30,
         "size": 5, "exchange": "XCBO", "condition": "auto", "bid": 3.20, "ask": 3.30, "spot": 100.0, "oi": 100.0},
        {"ts": "2025-12-05 15:00:00.400", "underlying": "SPY", "contract": "SPY251218C00687000", "price": 3.30,
         "size": 5, "exchange": "ARCO", "condition": "auto", "bid": 3.20, "ask": 3.30, "spot": 100.0, "oi": 100.0},
        # one print of 200 contracts at $60 -> block
        {"ts": "2025-12-05 15:05:00", "underlying": "NVDA", "contract": "NVDA251218P00150000", "price": 60.0,
         "size": 200, "exchange": "XCBO", "condition": "auto", "bid": 59.9, "ask": 60.1, "spot": 100.0, "oi": 100.0},
        # two prints one second apart, same contract, one exchange -> split
        {"ts": "2025-12-05 15:10:00", "underlying": "AAPL", "contract": "AAPL251218C00250000", "price": 1.10,
         "size": 7, "exchange": "XCBO", "condition": "auto", "bid": 1.0, "ask": 1.10, "spot": 100.0, "oi": 100.0},
        {"ts": "2025-12-05 15:10:00.700", "underlying": "AAPL", "contract": "AAPL251218C00250000", "price": 1.10,
         "size": 9, "exchange": "XCBO", "condition": "auto", "bid": 1.0, "ask": 1.10, "spot": 100.0, "oi": 100.0},
        # an ISO condition alone is a sweep
        {"ts": "2025-12-05 15:20:00", "underlying": "MSFT", "contract": "MSFT251218C00500000", "price": 2.0,
         "size": 3, "exchange": "XCBO", "condition": "isoi", "bid": 1.9, "ask": 2.0, "spot": 100.0, "oi": 100.0},
    ]
    out = tape.classify(_frame(rows))
    assert list(out["kind"]) == ["sweep", "sweep", "block", "split", "split", "sweep"]


def test_flow_summary_nets_buys_against_sells_by_side():
    rows = [
        {"ts": "2025-12-05 15:00:00", "underlying": "AAA", "contract": "AAA251218C00100000", "price": 2.0,
         "size": 100, "exchange": "XCBO", "condition": "auto", "bid": 1.9, "ask": 2.0, "spot": 100.0, "oi": 100.0},
        {"ts": "2025-12-05 15:00:01", "underlying": "AAA", "contract": "AAA251218C00100000", "price": 1.9,
         "size": 50, "exchange": "XCBO", "condition": "auto", "bid": 1.9, "ask": 2.0, "spot": 100.0, "oi": 100.0},
        {"ts": "2025-12-05 15:00:02", "underlying": "AAA", "contract": "AAA251218P00090000", "price": 1.0,
         "size": 100, "exchange": "XCBO", "condition": "auto", "bid": 0.9, "ask": 1.0, "spot": 100.0, "oi": 100.0},
    ]
    f = tape.flow_summary(tape.classify(_frame(rows)))
    assert f.loc["AAA", "buy_call"] == 20000.0 and f.loc["AAA", "sell_call"] == 9500.0
    assert f.loc["AAA", "call_net"] == 10500.0
    assert f.loc["AAA", "put_net"] == 10000.0         # put_net is buy - sell, so a bought put is positive
    assert f.loc["AAA", "net"] == 10500.0 - 10000.0   # net = call_net - put_net, puts are a negative claim


def test_evaluate_reports_base_rate_and_drops_missing_outcomes():
    # spot rises through the window, so a bought call is a hit and a sold call is a miss
    rows = []
    for i, (t, spot) in enumerate([("15:00:00", 100.0), ("15:15:00", 101.0), ("15:30:00", 102.0)]):
        rows.append({
            "ts": f"2025-12-05 {t}", "underlying": "AAA", "contract": "AAA251218C00100000",
            "price": 2.0, "size": 1000, "exchange": "XCBO", "condition": "auto", "bid": 1.9, "ask": 2.0,
            "spot": spot, "oi": 100.0,
        })
    out = tape.evaluate(tape.classify(_frame(rows)), horizons=(900,), min_premium=100_000)
    r = out[0]
    assert r["events"] == 3 and r["with_outcome"] == 2   # the last print has no price left to read
    assert r["base_rate"] == 1.0            # both are buys and the underlying rose
    assert r["buckets"][0]["n"] == 2


def test_flow_page_reads_the_same_file_the_build_writes():
    root = ROOT.parent if ROOT.name == "tests" else ROOT
    html = (root / "web" / "flow.html").read_text()
    js = (root / "web" / "flow.js").read_text()
    assert "flow.js" in html and 'href="flow.html"' in html
    assert 'stock-data/flow.json' in js
    # the fields the page reads must be the ones scripts/build_tape.py writes
    build = (root / "scripts" / "build_tape.py").read_text()
    for key in ("callNet", "putNet", "gross", "prints", "flag", "study", "buckets"):
        assert f'"{key}"' in build and key in js, key


def test_flow_page_is_in_the_nav_of_every_page():
    root = ROOT.parent if ROOT.name == "tests" else ROOT
    ui = (root / "web" / "ui.js").read_text()
    assert 'flow.html' in ui and '"flow.html"' in ui
