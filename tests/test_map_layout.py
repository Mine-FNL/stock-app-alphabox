"""The Market map's layout (web/map.js, run in node): the squarified treemap must tile the canvas exactly, biggest first."""
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = ROOT / "web/map.js"


def js(body: str, **data):
    """Run `body` with M (map.js's exported layout sums) and D (data) in node; it returns what to send back.
    The page starts its own fetches as it loads, so the stubs keep it quiet and the sums stay the thing under test."""
    stubs = ("globalThis.$=()=>({replaceChildren:()=>{}});"
             "globalThis.h=(t,a,...k)=>({tag:t,attrs:a||{},kids:k.flat()});"
             "globalThis.fetch=()=>new Promise(()=>{});")          # never settles: the page waits, nothing is drawn
    code = f"{stubs}const M=require({json.dumps(str(JS))});const D=JSON.parse(require('fs').readFileSync(0));const out=(()=>{{{body}}})();console.log(JSON.stringify(out))"
    r = subprocess.run(["node", "-e", code], input=json.dumps(data), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def tiles(caps, w=1000, h=600, groups=10):
    """The map's two passes, the way the page lays them out: sectors (here, `groups` buckets of the descending caps) first,
    then each bucket's companies inside its own rectangle."""
    return js("""const caps=D.caps.slice().sort((a,b)=>b-a), unit=D.w*D.h/caps.reduce((s,c)=>s+c,0);
      const n=caps.length, counts=[]; for (let k=0;k<D.groups;k++) counts.push(Math.floor(n/D.groups)+(k<n%D.groups?1:0));
      let at=0, secs=[];
      for (const c of counts) { const mine=caps.slice(at,at+c); at+=c; secs.push({a:mine.reduce((s,c)=>s+c,0)*unit, r:mine}); }
      const placed=M.treemap(secs,0,0,D.w,D.h,[]);
      let out=[];
      for (const s of placed) out=out.concat(M.treemap(s.r.map(c=>({a:c*unit,r:c})), s.x, s.y, s.w, s.h, []));
      return out;""", caps=caps, w=w, h=h, groups=groups)


def check(t, w=1000, h=600):
    area = sum(x["w"] * x["h"] for x in t)
    assert abs(area - w * h) <= 1e-6 * w * h, f"covered {area} of {w * h}"
    for a in t:
        assert a["x"] >= -1e-9 and a["y"] >= -1e-9 and a["x"] + a["w"] <= w + 1e-9 and a["y"] + a["h"] <= h + 1e-9
    for i in range(len(t)):
        for j in range(i + 1, len(t)):
            a, b = t[i], t[j]
            assert not (a["x"] < b["x"] + b["w"] - 1e-9 and b["x"] < a["x"] + a["w"] - 1e-9
                        and a["y"] < b["y"] + b["h"] - 1e-9 and b["y"] < a["y"] + a["h"] - 1e-9), (i, j)


def test_the_map_tiles_the_canvas_exactly_without_overlap():
    caps = [100.0, 90.0, 80.0, 70.0, 60.0, 50.0, 40.0, 30.0, 20.0, 10.0]
    t = tiles(caps)
    assert len(t) == len(caps)
    check(t)


def test_each_tile_exactly_holds_its_market_value():
    caps = [1000.0, 500.0, 100.0, 50.0, 10.0]
    t = tiles(caps, 500, 500)
    check(t, 500, 500)
    areas = sorted((x["w"] * x["h"] for x in t), reverse=True)
    for got, cap in zip(areas, sorted(caps, reverse=True)):
        assert abs(got - cap * 500 * 500 / sum(caps)) < 1e-6


def test_the_biggest_tiles_stay_near_square():
    caps = [1000.0] + [10.0] * 500
    t = tiles(caps)
    check(t)
    big = sorted(t, key=lambda x: -x["w"] * x["h"])[:20]
    for x in big:
        assert max(x["w"] / x["h"], x["h"] / x["w"]) <= 3, x


def test_one_company_and_a_thousand_both_lay_out():
    t = tiles([100.0])
    assert len(t) == 1 and abs(t[0]["w"] * t[0]["h"] - 1000 * 600) < 1e-6
    t = tiles([100.0 + n for n in range(1000)], 1300, 715)
    check(t, 1300, 715)


def test_the_colour_keys_match_the_homes_spans():
    assert js("return [M.SPAN['1M'],M.SPAN['3M'],M.SPAN['YTD'],M.SPAN['1Y']]") == ["1 month", "3 months", "This year", "1 year"]
    assert js("return [M.KEY['1M'],M.KEY['3M'],M.KEY['YTD'],M.KEY['1Y']]") == ["r1m", "r3m", "rytd", "y1"]
    assert js("return [M.LIMIT[M.KEY['1M']],M.LIMIT[M.KEY['1Y']]]") == [.08, .5]
