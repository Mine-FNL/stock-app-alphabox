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
    ends = ["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"]
    q = {"end": ends, "dps": [.25, .25, .25, .25], "epsdil": [1, 1, 1, 1]}
    y = {"end": ["2024-12-31", "2025-12-31"], "dps": [.9, 1.0], "epsdil": [3.0, 3.5]}
    got = js("return [V.current(D.a),V.current(D.b),V.current(D.c)]",
             a={"quarters": q, "years": y, "price_date": "2026-02-15"},
             b={"quarters": {"end": ends, "dps": [.1, .2, None, .3], "epsdil": [1, 1, 1, 1]}, "years": y, "price_date": "2026-02-15"},
             c={"quarters": {"end": [], "dps": []}, "years": y, "price_date": "2026-02-15"})
    assert got[0] == {"dps": pytest.approx(1.0), "eps": pytest.approx(4.0), "basis": "quarters", "end": "2025-12-31", "n": 4}
    assert got[1]["dps"] == 1.0 and got[1]["eps"] == 3.5 and got[1]["basis"] == "years"            # missing a quarter: latest year
    assert got[2]["dps"] == 1.0 and got[2]["basis"] == "years"


def test_current_only_calls_consecutive_recent_quarters_the_last_twelve_months():
    y = {"end": ["2024-12-31", "2025-12-31"], "dps": [.9, 1.0], "epsdil": [3.0, 3.5]}

    def company(ends, dps=None, eps=None):
        return {"quarters": {"end": ends, "dps": dps or [.25] * len(ends), "epsdil": eps or [1] * len(ends)}, "years": y, "price_date": "2026-02-15"}

    normal = company(["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"])
    semiannual = company(["2024-06-30", "2024-12-31", "2025-06-30", "2025-12-31"])             # every report covers six months
    gap = company(["2025-03-31", "2025-06-30", "2025-09-30", "2026-03-31"])                   # one quarter missing between reports
    missing = company(["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"], dps=[.25, .25, None, .25])
    stale = company(["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31"])
    stale["years"] = {"end": ["2023-12-31", "2024-12-31"], "dps": [.85, .9], "epsdil": [2.8, 3.0]}
    stale["price_date"] = "2026-12-22"
    behind = company(["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"])
    behind["years"] = {"end": ["2025-12-31", "2026-06-30"], "dps": [1.0, 1.1], "epsdil": [3.5, 4.0]}   # annual accounts newer than the last quarter
    eps_gap = company(["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"], eps=[1, 1, None, 1])

    got = js("return ['normal','semi','gap','missing','stale','behind','eps'].map(k=>V.current(D[k]))",
             normal=normal, semi=semiannual, gap=gap, missing=missing, stale=stale, behind=behind, eps=eps_gap)
    assert got[0]["basis"] == "quarters" and got[0]["dps"] == pytest.approx(1.0) and got[0]["eps"] == pytest.approx(4.0)
    for r in [got[1], got[2], got[3]]:
        assert r["basis"] == "years" and r["dps"] == pytest.approx(1.0)
    assert got[4]["basis"] == "years" and got[4]["dps"] == pytest.approx(.9)                     # stale quarters: use the latest year
    assert got[5]["basis"] == "years" and got[5]["dps"] == pytest.approx(1.1)
    assert got[6]["basis"] == "quarters" and got[6]["dps"] == pytest.approx(1.0) and got[6]["eps"] is None   # one missing EPS: keep the dividend total, leave EPS blank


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


def test_growth_of_earnings_and_quarterly_detection():
    ends = [f"{y}-12-31" for y in range(2020, 2026)]
    eps = [1, 2, 4, 8, 16, 32]
    got = js("return [V.growthOf(D.y.epsdil, D.y.end, 5), V.growthOf(D.y.epsdil, D.y.end, 1)]", y={"end": ends, "epsdil": eps})
    assert got == pytest.approx([1.0, 1.0])
    assert js("return V.growthOf(D.d, D.e, 1)", d=[1, -2], e=["2024-12-31", "2025-12-31"]) is None
    got = js("return [V.quarterly({end:D.q}),V.quarterly({end:D.s}),V.quarterly({end:D.g}),V.quarterly({end:[]})]",
             q=["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"],
             s=["2024-12-31", "2025-06-30", "2025-12-31"],
             g=["2025-03-31", "2025-09-30", "2025-12-31"])
    assert got == [True, False, False, False]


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


