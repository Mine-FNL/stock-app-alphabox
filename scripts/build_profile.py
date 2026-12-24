"""Company profiles (stockapp/profile.py) added to each company's page data, after build_stock_pages.py.

    python scripts/build_profile.py      # adds "prof" to each data/derived/stock-lookup/site/<ticker>.json

"prof" is {asof, desc, employees, address, website, phone, currency, officers: [[name, title, age, pay], ...], risks: {audit,
board, compensation, shareholder_rights, overall}} or null when no profile is stored for that company. The description is capped
at 1,200 characters, officers at 12; a missing field is null and shows as a dash. Without a raw profile fetch the site is left
unchanged and the build carries on.
"""
import gzip
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stockapp  # noqa: E402

DATA = stockapp.DERIVED / "stock-lookup"
DATASET = "yahoo-profile"
LIMIT = 1200
OFFICERS = 12
KEYS = ("audit", "board", "compensation", "shareholder_rights", "overall")


def cap(text, limit: int = LIMIT):
    """The description as one paragraph, cut at a word boundary within `limit` characters with an ellipsis."""
    s = " ".join(str(text or "").split())
    if not s:
        return None
    if len(s) <= limit:
        return s
    cut = s[:limit - 1]
    if (k := cut.rfind(" ")) > limit * .6:
        cut = cut[:k]
    return cut.rstrip(" ,;:") + "…"


def address(p: dict):
    street = ", ".join(x for x in (p.get("address1"), p.get("address2")) if x)
    region = " ".join(x for x in (p.get("state"), p.get("zip")) if x)
    local = ", ".join(x for x in (p.get("city"), region) if x)
    out = ", ".join(x for x in (street, local, p.get("country")) if x)
    return out or None


def number(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f or abs(f) == float("inf"):
        return None
    return int(f) if f == int(f) else f


def pack(p: dict | None, asof: str | None) -> dict | None:
    """One company's compact "prof" record, or None when there is no usable profile."""
    if not isinstance(p, dict):
        return None
    officers = []
    for o in (p.get("officers") or [])[:OFFICERS]:
        if isinstance(o, dict):
            name, title, age, pay = o.get("name"), o.get("title"), number(o.get("age")), number(o.get("totalPay"))
        elif isinstance(o, (list, tuple)) and len(o) >= 1:
            name, title = o[0], (o[1] if len(o) > 1 else None)
            age = number(o[2]) if len(o) > 2 else None
            pay = number(o[3]) if len(o) > 3 else None
        else:
            continue
        if not name:
            continue
        officers.append([name, title, int(age) if age is not None and age == int(age) else None, pay])
    r = p.get("risks") if isinstance(p.get("risks"), dict) else {}
    risks = {k: int(v) for k in KEYS if (v := number(r.get(k))) is not None and v == int(v)}
    out = {"asof": asof, "desc": cap(p.get("description")), "employees": number(p.get("employees")),
           "address": address(p), "website": p.get("website"), "phone": p.get("phone"), "currency": p.get("currency"),
           "officers": officers, "risks": risks or None}
    if not (out["desc"] or out["employees"] is not None or out["address"] or out["website"] or out["phone"]
            or out["officers"] or out["risks"]):
        return None
    return out


def newest() -> pathlib.Path | None:
    found = sorted((stockapp.RAW / DATASET).glob("*/profiles.json.gz"))
    return found[-1] if found else None


def asof_of(path: pathlib.Path, data: dict):
    if m := re.fullmatch(r"(\d{4})(\d{2})(\d{2})T\d{4}Z", path.parent.name):
        return f"{m[1]}-{m[2]}-{m[3]}"
    fetched = str(data.get("fetched") or "")
    return fetched[:10] if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", fetched) else None


def load(path: pathlib.Path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        data = json.load(f)
    return data, data.get("profiles") or {}


def main() -> None:
    path = newest()
    if path is None:
        print("no profiles stored: profile data left out")
        return
    try:
        data, profiles = load(path)
    except (OSError, ValueError) as e:
        print(f"no profiles stored: profile data left out ({e})")
        return
    asof = asof_of(path, data)
    site = DATA / "site"
    ix_path = site / "index.json"
    if not ix_path.is_file():
        print("no company site data yet: profile data left out")
        return
    ix = json.loads(ix_path.read_text())
    found = done = 0
    for t, *_ in ix["list"]:
        p = site / f"{t}.json"
        if not p.is_file():
            continue
        c = json.loads(p.read_text())
        prof = pack(profiles.get(t), asof)
        c["prof"] = prof
        p.write_text(json.dumps(c, separators=(",", ":"), allow_nan=False))
        done += 1
        found += prof is not None
    print(f"profiles for {found} of {done} companies, fetched {asof or 'unknown date'}")


if __name__ == "__main__":
    main()
