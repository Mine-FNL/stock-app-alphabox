"""The Seasonality screen's sums (web/season.js, run in node) checked against separate Python versions."""
import datetime as dt
import json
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