def test_shareholder_yield_and_peer_payout_from_yields():
    got = js("return [V.totalYield({divy:.02,bby:.01}), V.totalYield({divy:.02}), V.totalYield({divy:0,bby:-.001}), V.cashPayout({divy:.02,ey:.05}), V.cashPayout({divy:.02,ey:-.05}), V.cashPayout({divy:.02,ey:0}), V.cashPayout({divy:null,ey:.05})]")
    assert got[0] == pytest.approx(.03) and got[2] == pytest.approx(-.001) and got[3] == pytest.approx(.4)
    assert got[1] is None and got[4:] == [None, None, None]


def test_rank_of_and_peer_stats():
    got = js("return [V.rankOf([3,1,2],2), V.rankOf([1,2],2), V.rankOf([],1), V.rankOf([1,2],null)]")
    assert got[0] == {"n": 3, "median": 2, "below": 1, "share": pytest.approx(1 / 3)}
    assert got[1] == {"n": 2, "median": 1.5, "below": 1, "share": .5}
    assert got[2] == {"n": 0, "median": None, "below": None, "share": None}
    assert got[3] == {"n": 2, "median": 1.5, "below": None, "share": None}

    others = [
        {"t": "A", "divy": .01, "bby": .01, "ey": .05},
        {"t": "B", "divy": .02, "bby": 0, "ey": .04},
        {"t": "C", "divy": .03, "bby": -.01, "ey": .06},
        {"t": "D", "divy": 0, "bby": .02, "ey": .02},
        {"t": "E", "divy": None, "bby": None, "ey": -.01},
    ]
    got = js("return V.peerStats(D.others,D.mine,.5)", others=others, mine={"divy": .025, "bby": .005, "ey": .05})
    assert got["total"] == 5
    assert got["yield"]["n"] == 4 and got["yield"]["median"] == pytest.approx(.015)
    assert got["yield"]["below"] == 3 and got["yield"]["share"] == .75
    assert got["yield"]["payers"] == 3 and got["yield"]["withYield"] == 4 and got["yield"]["payerShare"] == .75
    assert got["payout"]["n"] == 4 and got["payout"]["median"] == pytest.approx(.35)
    assert got["payout"]["value"] == .5 and got["payout"]["below"] == 2 and got["payout"]["share"] == .5
    assert got["shareholder"]["median"] == pytest.approx(.02) and got["shareholder"]["value"] == pytest.approx(.03)
    assert got["shareholder"]["below"] == 4 and got["shareholder"]["share"] == 1
    fallback = js("return V.peerStats(D.others,{divy:.02,bby:.01,ey:.05},null)", others=others)
    assert fallback["payout"]["value"] == pytest.approx(.4)      # own payout falls back to dividends against profit


def base_company():
    return {
        "sector": "Industrials", "financial": False,
        "years": {"end": [f"{y}-12-31" for y in range(2016, 2026)],
                  "dps": [1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9], "epsdil": [4.0] * 10},
        "quarters": {"end": [], "dps": [], "epsdil": []},
        "x": {"fcf": 100, "payout": .4, "nd_ebitda": 1, "cover": 10, "current": 2, "netdebt": 10, "debt": 20, "ebitda": 20},
    }


def test_safety_checks_pass_count_and_values():
    got = js("return V.safety(D.c)", c=base_company())
    assert got["passes"] == 6 and got["counted"] == 6
    by = {ch["key"]: ch for ch in got["checks"]}
    assert list(by) == ["payout_earnings", "payout_fcf", "debt", "interest", "current", "record"]
    assert all(ch["state"] == "pass" for ch in by.values())
    assert by["payout_earnings"]["value"] == pytest.approx(1.9 / 4)
    assert by["payout_fcf"]["value"] == pytest.approx(.4)
    assert by["debt"]["value"] == 1 and by["interest"]["value"] == 10 and by["current"]["value"] == 2
    assert by["record"]["value"] == 9


