"""How Sharadar's EVENTS rows become the filings list on the Lookup page: one row per form, and 8.01 only when nothing more specific was filed."""
import importlib.util
import pathlib

import pandas as pd

spec = importlib.util.spec_from_file_location("bsp", pathlib.Path(__file__).resolve().parents[1] / "scripts" / "build_stock_pages.py")
bsp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bsp)


def rows(*codes):
    return bsp.filings(pd.DataFrame({"date": pd.to_datetime(["2026-01-05"] * len(codes)), "eventcodes": list(codes)}))


def test_other_event_alone_stays():
    assert [(f, c) for _, f, c in rows("81|91")] == [("8-K", ["81"])]


def test_other_event_dropped_beside_a_specific_item():
    assert [(f, c) for _, f, c in rows("81|22|91")] == [("8-K", ["22"])]


def test_ownership_and_late_notices_are_their_own_forms():
    assert [(f, c) for _, f, c in rows("34|81", "35", "36")] == [("13G", ["34"]), ("8-K", ["81"]), ("13D", ["35"]), ("NT", ["36"])]


def test_unknown_codes_and_exhibits_alone_make_no_row():
    assert rows("91", "99") == []


def test_every_code_has_plain_words():
    assert all(bsp.CODES[c] for c in bsp.CODES) and set(bsp.FORMS) <= set(bsp.CODES) and bsp.ALARM <= set(bsp.CODES)


def test_notable_keeps_the_market_s_flagged_filings_only():
    c = {"BIG": {"cap": 5e9, "events": [["2026-12-20", ["Changed auditor"], True, "8-K"], ["2026-12-19", ["Results released"], False, "8-K"],
                                        ["2026-12-18", [bsp.CODES["35"]], False, "13D"], ["2026-01-01", ["Changed auditor"], True, "8-K"]]},
         "TINY": {"cap": 1e7, "events": [["2026-12-20", ["Changed auditor"], True, "8-K"]]}}
    assert [r[:3] for r in bsp.notable(c, "2026-12-22")] == [["2026-12-20", "BIG", "8-K"], ["2026-12-18", "BIG", "13D"]]


def test_notable_carries_the_filing_link_when_it_has_one():
    url = bsp.filing_url("123", "0000123-26-000001")
    c = {"BIG": {"cap": 5e9, "events": [["2026-12-20", ["Changed auditor"], True, "8-K", url], ["2026-12-19", ["Results released"], False, "8-K"]]}}
    rows = bsp.notable(c, "2026-12-22")
    assert rows == [["2026-12-20", "BIG", "8-K", ["Changed auditor"], url]]          # the unflagged results row is left out, link or not
