"""The Models screen's sums and screen code (web/models.js, run in node)."""
import json
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = ROOT / "web/models.js"


def js(body: str, **data):
    """Run `body` with M (MODELS.math) and D (data) in node; it returns what to send back."""
    code = f"const M=require({json.dumps(str(JS))});const D=JSON.parse(require('fs').readFileSync(0));const out=(()=>{{{body}}})();console.log(JSON.stringify(out))"
    r = subprocess.run(["node", "-e", code], input=json.dumps(data), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_wacc_weights_cost_of_equity_debt_and_preferred():
    got = js("return M.wacc(D.a)", a={"rf": .04, "erp": .05, "beta": 1.2, "kd": .05, "tax": .25, "equity": 800, "debt": 200, "preferred": 0})
    assert got["costEquity"] == pytest.approx(.10)
    assert got["costDebtAfterTax"] == pytest.approx(.0375)
    assert got["weights"] == {"equity": pytest.approx(.8), "debt": pytest.approx(.2), "preferred": 0}
    assert got["value"] == pytest.approx(.8 * .10 + .2 * .0375)

    pref = js("return M.wacc(D.a)", a={"rf": .04, "erp": .05, "beta": 1.0, "kd": .05, "kp": .07, "tax": .25, "equity": 500, "debt": 300, "preferred": 200})
    assert pref["weights"] == {"equity": pytest.approx(.5), "debt": pytest.approx(.3), "preferred": pytest.approx(.2)}
    assert pref["value"] == pytest.approx(.5 * .09 + .3 * .0375 + .2 * .07)

    # no debt: cost of debt isn't needed and the weight is zero, the result is the cost of equity
    nod = js("return M.wacc(D.a)", a={"rf": .04, "erp": .05, "beta": 1.0, "kd": None, "tax": .25, "equity": 100, "debt": 0})
    assert nod["value"] == pytest.approx(.09) and nod["costDebtAfterTax"] is None and nod["weights"]["debt"] == 0

    got_nulls = js("return [1,2,3,4,5,6,7,8].map(k=>M.wacc(D[k]))",
                   **{str(i): x for i, x in enumerate([
                       {"rf": None, "erp": .05, "beta": 1, "kd": .05, "tax": .25, "equity": 100, "debt": 10},
                       {"rf": .04, "erp": .05, "beta": None, "kd": .05, "tax": .25, "equity": 100, "debt": 10},
                       {"rf": .04, "erp": .05, "beta": 1, "kd": None, "tax": .25, "equity": 100, "debt": 10},
                       {"rf": .04, "erp": .05, "beta": 1, "kd": .05, "tax": None, "equity": 100, "debt": 10},
                       {"rf": .04, "erp": .05, "beta": 1, "kd": .05, "tax": 1.2, "equity": 100, "debt": 10},
                       {"rf": .04, "erp": .05, "beta": 1, "kd": .05, "tax": .25, "equity": 0, "debt": 10},
                       {"rf": .04, "erp": .05, "beta": 1, "kd": .05, "tax": .25, "equity": 100, "debt": -1},
                       {"rf": .04, "erp": .05, "beta": 1, "kd": .05, "kp": None, "tax": .25, "equity": 100, "debt": 10, "preferred": 20}
                   ], 1)})
    assert got_nulls == [None] * 8


def test_ddm_and_implied_growth():
    got = js("return [M.ddm(2,.03,.08), M.ddm(2,.08,.08), M.ddm(0,.03,.08), M.ddm(null,.03,.08), M.ddm(2,-1,.08), M.ddm(2,.03,null)]")
    assert got[0] == pytest.approx(2 * 1.03 / .05)
    assert got[1:] == [None] * 5
    p = got[0]
    imp = js("return [M.ddmImpliedGrowth(D.p,2,.08), M.ddmImpliedGrowth(0,2,.08), M.ddmImpliedGrowth(10,0,.08), M.ddmImpliedGrowth(10,2,null)]", p=p)
    assert imp[0] == pytest.approx(.03)
    assert imp[1:] == [None] * 3


def test_ev_bridge_equity_and_multiples():
    got = js("return [M.evBridge(1000,300,50,100), M.evBridge(1000,300,null,100), M.evBridge(null,300,50,100), M.evBridge(1000,-1,50,100), M.evBridge(1000,300,50,null)]")
    assert got[0] == {"marketCap": 1000, "debt": 300, "preferred": 50, "cash": 100, "value": 1250}
    assert got[1]["value"] == 1200
    assert got[2:] == [None] * 3
    assert js("return M.equityFromEv(1250,300,50,100)") == 1000
    assert js("return [M.equityFromEv(null,300,50,100), M.equityFromEv(1250,null,50,100)]") == [None, None]

    m = js("return M.multiples(D.a)", a={"marketCap": 1000, "enterpriseValue": 1250, "netIncome": 50, "ebitda": 100, "revenue": 500, "fcf": 40, "book": 400})
    assert m == {"pe": 20, "evEbitda": 12.5, "evSales": 2.5, "pfcf": 25, "pb": 2.5, "ps": 2}
    loss = js("return M.multiples(D.a)", a={"marketCap": 1000, "enterpriseValue": 1250, "netIncome": -50, "ebitda": None, "revenue": 0, "fcf": None, "book": None})
    assert loss == {"pe": None, "evEbitda": None, "evSales": None, "pfcf": None, "pb": None, "ps": None}


def test_dcf_and_implied_growth():
    fcf, g1, gT, r, years = 100.0, .05, .02, .09, 5
    got = js("return M.dcf(D.a)", a={"fcf": fcf, "g1": g1, "gT": gT, "r": r, "years": years, "debt": 200, "cash": 50, "shares": 10})
    flows = [fcf * 1.05 ** i for i in range(1, 6)]
    pv = sum(f / 1.09 ** i for i, f in enumerate(flows, 1))
    tv = flows[-1] * 1.02 / .07
    pvt = tv / 1.09 ** 5
    ent = pv + pvt
    assert got["pvExplicit"] == pytest.approx(pv)
    assert got["terminalValue"] == pytest.approx(tv)
    assert got["pvTerminal"] == pytest.approx(pvt)
    assert got["enterprise"] == pytest.approx(ent)
    assert got["equity"] == pytest.approx(ent - 200 + 50)
    assert got["perShare"] == pytest.approx((ent - 150) / 10)
    assert len(got["periods"]) == 5 and sum(p["pv"] for p in got["periods"]) == pytest.approx(pv)
    assert got["periods"][0]["fcf"] == pytest.approx(flows[0]) and got["periods"][0]["year"] == 1

    bad = js("return [M.dcf({fcf:0,g1:.05,gT:.02,r:.09,debt:1,cash:1,shares:1}), M.dcf({fcf:100,g1:.05,gT:.09,r:.09,debt:1,cash:1,shares:1}), M.dcf({fcf:100,g1:-1,gT:.02,r:.09,debt:1,cash:1,shares:1}), M.dcf(null)]")
    assert bad == [None] * 4
    partial = js("return M.dcf(D.a)", a={"fcf": 100, "g1": .05, "gT": .02, "r": .09})
    assert partial["enterprise"] == pytest.approx(ent) and partial["equity"] is None and partial["perShare"] is None

    imp = js("return [M.impliedDcfGrowth(D.a), M.impliedDcfGrowth({fcf:100,target:null,r:.09,gT:.02}), M.impliedDcfGrowth({fcf:100,target:1e12,r:.09,gT:.02}), M.impliedDcfGrowth({fcf:100,target:1000,r:.02,gT:.02})]",
             a={"fcf": fcf, "target": ent, "r": r, "gT": gT, "years": years})
    assert imp[0] == pytest.approx(.05)
    assert imp[1:] == [None] * 3


def test_company_figures_defaults_and_null_safety():
    econ = {"curve": {"latest": {"values": {"10Y": 4.2}}}, "indicators": {"treasury_10y": {"value": 9.9}}}
    got = js("return [M.riskFreeFromEconomy(D.econ), M.riskFreeFromEconomy(D.ind), M.riskFreeFromEconomy({}), M.riskFreeFromEconomy(null)]",
             econ=econ, ind={"curve": {"latest": {"values": {"10Y": None}}}, "indicators": {"treasury_10y": {"value": 4.4}}})
    assert got == [pytest.approx(.042), pytest.approx(.044), None, None]

    kd = js("return [M.costOfDebt(D.a), M.costOfDebt(D.b), M.costOfDebt(D.c), M.costOfDebt(D.d)]",
            a={"x": {"debt": 100, "intexp": 8}},
            b={"x": {"debt": 100, "cover": 5}, "inp": {"ebit": 50}},
            c={"x": {"debt": 0, "cover": 5}, "inp": {"ebit": 50}},
            d={"x": {"debt": 100}})
    assert kd[0] == pytest.approx(.08) and kd[1] == pytest.approx(.10) and kd[2:] == [None, None]

    q = {"end": ["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"], "dps": [.25, .25, .25, .25]}
    y = {"end": ["2025-12-31"], "dps": [1.2]}
    dps = js("return [M.dividendPerShare(D.a), M.dividendPerShare(D.b), M.dividendPerShare(D.c), M.dividendPerShare(D.d)]",
             a={"quarters": q, "years": y, "price_date": "2026-02-15"},
             b={"quarters": {"end": q["end"], "dps": [.25, None, .25, .25]}, "years": y, "price_date": "2026-02-15"},
             c={"years": {"end": [], "dps": []}},
             d={"quarters": q, "years": y, "price_date": "2027-02-15"})
    assert dps == [pytest.approx(1.0), pytest.approx(1.2), None, pytest.approx(1.2)]

    company = {"x": {"local": 1e9, "debt": 2e8, "cash": 1e8, "shares": 1e7, "fcf": 1e8, "fcf_c3": .06, "tax": .21, "cover": 5},
               "m": {"beta": 1.1}, "inp": {"ebit": 1e8}, "years": {"end": ["2021-12-31", "2025-12-31"], "dps": [1.0, 1.2]}, "quarters": {"end": [], "dps": []}}
    s = js("return M.companyInputs(D.c, D.e)", c=company, e=econ)
    assert s["rf"] == pytest.approx(.042)
    assert s["cap"] == pytest.approx(1000) and s["debt"] == pytest.approx(200) and s["cash"] == pytest.approx(100)
    assert s["shares"] == pytest.approx(10) and s["fcf"] == pytest.approx(100) and s["beta"] == pytest.approx(1.1)
    assert s["kd"] == pytest.approx(.10) and s["tax"] == pytest.approx(.21) and s["dps"] == pytest.approx(1.2)
    assert s["erp"] == pytest.approx(.045) and s["terminal"] == pytest.approx(.025)
    w = js("return M.wacc({rf:D.s.rf,erp:D.s.erp,beta:D.s.beta,kd:D.s.kd,tax:D.s.tax,equity:D.s.cap,debt:D.s.debt,preferred:D.s.preferred})", s=s)
    assert s["dcfRate"] == pytest.approx(w["value"])

    blank = js("return M.companyInputs(D.c, null)", c={"x": {}, "m": {}, "years": {}, "quarters": {}})
    for key in ("rf", "beta", "kd", "tax", "cap", "debt", "cash", "shares", "dps", "fcf"):
        assert blank[key] is None, key
    assert blank["preferred"] == 0


def test_screen_code_presence():
    find = (ROOT / "web/find.js").read_text()
    page = (ROOT / "web/company.html").read_text()
    models = JS.read_text()
    assert '["mod", "MOD", "Valuation models"]' in find
    assert "mod:" in find and "Cost of capital" in find
    assert '<script src="models.js"></script>' in page
    assert "mod: () => [MODELS.section(C)]" in page
    assert "MODELS.section(C)" in page and "Valuation models" in page
    assert "not market forecasts or advice" in models


def test_screen_renders_dashes_when_figures_are_missing():
    code = f"""
class MiniNode {{
  constructor(tag) {{ this.tagName = String(tag).toUpperCase(); this.children = []; this.attrs = {{}}; this.className = ""; this.value = ""; this.dataset = {{}}; this.style = {{}}; this.hidden = false; this.classList = {{add(){{}},remove(){{}}}}; }}
  append(...xs) {{ for (const x of xs.flat(Infinity)) if (x != null && x !== false) this.children.push(x); }}
  replaceChildren(...xs) {{ this.children = []; this.append(...xs); }}
  setAttribute(k, v) {{ this.attrs[k] = String(v); }}
  removeAttribute(k) {{ delete this.attrs[k]; }}
  addEventListener() {{}}
}}
globalThis.Node = MiniNode;
globalThis.document = {{createElement: t => new MiniNode(t), createElementNS: (ns, t) => new MiniNode(t)}};
const ui = require('fs').readFileSync({json.dumps(str(ROOT / 'web/ui.js'))}, 'utf8').split('// Site frame')[0].replace('"use strict";', '');
const src = require('fs').readFileSync({json.dumps(str(JS))}, 'utf8').replace('"use strict";', '').replace('const MODELS', 'globalThis.MODELS');
(0, eval)(ui + ';' + src);
const text = n => typeof n === 'string' ? n : n && n.children ? n.children.map(text).join(' ') : '';
const nodes = el => {{ const out = []; const walk = n => {{ if (n && n.tagName) {{ out.push(n); (n.children || []).forEach(walk); }} }}; walk(el); return out; }};
const empty = {{t: 'EMP', currency: 'USD', close: null, financial: false, sector: 'Technology', x: {{}}, m: {{}}, years: {{}}, quarters: {{}}, inp: {{}}}};
const full = {{t: 'FUL', currency: 'USD', close: 100, financial: false, sector: 'Technology',
  x: {{local: 1e9, debt: 2e8, cash: 1e8, shares: 1e7, fcf: 1e8, fcf_c3: .06, tax: .21, cover: 5, netinc: 5e7, revenue: 8e8, equity: 4e8, ent: 1.1e9, evebitda: 11}},
  m: {{beta: 1.1}}, inp: {{ebit: 1e8, ebitda: 1e8}}, years: {{end: ['2021-12-31', '2025-12-31'], dps: [1.0, 1.2]}}, quarters: {{end: [], dps: []}}}};
const e1 = MODELS.section(empty), e2 = MODELS.section(full);
const n1 = nodes(e1), n2 = nodes(e2);
console.log(JSON.stringify({{
  emptyText: text(e1), emptyInputs: n1.filter(n => n.tagName === 'INPUT').length,
  fullText: text(e2), fullInputs: n2.filter(n => n.tagName === 'INPUT').length,
  fullValues: n2.filter(n => n.tagName === 'INPUT').map(n => n.value)
}}));
"""
    r = subprocess.run(["node", "-e", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert "–" in out["emptyText"]
    assert "NaN" not in out["emptyText"] and "undefined" not in out["emptyText"] and "Infinity" not in out["emptyText"]
    assert "not market forecasts or advice" in out["emptyText"]
    assert "Value a share" in out["emptyText"] and "Weighted average cost of capital" in out["emptyText"]
    assert out["emptyInputs"] >= 12
    assert out["fullInputs"] >= 12
    assert "NaN" not in out["fullText"] and "undefined" not in out["fullText"]
    assert "$" in out["fullText"]
    assert any(v == "1000" for v in out["fullValues"]) and any(v == "1.1" for v in out["fullValues"])
