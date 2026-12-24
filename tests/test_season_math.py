"""The Seasonality screen's sums (web/season.js, run in node) checked against separate Python versions."""
import datetime as dt
import json
import os
import pathlib
import subprocess

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = ROOT / "web/season.js"


def js(body: str, **data):
    """Run `body` with S (SEASON.math) and D (data) in node; it returns what to send back."""
    code = f"const S=require({json.dumps(str(JS))});const D=JSON.parse(require('fs').readFileSync(0));const out=(()=>{{{body}}})();console.log(JSON.stringify(out))"
    r = subprocess.run(["node", "-e", code], input=json.dumps(data), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def month_end_date(y: int, m: int) -> str:
    """Last weekday of a calendar month, as ISO text."""
    d = dt.date(y + (m == 12), 1 if m == 12 else m + 1, 1) - dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d.isoformat()


def bars_from_month_returns(start_close: float, start_ym, returns):
    """One bar at each month end from the month before the first return through the last return."""
    y, m = start_ym
    dates, closes, close = [month_end_date(y, m)], [start_close], start_close
    for r in returns:
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        close *= 1 + r
        dates.append(month_end_date(y, m))
        closes.append(close)
    return dates, closes


def test_monthly_returns_use_month_end_and_skip_first_partial_month():
    # January starts mid-month at $50 and ends at $100: that +100% is not a monthly return because there is no December close.
    date = ["2020-01-15", "2020-01-31", "2020-02-28", "2020-03-31", "2020-04-30", "2020-06-30"]
    close = [50.0, 100.0, 110.0, 99.0, 121.0, 130.0]
    got = js("return S.monthlyReturns(D.date, D.close)", date=date, close=close)
    # May is missing, so June is not bridged across the gap
    assert [x["ym"] for x in got] == ["2020-02", "2020-03", "2020-04"]
    assert [x["m"] for x in got] == [1, 2, 3] and [x["y"] for x in got] == [2020] * 3
    assert not any(x["partial"] for x in got)
    want = [110 / 100 - 1, 99 / 110 - 1, 121 / 99 - 1]
    assert np.allclose([x["r"] for x in got], want)
    # the monthly returns compound to the change in month-end close
    assert np.isclose(np.prod([1 + x["r"] for x in got]) - 1, 121 / 100 - 1)


def test_crash_month_and_month_stats():
    # Dec 1985 through Dec 1987, including a 1987-style October crash of -22%
    rets = [0.02, -0.01, 0.03, 0.0, 0.01, -0.02, 0.04, -0.03, 0.01, 0.05, -0.01, 0.02,
            -0.02, 0.01, 0.02, 0.01, -0.01, 0.03, 0.02, -0.02, -0.04, -0.22, 0.05, 0.01]
    dates, closes = bars_from_month_returns(100.0, (1985, 12), rets)
    got = js("const R=S.monthlyReturns(D.date,D.close);return {R,M:S.monthStats(R,10),All:S.monthStats(R,null)}", date=dates, close=closes)
    R = got["R"]
    assert len(R) == 24
    assert np.allclose([x["r"] for x in R], rets)
    assert np.isclose(np.prod([1 + x["r"] for x in R]) - 1, closes[-1] / closes[0] - 1)
    crash = next(x for x in R if x["ym"] == "1987-10")
    assert np.isclose(crash["r"], -0.22)
    assert crash["m"] == 9 and crash["y"] == 1987
    # October has two years: +5% in 1986 and -22% in 1987
    M = got["M"]
    assert len(M) == 12
    oct_ = M[9]
    assert oct_["n"] == 2 and oct_["upCount"] == 1
    assert np.isclose(oct_["upShare"], 0.5)
    assert np.isclose(oct_["avg"], np.mean([0.05, -0.22]))
    assert np.isclose(oct_["median"], np.median([0.05, -0.22]))
    assert np.isclose(oct_["best"], 0.05) and np.isclose(oct_["worst"], -0.22)
    # strongest and weakest calendar months by average
    best = max(M, key=lambda s: s["avg"])
    worst = min(M, key=lambda s: s["avg"])
    assert best["m"] == 6 and np.isclose(best["avg"], 0.03)       # July: +4%, +2%
    assert worst["m"] == 9 and np.isclose(worst["avg"], np.mean([0.05, -0.22]))
    assert got["All"] == M


def test_month_stats_average_median_win_share_and_partial():
    # Ten years of March returns, plus a partial April that must be ignored
    march = [0.10, -0.05, 0.00, 0.20, -0.10, 0.10, 0.05, 0.05, -0.02, 0.12]
    R = [{"ym": f"{2015 + i}-03", "y": 2015 + i, "m": 2, "r": r, "partial": False} for i, r in enumerate(march)]
    R.append({"ym": "2024-04", "y": 2024, "m": 3, "r": 0.99, "partial": True})
    got = js("return {m10:S.monthStats(D.R,10),m5:S.monthStats(D.R,5),all:S.monthStats(D.R,null),text:S.monthStats(D.R,20)}", R=R)
    st = got["m10"][2]
    assert st["n"] == 10
    assert st["upCount"] == 6                                     # zero is not up
    assert np.isclose(st["upShare"], 0.6)
    assert np.isclose(st["avg"], np.mean(march))
    assert np.isclose(st["median"], np.median(march))
    assert np.isclose(st["best"], max(march)) and np.isclose(st["worst"], min(march))
    # the zero and negative months are counted in n and avg, not in upCount
    assert np.isclose(got["m10"][2]["upShare"], sum(r > 0 for r in march) / len(march))
    # partial April is left out everywhere
    assert got["m10"][3]["n"] == 0 and got["all"][3]["n"] == 0 and got["m5"][3]["n"] == 0
    # 5Y ends at the latest complete month (March 2024), so it takes the last five Marches
    s5 = got["m5"][2]
    assert s5["n"] == 5
    assert np.isclose(s5["avg"], np.mean(march[-5:]))
    assert np.isclose(s5["median"], np.median(march[-5:]))
    # asking for longer than the history available gives all of it
    assert got["text"][2]["n"] == 10


def test_current_partial_month_is_marked_and_left_out():
    # December 2025 and January 2026 are complete; February 2026 stops on the 10th
    date = [month_end_date(2025, 12), month_end_date(2026, 1), "2026-02-10"]
    close = [100.0, 110.0, 115.5]
    got = js("const R=S.monthlyReturns(D.date,D.close);return {R,M:S.monthStats(R,10),W:S.weekdayStats(S.dailyReturns(D.date,D.close),R,10),H:S.heatmap(R,10)}", date=date, close=close)
    R = got["R"]
    assert [x["ym"] for x in R] == ["2026-01", "2026-02"]
    assert R[0]["partial"] is False and R[1]["partial"] is True
    assert np.isclose(R[0]["r"], 0.10) and np.isclose(R[1]["r"], 115.5 / 110 - 1)
    # month stats use January only; February is left out
    assert got["M"][0]["n"] == 1 and np.isclose(got["M"][0]["avg"], 0.10)
    assert got["M"][1]["n"] == 0
    # weekday stats also stop at January: only the 30 January close-to-close move counts, a Friday
    W = got["W"]
    assert sum(w["n"] for w in W) == 1 and W[4]["n"] == 1 and np.isclose(W[4]["avg"], 0.10)
    # heatmap marks February as partial and carries its month-to-date return
    row = got["H"][0]
    assert row["y"] == 2026 and row["cells"][0]["partial"] is False and row["cells"][1]["partial"] is True
    assert np.isclose(row["cells"][1]["r"], 115.5 / 110 - 1)


def test_day_of_week_average_and_count():
    # Sparse daily bars across a year-end and month-end: Friday 29 Dec 2023, then January 2024 weekdays and 31 Jan
    date = ["2023-12-29", "2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08", "2024-01-31"]
    close = [99.0, 100.0, 101.0, 100.0, 103.0, 102.0, 104.0, 110.0]
    got = js("const R=S.monthlyReturns(D.date,D.close);return {D:S.dailyReturns(D.date,D.close),W:S.weekdayStats(S.dailyReturns(D.date,D.close),R,10)}", date=date, close=close)
    ds = got["D"]
    assert [x["date"] for x in ds] == date[1:]
    assert [x["wd"] for x in ds] == [1, 2, 3, 4, 5, 1, 3]
    # Monday's return is measured from Friday's close (weekend gap included)
    assert np.isclose(ds[0]["r"], 100 / 99 - 1)
    assert np.isclose(ds[5]["r"], 104 / 102 - 1)
    W = got["W"]
    want = [
        [1, [100 / 99 - 1, 104 / 102 - 1]],               # Monday: 1 Jan, 8 Jan
        [2, [101 / 100 - 1]],                             # Tuesday: 2 Jan
        [3, [100 / 101 - 1, 110 / 104 - 1]],              # Wednesday: 3 Jan, 31 Jan
        [4, [103 / 100 - 1]],                             # Thursday: 4 Jan
        [5, [102 / 103 - 1]],                             # Friday: 5 Jan
    ]
    for got_w, (wd, rs) in zip(W, want):
        assert got_w["wd"] == wd and got_w["n"] == len(rs)
        assert np.isclose(got_w["avg"], np.mean(rs))
        assert np.isclose(got_w["upShare"], sum(r > 0 for r in rs) / len(rs))
        assert got_w["upCount"] == sum(r > 0 for r in rs)


def test_heatmap_years_and_decode():
    # 12 years of monthly returns (2014-01 through 2025-12); the last 10 years are 2016-2025, newest first
    rets = [0.01 if m % 2 else -0.01 for m in range(144)]
    date, close = bars_from_month_returns(100.0, (2013, 12), rets)
    got = js("const R=S.monthlyReturns(D.date,D.close);return {H10:S.heatmap(R,10),Hall:S.heatmap(R,null)}", date=date, close=close)
    H10 = got["H10"]
    assert [r["y"] for r in H10] == list(range(2025, 2015, -1))
    assert np.isclose(H10[0]["cells"][0]["r"], -0.01) and np.isclose(H10[0]["cells"][3]["r"], 0.01)
    assert [r["y"] for r in got["Hall"]] == list(range(2025, 2013, -1))
    # decode gaps in days into ISO dates
    dec = js("return S.decode(D.j)", j={"d0": "2024-01-02", "d": [0, 1, 3], "o": [1, 1, 1], "h": [1, 1, 1], "l": [1, 1, 1], "c": [1, 2, 3], "u": [1, 2, 3]})
    assert dec["date"] == ["2024-01-02", "2024-01-03", "2024-01-06"]
    assert dec["c"] == [1, 2, 3]


def make_month_returns(start_y: int, start_m: int, rets, partial_last: bool = False, mtd_last: bool = False):
    """Monthly return records as monthlyReturns gives them, for tests of the statistics."""
    out, y, m = [], start_y, start_m
    for r in rets:
        out.append({"ym": f"{y}-{m:02d}", "y": y, "m": m - 1, "r": float(r), "date": month_end_date(y, m), "partial": False})
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    if out and partial_last:
        out[-1]["partial"] = True
        out[-1]["mtd"] = mtd_last
    return out


def test_incomplete_tracks_holidays_weekends_and_leap_years():
    cases = {
        "2024-03-28": False,   # Thursday before Good Friday; March 2024 ends on Sunday
        "2024-03-27": True,    # Thursday 28 is still a trading day
        "2021-05-28": False,   # Friday before Memorial Day; May ends on that Monday holiday
        "2021-05-27": True,
        "2025-08-29": False,   # Friday; August ends on Sunday
        "2025-12-24": True,    # Christmas is next day, but 26 and 29-31 are trading days
        "2024-02-28": True,    # leap year: 29 February is a Thursday trading day
        "2024-02-29": False,
        "2023-02-28": False,
        "2025-12-31": False,
        "not-a-date": False,
    }
    got = js("const o={};for(const d of D.ds)o[d]=S.incomplete(d);return o", ds=list(cases))
    assert got == cases


def test_monthly_returns_unsorted_duplicate_and_bad_prices():
    # Unsorted input, a repeated 31 January where the later close wins, a duplicate date, and an invalid zero close in April.
    date = ["2020-02-28", "2020-01-15", "2020-01-31", "2020-01-31", "not-a-date", "2020-03-31", "2020-04-30"]
    close = [110.0, 50.0, 99.0, 100.0, 500.0, 121.0, 0.0]
    got = js("return S.monthlyReturns(D.date,D.close)", date=date, close=close)
    assert [x["ym"] for x in got] == ["2020-02", "2020-03"]
    assert np.allclose([x["r"] for x in got], [110 / 100 - 1, 121 / 110 - 1])
    assert not any(x["partial"] for x in got)

    # A zero or NaN month-end close removes that month; the next month is not bridged across the gap.
    dates = ["2020-01-31", "2020-02-28", "2020-03-31", "2020-04-30", "2020-05-29"]
    for bad in (0.0, None, -5.0):
        got = js("return S.monthlyReturns(D.date,D.close)", date=dates, close=[100.0, 110.0, bad, 132.0, 145.0])
        assert [x["ym"] for x in got] == ["2020-02", "2020-05"]
        assert np.allclose([x["r"] for x in got], [0.10, 145 / 132 - 1])
    # All bad dates or all bad prices: no returns, nothing bridged.
    assert js("return S.monthlyReturns(D.date,D.close)", date=["bad"], close=[100]) == []
    assert js("return S.monthlyReturns(D.date,D.close)", date=dates[:2], close=[100.0, 0.0]) == []


def test_partial_month_detection_holidays_stale_data_and_single_month():
    # March 2024 last trading day is Thursday 28 March (Good Friday 29 March, weekend 30-31): complete.
    got = js("const R=S.monthlyReturns(D.date,D.close,'2024-03-28');return {R,I:S.incomplete('2024-03-28')}", date=["2024-02-29", "2024-03-28"], close=[100.0, 110.0])
    assert got["I"] is False
    assert len(got["R"]) == 1 and got["R"][0]["partial"] is False and got["R"][0]["mtd"] is False
    assert np.isclose(got["R"][0]["r"], 0.10)

    # May 2021 last trading day is Friday 28 May, because Monday 31 May is Memorial Day.
    got = js("return S.monthlyReturns(D.date,D.close)", date=["2021-04-30", "2021-05-28"], close=[100.0, 110.0])
    assert got[0]["partial"] is False and np.isclose(got[0]["r"], 0.10)

    # Data to Christmas Eve 2025 is a partial December: 26 and 29-31 are trading days. MTD only in December 2025.
    got = js("return {a:S.monthlyReturns(D.date,D.close,'2025-12-24'),b:S.monthlyReturns(D.date,D.close,'2026-01-05'),c:S.monthlyReturns(D.date,D.close)}",
             date=["2025-11-28", "2025-12-24"], close=[100.0, 110.0])
    for R in (got["a"], got["b"], got["c"]):
        assert len(R) == 1 and R[0]["partial"] is True
    assert got["a"][0]["mtd"] is True
    assert got["b"][0]["mtd"] is False and got["c"][0]["mtd"] is False

    # Stale data: months after the latest bar; the final incomplete month is partial, not MTD, and is left out of every average.
    date, close = bars_from_month_returns(100.0, (2025, 11), [0.01] * 8)   # Nov 2025 .. Jul 2026 month ends
    date.append("2026-08-12")
    close.append(close[-1] * 1.05)
    got = js("const R=S.monthlyReturns(D.date,D.close,'2026-12-24');const Dd=S.dailyReturns(D.date,D.close);return {R,M:S.monthStats(R,10),W:S.weekdayStats(Dd,R,10),H:S.heatmap(R,10),Sum:S.windowSummary(R,10)}",
             date=date, close=close)
    aug = got["R"][-1]
    assert aug["ym"] == "2026-08" and aug["partial"] is True and aug["mtd"] is False
    assert got["M"][7]["n"] == 0 and got["M"][7]["avg"] is None
    assert got["Sum"]["to"] == "2026-07" and got["Sum"]["months"] == 8
    assert np.isclose(got["Sum"]["best"]["r"], max(x["r"] for x in got["R"] if not x["partial"]))
    assert sum(w["n"] for w in got["W"]) == 8   # one daily return for each complete month, none from the partial August
    h = got["H"][0]
    assert h["y"] == 2026 and h["cells"][7]["partial"] is True and h["cells"][7]["mtd"] is False
    # same data as of August: the partial month is MTD
    got = js("return S.monthlyReturns(D.date,D.close,'2026-08-20')", date=date, close=close)
    assert got[-1]["mtd"] is True

    # Single month on file: no monthly return at all, no heatmap row, empty stats and summary.
    got = js("const R=S.monthlyReturns(D.date,D.close);return {R,H:S.heatmap(R,10),M:S.monthStats(R,10),Sum:S.windowSummary(R,10),E:S.extremes(S.monthStats(R,10),0)}",
             date=["2026-02-10"], close=[100.0])
    assert got["R"] == [] and got["H"] == []
    assert all(m["n"] == 0 and m["avg"] is None for m in got["M"])
    assert got["Sum"]["months"] == 0 and got["Sum"]["enough"] is False
    assert got["E"]["best"] is None and got["E"]["worst"] is None


def test_month_stats_sd_margin_median_and_window_summary():
    vals = [0.10, -0.05, 0.00, 0.20, -0.10, 0.10, 0.05, 0.05, -0.02, 0.12]
    R = [{"ym": f"{2015 + i}-03", "y": 2015 + i, "m": 2, "r": r, "partial": False} for i, r in enumerate(vals)]
    got = js("return {m:S.monthStats(D.R,10),all:S.monthStats(D.R,null),sum:S.windowSummary(D.R,10)}", R=R)
    st = got["m"][2]
    assert st["n"] == 10
    assert np.isclose(st["sd"], np.std(vals, ddof=1))
    assert np.isclose(st["se"], np.std(vals, ddof=1) / np.sqrt(10))
    assert np.isclose(st["avg"], np.mean(vals)) and np.isclose(st["median"], np.median(vals))
    assert got["m"][0]["n"] == 0 and got["m"][0]["sd"] is None and got["m"][0]["se"] is None
    # One observation: no standard deviation or margin (dash on the page), not zero.
    one = [{"ym": "2024-05", "y": 2024, "m": 4, "r": 0.07, "partial": False}]
    got1 = js("return S.monthStats(D.R,10)", R=one)
    assert got1[4]["n"] == 1 and got1[4]["sd"] is None and got1[4]["se"] is None and np.isclose(got1[4]["avg"], 0.07)
    # Window summary over all 10 March observations: average, median, spread, up/down split, best and worst.
    sm = got["sum"]
    assert sm["months"] == 10 and sm["enough"] is False
    assert np.isclose(sm["avg"], np.mean(vals)) and np.isclose(sm["median"], np.median(vals))
    assert np.isclose(sm["sd"], np.std(vals, ddof=1)) and np.isclose(sm["se"], np.std(vals, ddof=1) / np.sqrt(10))
    assert sm["upCount"] == 6 and np.isclose(sm["upShare"], 0.6)
    assert np.isclose(sm["upAvg"], np.mean([v for v in vals if v > 0]))
    assert np.isclose(sm["downAvg"], np.mean([v for v in vals if v < 0]))
    assert np.isclose(sm["best"]["r"], max(vals)) and sm["best"]["ym"] == "2018-03"
    assert np.isclose(sm["worst"]["r"], min(vals)) and sm["worst"]["ym"] == "2019-03"
    # All positive or all negative: the missing side is null, never zero.
    pos = make_month_returns(2020, 1, [0.01] * 12)
    gotp = js("return S.windowSummary(D.R,null)", R=pos)
    assert gotp["upAvg"] is not None and gotp["downAvg"] is None and gotp["upCount"] == 12


def test_minimum_sample_for_strongest_and_weakest_month():
    # Two complete years: enough is false and no strongest/weakest claim is selected.
    rets2 = [(-1 if (i % 12) == 0 else (1 if (i % 12) == 1 else (i % 5 - 2) * 0.01)) for i in range(24)]
    R2 = make_month_returns(2022, 1, rets2)
    got = js("const st=S.monthStats(D.R,10);const info=S.windowInfo(D.R,10);return {st,info,sum:S.windowSummary(D.R,10),ex:S.extremes(st,info.months)}", R=R2)
    assert got["sum"]["enough"] is False
    assert got["sum"]["months"] == 24
    assert got["ex"]["best"] is None and got["ex"]["worst"] is None
    # Three complete years: enough is true, every month has 3 observations, and the extreme months are found.
    rets3 = (rets2 * 2)[:36]
    R3 = make_month_returns(2020, 1, rets3)
    got = js("const st=S.monthStats(D.R,10);const info=S.windowInfo(D.R,10);return {st,info,sum:S.windowSummary(D.R,10),ex:S.extremes(st,info.months)}", R=R3)
    assert got["sum"]["enough"] is True and all(m["n"] == 3 for m in got["st"])
    means = [np.mean(rets3[i::12]) for i in range(12)]
    assert got["ex"]["best"]["m"] == int(np.argmax(means)) and got["ex"]["worst"]["m"] == int(np.argmin(means))
    # Four years with two January observations missing: January has only 2 observations, so it is not a candidate
    # even though its two returns are huge; the history overall is still long enough (46 months).
    R4 = make_month_returns(2016, 1, [0.0] * 48)
    for i, x in enumerate(R4):
        if x["m"] == 0:
            x["r"] = 0.50 if x["y"] in (2017, 2018) else -0.01
        elif x["m"] == 1:
            x["r"] = 0.02
        elif x["m"] == 2:
            x["r"] = -0.02
        else:
            x["r"] = ((i % 7) - 3) * 0.005
    R4 = [x for x in R4 if not (x["m"] == 0 and x["y"] in (2016, 2019))]
    got = js("const st=S.monthStats(D.R,null);const info=S.windowInfo(D.R,null);return {jan:st[0],ex:S.extremes(st,info.months),sum:S.windowSummary(D.R,null)}", R=R4)
    assert got["jan"]["n"] == 2 and np.isclose(got["jan"]["avg"], 0.50)
    assert got["sum"]["enough"] is True and got["sum"]["months"] == 46
    assert got["ex"]["best"]["m"] == 1 and got["ex"]["worst"]["m"] == 2


def test_window_info_5_10_20_all_and_partial_exclusion():
    rets = [((i * 7) % 11 - 5) / 100 for i in range(144)]   # Jan 2014 .. Dec 2025, 12 years
    R = make_month_returns(2014, 1, rets)
    R.append({"ym": "2026-01", "y": 2026, "m": 0, "r": 0.99, "partial": True, "mtd": True, "date": "2026-01-20"})
    got = js("return {w5:S.windowInfo(D.R,5),w10:S.windowInfo(D.R,10),w20:S.windowInfo(D.R,20),wall:S.windowInfo(D.R,null),s5:S.windowSummary(D.R,5),s20:S.windowSummary(D.R,20),m5:S.monthStats(D.R,5),m20:S.monthStats(D.R,20),ex:S.extremes(S.monthStats(D.R,20),S.windowInfo(D.R,20).months)}", R=R)
    w5, w10, w20, wall = got["w5"], got["w10"], got["w20"], got["wall"]
    assert (w5["from"], w5["to"], w5["months"], w5["fellBack"], w5["historyShort"]) == ("2021-01", "2025-12", 60, False, False)
    assert (w10["from"], w10["to"], w10["months"], w10["fellBack"]) == ("2016-01", "2025-12", 120, False)
    assert (w20["from"], w20["to"], w20["months"], w20["fellBack"], w20["historyShort"], w20["startYear"]) == ("2006-01", "2025-12", 144, True, True, 2014)
    assert (wall["from"], wall["to"], wall["months"], wall["requestedYears"], wall["fellBack"]) == ("2014-01", "2025-12", 144, None, False)
    assert got["s5"]["months"] == 60 and not np.isclose(got["s5"]["avg"], 0.99) and got["s5"]["enough"] is True
    assert got["s20"]["months"] == 144 and got["s20"]["enough"] is True
    assert got["ex"]["best"] is not None and got["ex"]["worst"] is not None
    # January 2026 (partial, +99%) never enters the averages, even in All.
    assert got["m5"][0]["n"] == 5 and got["m20"][0]["n"] == 12
    assert got["s20"]["from"] == "2006-01" and got["s20"]["first"] == "2014-01" and got["s20"]["to"] == "2025-12"
    # Window boundaries: the 5-year range is 60 complete months ending at the last complete month.
    assert js("return S.range(S.windowInfo ? D.R : D.R,5)", R=R) == {"from": "2021-01", "to": "2025-12"}
    # A missing month inside the window shortens the count and marks fellBack but not historyShort.
    Rgap = [x for x in R if x["ym"] != "2023-06"]
    g = js("return S.windowInfo(D.R,5)", R=Rgap)
    assert g["months"] == 59 and g["fellBack"] is True and g["historyShort"] is False and g["from"] == "2021-01"


def test_heatmap_missing_cells_and_partial_rows():
    rets = [0.01 if (i % 3) else -0.01 for i in range(120)]   # Jan 2016 .. Dec 2025
    R = make_month_returns(2016, 1, rets)
    R = [x for x in R if x["ym"] != "2020-02"]                # one missing month
    R.append({"ym": "2026-01", "y": 2026, "m": 0, "r": 0.04, "partial": True, "mtd": True, "date": "2026-01-15"})
    got = js("return {h10:S.heatmap(D.R,10),h5:S.heatmap(D.R,5),h20:S.heatmap(D.R,20),hall:S.heatmap(D.R,null)}", R=R)
    h10 = got["h10"]
    assert h10[0]["y"] == 2026 and h10[-1]["y"] == 2016
    assert h10[0]["cells"][0]["partial"] is True and h10[0]["cells"][0]["mtd"] is True and np.isclose(h10[0]["cells"][0]["r"], 0.04)
    assert h10[0]["cells"][1] is None                                    # future months of the partial year: no data
    row2020 = next(r for r in h10 if r["y"] == 2020)
    assert row2020["cells"][1] is None and row2020["cells"][0] is not None  # missing February is null, not bridged
    row2025 = next(r for r in h10 if r["y"] == 2025)
    assert row2025["cells"][11]["partial"] is False and row2025["cells"][11]["mtd"] is False
    # 5Y rows span the complete 5 years plus the current partial year.
    assert [r["y"] for r in got["h5"]] == [2026, 2025, 2024, 2023, 2022, 2021]
    # Asking for more years than on file shows every year from the first return year.
    assert [r["y"] for r in got["h20"]] == list(range(2026, 2015, -1))
    assert got["hall"] == got["h20"]


def test_monthly_drawdowns_within_months():
    date = ["2020-02-03", "2020-01-02", "2020-01-03", "2020-01-06", "2020-01-07", "2020-01-08", "2020-01-09",
            "2020-02-28", "2020-03-02", "2020-03-03", "2020-01-07", "2020-02-04"]
    close = [90.0, 100.0, 110.0, 99.0, 105.0, 88.0, 0.0, 95.0, 50.0, 60.0, 105.0, None]
    got = js("return S.monthlyDrawdowns(D.date,D.close)", date=date, close=close)
    # Jan: peak 110 on 3 Jan, trough 88 on 8 Jan; duplicate 7 Jan latest close 105; zero on 9 Jan ignored.
    jan = next(x for x in got if x["ym"] == "2020-01")
    assert np.isclose(jan["dd"], 88 / 110 - 1)
    assert jan["peakDate"] == "2020-01-03" and jan["troughDate"] == "2020-01-08"
    # Feb: 90 on 3 Feb rises to 95 on 28 Feb, so no fall after a high; dd 0 at the high
    feb = next(x for x in got if x["ym"] == "2020-02")
    assert np.isclose(feb["dd"], 0.0) and feb["peakDate"] == "2020-02-28" and feb["troughDate"] == "2020-02-28"
    # Mar: rises 50 -> 60, no fall; a one-bar month would be skipped
    mar = next(x for x in got if x["ym"] == "2020-03")
    assert np.isclose(mar["dd"], 0.0)
    assert js("return S.monthlyDrawdowns(['2024-01-02'],[100])", ) == []
    # A missing/duplicate date doesn't break sorting.
    assert [x["ym"] for x in got] == ["2020-01", "2020-02", "2020-03"]


def test_decode_and_split_adjusted_monthly_returns():
    # decode reads gaps in days into dates and carries the split-adjusted close c (not the unadjusted u).
    dec = js("return S.decode(D.j)", j={"d0": "2020-01-31", "d": [0, 28], "o": [1, 1], "h": [1, 1], "l": [1, 1], "c": [50.0, 55.0], "u": [100.0, 55.0], "v": [1, 1]})
    assert dec["date"] == ["2020-01-31", "2020-02-28"]
    assert np.allclose(dec["c"], [50.0, 55.0])
    got = js("return S.monthlyReturns(D.d,D.c)", d=dec["date"], c=dec["c"])
    assert len(got) == 1 and np.isclose(got[0]["r"], 0.10)   # split-adjusted +10%, not the raw -45%


def test_daily_returns_unsorted_duplicate_and_bad_values():
    date = ["2024-01-08", "2024-01-05", "2024-01-05", "2024-01-09", "2024-01-10"]
    close = [110.0, 99.0, 100.0, 0.0, 121.0]
    got = js("return S.dailyReturns(D.date,D.close)", date=date, close=close)
    # Sorted: Fri 5 Jan 100 (later duplicate), Mon 8 Jan 110 (+10%, from Friday), Tue 9 Jan invalid removed,
    # Wed 10 Jan 121 measured from the last valid close (Mon 8 Jan) = +10%.
    assert [x["date"] for x in got] == ["2024-01-08", "2024-01-10"]
    assert [x["wd"] for x in got] == [1, 3]
    assert np.allclose([x["r"] for x in got], [0.10, 0.10])
    # Weekend bars are not weekdays; all finite, no NaN/Infinity from bad prices.
    wk = js("return S.dailyReturns(['2024-01-06','2024-01-08'],[100,110])")
    assert len(wk) == 1 and wk[0]["date"] == "2024-01-08" and wk[0]["wd"] == 1 and np.isclose(wk[0]["r"], 0.1)


def test_timezone_independent_month_ends_and_weekdays():
    data = {
        "date": ["2024-02-29", "2024-03-28", "2024-03-29", "2024-04-01", "2024-04-30"],
        "close": [100.0, 110.0, 111.0, 112.0, 121.0],
        "ds": ["2024-02-28", "2024-03-28", "2024-03-29", "2021-05-28"],
    }
    code = (
        f"const S=require({json.dumps(str(JS))});"
        "const D=JSON.parse(require('fs').readFileSync(0));"
        "const R=S.monthlyReturns(D.date,D.close,'2024-03-29');"
        "const Dd=S.dailyReturns(D.date,D.close);"
        "const I=Object.fromEntries(D.ds.map(d=>[d,S.incomplete(d)]));"
        "console.log(JSON.stringify({R,Dd,I}));"
    )
    outs = []
    for tz in ("UTC", "America/New_York", "Asia/Tokyo", "Pacific/Kiritimati"):
        r = subprocess.run(["node", "-e", code], input=json.dumps(data), capture_output=True, text=True, env={**os.environ, "TZ": tz})
        assert r.returncode == 0, r.stderr
        outs.append(json.loads(r.stdout))
    assert all(o == outs[0] for o in outs)
    got = outs[0]
    assert [x["ym"] for x in got["R"]] == ["2024-03", "2024-04"]
    assert got["R"][0]["partial"] is False and got["R"][1]["partial"] is False
    # 2024-03-29 is Good Friday; 2024-03-28 is the last trading day of March 2024.
    assert got["I"]["2024-03-28"] is False and got["I"]["2024-03-29"] is False
    assert got["I"]["2024-02-28"] is True and got["I"]["2021-05-28"] is False
    # 29 Feb 2024 is a Thursday, 1 Apr 2024 a Monday; 28 Mar 2024 a Thursday.
    assert [x["wd"] for x in got["Dd"]] == [4, 5, 1, 2]
