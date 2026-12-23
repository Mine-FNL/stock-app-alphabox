"""The quick ways scripts/build_stock_pages.py works must give what the plain pandas ways give."""
import json
import pathlib
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import build_stock_pages as pages  # noqa: E402

DAY = pd.Timestamp


def accounts():
    ends = [DAY("2024-03-31"), DAY("2024-06-30"), DAY("2024-06-30"), DAY("2024-12-31"), DAY("2025-03-31")]
    return pd.DataFrame({"ticker": "A", "dimension": ["ART", "ART", "ART", "ARQ", "ART"], "date": [e + pd.Timedelta(days=n) for e, n in zip(ends, (40, 90, 40, 45, 40))],
                         "reportperiod": ends, "revenue": [1.0, 3.0, 2.0, np.nan, 5.0], "fiscalperiod": ["a", "c", "b", "d", None]}).iloc[[4, 1, 0, 3, 2]]


def test_reports_are_what_pandas_gives():
    f = accounts()
    plain = {d: g.sort_values(["reportperiod", "date"]).drop_duplicates("reportperiod", keep="last").to_dict("records") for d, g in f.groupby("dimension")}
    same = lambda rows: [{k: None if pd.isna(v) else v for k, v in r.items()} for r in rows]
    got = pages.reports(f)
    assert {d: same(x) for d, x in got.items()} == {d: same(x) for d, x in plain.items()}
    assert [r["revenue"] for r in got["ART"]] == [1.0, 3.0, 5.0]             # the later filing for June


def test_year_ago_report_is_the_nearest_one():
    rows = [{"reportperiod": d} for d in pd.to_datetime(sorted({f"{y}-{m}-28" for y in range(2019, 2026) for m in ("02", "05", "08", "11")} - {"2023-05-28", "2022-11-28"}))]
    for end in pd.date_range("2018-06-01", "2027-01-01", freq="17D"):
        for back in (365, 1096):
            best = min(rows, key=lambda r: abs((end - r["reportperiod"]).days - back))
            assert pages.at(rows, end, back) == (best if abs((end - best["reportperiod"]).days - back) <= 45 else None)
    assert pages.at([], DAY("2025-01-01"), 365) is None


def test_bars_are_written_as_clean_would_write_them(tmp_path, monkeypatch):
    rng = np.random.default_rng(1)
    n = 400
    d = pd.DataFrame({"ticker": ["B"] * n + ["A"] * n, "date": [f"{x:%Y-%m-%d}" for x in pd.bdate_range("2020-01-01", periods=n)] * 2})
    for k in ("open", "high", "low", "close", "closeunadj"):
        d[k] = (10 ** rng.uniform(-3, 6, 2 * n)).astype("float32")
    d["volume"] = rng.uniform(0, 1e9, 2 * n).astype("float32")
    d.loc[5, "open"], d.loc[9, "volume"], d.loc[11, "closeunadj"] = np.nan, np.nan, np.nan
    d.sample(frac=1, random_state=1).to_parquet(tmp_path / "bars.parquet")
    monkeypatch.setattr(pages, "DATA", tmp_path)
    assert pages.write_bars(tmp_path, ["A", "B"]) == 2 and pages.write_bars(tmp_path, ["NONE"]) == 0
    for t, g in d.groupby("ticker"):
        g = g.dropna(subset=["open", "high", "low", "close"])
        r = lambda k: [None if x != x else round(x, 2) if x >= 1 else float(np.round(x, 4)) for x in g[k].astype(float).tolist()]
        days = pd.to_datetime(g.date)
        want = {"d0": g.date.iloc[0], "d": [0] + days.diff().dt.days.iloc[1:].astype(int).tolist(), "o": r("open"), "h": r("high"), "l": r("low"), "c": r("close"), "u": r("closeunadj"),
                "v": [None if x != x else int(round(x)) for x in g.volume.astype(float).tolist()]}
        assert (tmp_path / f"{t}.json").read_text() == json.dumps(pages.clean(want), separators=(",", ":"), allow_nan=False)
