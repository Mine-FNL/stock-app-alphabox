"""The Dividends screen's sums (web/div.js, run in node)."""
import json
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = ROOT / "web/div.js"


def js(body: str, **data):
    """Run `body` with V (DIV.math) and D (data) in node; it returns what to send back."""
    code = f"const V=require({json.dumps(str(JS))});const D=JSON.parse(require('fs').readFileSync(0));const out=(()=>{{{body}}})();console.log(JSON.stringify(out))"
    r = subprocess.run(["node", "-e", code], input=json.dumps(data), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_current_sums_the_last_four_quarters_then_falls_back_to_the_latest_year():
    q = {"end": [f"2025-{m:02d}-28" for m in range(1, 13)], "dps": [.2] * 8 + [.25, .25, .25, .25], "epsdil": [.5] * 8 + [1, 1, 1, 1]}
    y = {"end": ["2024-12-31", "2025-12-31"], "dps": [.9, 1.0], "epsdil": [3.0, 3.5]}
    got = js("return [V.current(D.a),V.current(D.b),V.current(D.c)]",
             a={"quarters": q, "years": y},
             b={"quarters": {"end": [f"2025-{m:02d}-28" for m in range(1, 5)], "dps": [.1, .2, None, .3], "epsdil": [1, 1, 1, 1]}, "years": y},
             c={"quarters": {"end": [], "dps": []}, "years": y})
    assert got[0] == {"dps": pytest.approx(1.0), "eps": pytest.approx(4.0), "basis": "quarters", "end": "2025-12-28", "n": 4}
    assert got[1]["dps"] == 1.0 and got[1]["eps"] == 3.5 and got[1]["basis"] == "years"            # fewer than four good quarters: latest year
    assert got[2]["dps"] == 1.0 and got[2]["basis"] == "years"


def test_no_dividend_needs_no_positive_payment_in_the_window():
    y = {"end": ["2024-12-31", "2025-12-31"], "dps": [0, 0], "epsdil": [1, 2]}
    q = {"end": ["2025-03-31", "2025-06-30"], "dps": [0, 0]}
    got = js("return [V.noDividend(D.zero),V.noDividend(D.paid),V.noDividend(D.blank),V.noDividend(D.yielded)]",
             zero={"years": y, "quarters": q},
             paid={"years": {"end": y["end"], "dps": [0, .5]}, "quarters": q},
             blank={"years": {"end": y["end"], "dps": [None, None]}, "quarters": {"dps": []}},
             yielded={"years": {"dps": [0]}, "quarters": {"dps": []}, "m": {"divy": .02}})
    assert got == [True, False, False, False]


def test_growth_is_a_cagr_and_needs_positive_ends_n_years_apart():
    ends = [f"{y}-12-31" for y in range(2016, 2026)]
    dps = [100 * 1.05 ** i for i in range(10)]
    y = {"end": ends, "dps": dps}
    got = js("return [1,3,5,9,10].map(n=>V.growth(D.y,n))", y=y)
    assert got[:3] == pytest.approx([.05, .05, .05])
    assert got[3] == pytest.approx(.05) and got[4] is None
    zero = {"end": ends, "dps": dps[:6] + [0] + dps[7:]}
    assert js("return [V.growth(D.y,1),V.growth(D.y,3)]", y=zero) == [pytest.approx(.05), None]
    gap = {"end": [e for i, e in enumerate(ends) if i != 8], "dps": [v for i, v in enumerate(dps) if i != 8]}    # a year missing
    assert js("return V.growth(D.y,1)", y=gap) is None
    cut = {"end": ends, "dps": dps[:9] + [dps[8] * .9]}
    assert js("return V.growth(D.y,1)", y=cut) == pytest.approx(-.1)


def test_streak_counts_increases_and_stops_at_a_flat_or_cut_year():
    ends = [f"{y}-12-31" for y in range(2016, 2026)]
    rising = {"end": ends, "dps": [1, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9]}
    got = js("return V.streak(D.y)", y=rising)
    assert (got["n"], got["span"], got["full"], got["since"]) == (9, 10, True, "2017")
    mixed = {"end": ends, "dps": [1, 1.1, 1.2, 1.2, 1.3, 1.4, 1.4, 1.5, 1.6, 1.7]}
    got = js("return V.streak(D.y)", y=mixed)
    assert (got["n"], got["full"], got["since"]) == (3, False, "2023") and got["prior"] == 1.6
    started = {"end": ends, "dps": [0, 0, 0, 0, 0, 0, .2, .4, .5, .6]}
    got = js("return V.streak(D.y)", y=started)
    assert (got["n"], got["full"], got["prior"]) == (3, False, .5)       # the first payment isn't counted as an increase
    assert js("return V.streak(D.y).n", y={"end": ends, "dps": [1, 1.1, 1.2, 1.2, 1.1, 1.2, 1.3, 1.3, 1.2, 1.1]}) == 0


def test_payout_and_annual_rows_leave_losses_and_gaps_blank():
    got = js("return [V.payout(1,4),V.payout(1,-4),V.payout(1,0),V.payout(0,2),V.payout(null,2)]")
    assert got == [.25, None, None, 0, None]
    c = {"years": {"end": ["2024-12-31", "2025-12-31"], "dps": [.5, None], "epsdil": [2.0, -1.0]}}
    rows = js("return V.annual(D.c)", c=c)
    assert rows == [{"end": "2024-12-31", "year": "2024", "dps": .5, "eps": 2.0, "payout": .25},
                    {"end": "2025-12-31", "year": "2025", "dps": None, "eps": -1.0, "payout": None}]
