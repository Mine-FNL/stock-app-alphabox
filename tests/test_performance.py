"""The Rankings page's Performance figures (scripts/build_performance.py): how baskets are picked, held and chained."""
import pathlib
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import build_performance as perf  # noqa: E402


def test_line_holds_then_resets():
    px = np.array([[10., 10], [20, 10], [20, 10], [20, 20]])
    # half each: day 1 is worth 1.5; reset to half each there, then the second doubles
    assert np.allclose(perf.line(px, [0, 1], [{0: 1, 1: 1}] * 2), [1, 1.5, 1.5, 2.25])
    # weights are amounts, so a larger company counts for more, and nothing is traded within a quarter
    assert np.allclose(perf.line(px, [0], [{0: 3, 1: 1}]), [1, 1.75, 1.75, 2])


def test_line_leaves_out_what_has_no_price_yet():
    px = np.array([[10., np.nan], [11, 5], [11, 10]])
    assert np.allclose(perf.line(px, [0, 1], [{0: 1, 1: 1}] * 2), [1, 1.1, 1.65])
    assert perf.line(px, [0], [{1: 1}]) is None


def test_fifths():
    row = lambda i, cap=3e9, peer=50: {"t": f"T{i:02}", "cap": cap, "lens": {z: [peer, i] for z in perf.LENSES}}
    rows = [row(i) for i in range(20)] + [row(99, cap=1e9)]                 # the best scorer is under the size floor
    assert perf.fifths(rows, "value", 1) == (["T19", "T18", "T17", "T16"], ["T03", "T02", "T01", "T00"])
    rows[19]["lens"]["value"] = [50, None]
    assert perf.fifths(rows, "value", 1)[0][0] == "T18" and perf.fifths(rows, "all", 1)[0][0] == "T19"      # five of six lenses is enough
    rows[19]["lens"]["growth"] = [50, None]
    assert perf.fifths(rows, "all", 1)[0][0] == "T18"


def test_periods_start_on_the_last_close_before():
    days = pd.bdate_range("2025-12-01", "2026-12-21")
    got = {k: f"{days[i]:%Y-%m-%d}" for k, i in perf.spans(days).items()}
    assert got == {"1M": "2026-11-20", "3M": "2026-09-21", "6M": "2026-06-19", "1Y": "2025-12-19", "YTD": "2025-12-31"}