def test_safety_thresholds_skips_and_sector_rules():
    got = js("""
      const dox = (patch) => {
        const c = JSON.parse(JSON.stringify(D.base));
        if (patch.x) Object.assign(c.x, patch.x);
        if (patch.sector) c.sector = patch.sector;
        if (patch.financial != null) c.financial = patch.financial;
        if (patch.years) c.years = patch.years;
        return V.safety(c, patch.cur);
      };
      const S = r => Object.fromEntries(r.checks.map(ch => [ch.key, ch]));
      const ys = D.base.years.end, es = D.base.years.epsdil;
      return {
        close: S(dox({cur: {dps: 1, eps: 1.5}, x: {payout: .8, nd_ebitda: 3, cover: 3, current: 1.2}})),
        fail: S(dox({cur: {dps: 1, eps: 1}, x: {payout: 1, nd_ebitda: 5, cover: 1, current: .8}})),
        loss: S(dox({cur: {dps: 1, eps: -1}})),
        negfcf: S(dox({x: {fcf: -5}})),
        netcash: S(dox({x: {nd_ebitda: -2}})),
        netdebt: S(dox({x: {nd_ebitda: null, netdebt: -5}})),
        noebitda: S(dox({x: {nd_ebitda: null, netdebt: 5, ebitda: -1}})),
        missing: S(dox({x: {nd_ebitda: null, netdebt: null, cover: null, current: null, fcf: null}})),
        bank: S(dox({financial: true, x: {payout: null, fcf: null, nd_ebitda: null, cover: null, current: null}})),
        reit: S(dox({sector: "Real Estate", x: {payout: null, fcf: -10, nd_ebitda: 5.9, cover: 2.2, current: null}})),
        flat: S(dox({cur: {dps: 1.9, eps: 4}, years: {end: ys, dps: [1,1.1,1.2,1.3,1.4,1.5,1.6,1.7,1.9,1.9], epsdil: es}})),
        cut: S(dox({cur: {dps: 1.9, eps: 4}, years: {end: ys, dps: [1,1.1,1.2,1.3,1.4,1.5,1.6,1.7,1.8,1.6], epsdil: es}})),
        started: S(dox({cur: {dps: 1.9, eps: 4}, years: {end: ys, dps: [0,0,0,0,0,0,0,0,0,1.9], epsdil: es}})),
      };
    """, base=base_company())

    for k in ["payout_earnings", "payout_fcf", "debt", "interest", "current"]:
        assert got["close"][k]["state"] == "close" and got["fail"][k]["state"] == "fail"
    assert got["close"]["record"]["state"] == "pass" and got["fail"]["record"]["state"] == "pass"

    assert got["loss"]["payout_earnings"]["state"] == "fail" and got["loss"]["payout_earnings"]["why"] == "loss"
    assert got["negfcf"]["payout_fcf"]["state"] == "fail" and got["negfcf"]["payout_fcf"]["why"] == "negative_fcf"
    assert got["netcash"]["debt"]["state"] == "pass" and got["netcash"]["debt"]["why"] == "net_cash" and got["netcash"]["debt"]["value"] == -2
    assert got["netdebt"]["debt"]["state"] == "pass" and got["netdebt"]["debt"]["why"] == "net_cash"
    assert got["noebitda"]["debt"]["state"] == "fail" and got["noebitda"]["debt"]["why"] == "no_ebitda"

    assert got["missing"]["payout_fcf"]["why"] == "missing_fcf"
    assert got["missing"]["debt"]["why"] == "missing"
    assert got["missing"]["interest"]["why"] == "no_interest"
    assert got["missing"]["current"]["why"] == "missing"

    assert got["bank"]["payout_earnings"]["state"] == "pass" and got["bank"]["record"]["state"] == "pass"
    assert all(got["bank"][k]["state"] == "skip" and got["bank"][k]["why"] == "financial" for k in ["payout_fcf", "debt", "interest", "current"])
    assert got["reit"]["payout_earnings"]["state"] == "skip" and got["reit"]["payout_earnings"]["why"] == "real_estate"
    assert got["reit"]["payout_fcf"]["state"] == "skip" and got["reit"]["payout_fcf"]["why"] == "real_estate"
    assert got["reit"]["debt"]["state"] == "fail" and got["reit"]["interest"]["state"] == "close"
    assert got["reit"]["current"]["state"] == "skip" and got["reit"]["current"]["why"] == "missing"

    assert got["flat"]["record"]["state"] == "close" and got["flat"]["record"]["why"] == "flat"
    assert got["cut"]["record"]["state"] == "fail" and got["cut"]["record"]["why"] == "cut"
    assert got["cut"]["record"]["value"] == pytest.approx(1.6 / 1.8 - 1)
    assert got["started"]["record"]["state"] == "close" and got["started"]["record"]["why"] == "started"

    bank = {**base_company(), "financial": True, "x": {"payout": None, "fcf": None, "nd_ebitda": None, "cover": None, "current": None}}
    bank_got = js("return V.safety(D.c,{dps:1,eps:1})", c=bank)
    assert bank_got["counted"] == 2 and bank_got["passes"] == 1      # earnings payout fails at 100%; record passes; other four skipped
    reit = {**base_company(), "sector": "Real Estate"}
    reit_got = js("return V.safety(D.c,{dps:1,eps:4})", c=reit)
    assert reit_got["counted"] == 4 and reit_got["passes"] == 4      # property company: both payout checks skipped; debt, interest, current and record count
