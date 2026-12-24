// The Option flow page (flow.html): one session of real OPRA option prints, read from stock-data/flow.json
// (scripts/build_tape.py). For each stock, bought-against-sold call and put premium, the net, how many prints
// it came from, and whether the stock actually moved the way the prints implied - shown next to the base rate
// for the same window, so a bucket that is no better than the base says so.
"use strict";
const FLOW = (() => {
  let D = null;
  const SORT = [
    ["net", "net premium, calls minus puts", r => r.net],
    ["call", "call net", r => r.callNet],
    ["put", "put net", r => r.putNet],
    ["gross", "gross premium", r => r.gross],
    ["prints", "prints", r => r.prints],
  ];

  function studyTable(study) {
    const head = [h("th", {class: "l"}, "Print kind"), h("th", {}, "Horizon"), h("th", {}, "Events with an outcome"),
      h("th", {}, "Base rate"), h("th", {}, "Median move, signed"), h("th", {class: "l"}, "Premium bucket"), h("th", {}, "n"), h("th", {}, "Hits"), h("th", {}, "vs base")];
    const rows = [];
    for (const r of study) {
      const buckets = r.buckets.length ? r.buckets : [{b: "–", n: 0, hits: null, pt: null}];
      buckets.forEach((b, i) => rows.push([
        i === 0 ? r.kind : "", i === 0 ? `${r.horizon}m` : "",
        i === 0 ? r.n.toLocaleString("en-US") : "",
        i === 0 ? pct(r.base) : "",
        i === 0 ? sgn(r.median, 2) : "",
        b.b, has(b.n) ? b.n.toLocaleString("en-US") : "–",
        has(b.hits) ? pct(b.hits) : "–",
        has(b.pt) ? (b.pt > 0 ? "+" : "") + b.pt.toFixed(1) + "pt" : "–",
      ]));
    }
    return table(head, rows);
  }

  function draw() {
    const tickers = D.tickers || [];
    const total = tickers.reduce((a, r) => a + (r.net || 0), 0);
    const flagged = tickers.filter(r => r.flag).length;
    const most = tickers.slice().sort((a, b) => b.net - a.net)[0];
    const least = tickers.slice().sort((a, b) => a.net - b.net)[0];
    const top = tickers.slice().sort((a, b) => b.net - a.net).slice(0, 40);
    const rows = top.map(r => [
      h("td", {class: "l"}, h("a", {href: `company.html#${encodeURIComponent(r.t)}`}, r.t)),
      h("td", {}, usd(r.net)), h("td", {}, usd(r.callNet)), h("td", {}, usd(r.putNet)),
      h("td", {}, usd(r.gross)), h("td", {}, (r.prints || 0).toLocaleString("en-US")),
      h("td", {class: "l"}, r.flag ? "far from the session" : ""),
    ]);
    const parts = [
      h("div", {class: "hm-head"},
        h("p", {class: "hm-kicker"}, "Real OPRA prints · one session · US stocks"),
        h("h1", {}, "Option flow"),
        h("p", {class: "muted hm-intro"}, `Bought against sold call and put premium from ${D.prints ? D.prints.toLocaleString("en-US") : "–"} real option prints on ${D.at || "the recorded session"}, across ${tickers.length.toLocaleString("en-US")} stocks. A print counts as a buy when it executed at or above the ask, a sell at or below the bid; a print inside the spread, a spread leg or a cancel implies no direction and is left out of the premium figures. Sweeps, blocks and splits are told apart from the sale condition and the print's own run.`)),
      h("div", {class: "tiles hm-tiles"},
        tile(usd(total), "net premium across every stock, calls minus puts"),
        most && tile(`${most.t} ${usd(most.net)}`, "the largest net call-side flow"),
        least && tile(`${least.t} ${usd(least.net)}`, "the largest net put-side flow"),
        tile(String(flagged), "stocks far from the session's own net distribution")),
      h("div", {class: "hm-meta muted small"}, h("span", {}, `Session ${D.at || "–"} · ${D.prints ? D.prints.toLocaleString("en-US") : "–"} prints · ${D.underlyings ? D.underlyings.toLocaleString("en-US") : "–"} underlyings`),
        h("span", {}, "Source: Unusual Whales public option-trades archive")),
      box("Net premium by stock", "The 40 largest by net premium. Value is bought minus sold premium, calls minus puts.", table(
        [h("th", {class: "l"}, "Stock"), h("th", {}, "Net"), h("th", {}, "Call net"), h("th", {}, "Put net"), h("th", {}, "Gross"), h("th", {}, "Prints"), h("th", {class: "l"}, "Note")], rows)),
      box("Does the flow lead the stock?", "Each print with a known side and at least $100,000 premium was followed to the stock's own price 15 and 60 minutes later. Base rate is the share of every such print whose direction worked; the bucket rows are the same measure inside each premium size. A bucket within noise of the base is not an edge.", studyTable(D.study || [])),
      how("The tape is the Unusual Whales public option-trades archive for one session: every reported option print with its contract, price, size, exchange, sale condition, the bid and ask it executed against, and the stock price at that moment. Nothing here is simulated and no print is filled in.",
        "Side comes from the quote, not from a guess: at or above the ask is a buy, at or below the bid is a sell, strictly inside the spread is unknown. Spread legs, auctions, crosses, floor trades and cancels are treated as undirected.",
        "Premium is price x size x 100. Net is bought call premium minus sold call premium, minus puts on the same basis, so a positive net is more call buying than call selling.",
        "A stock is marked as far from the session's own distribution when its net is at least $5 million in gross premium and two standard deviations from the median net of comparably traded stocks.",
        "The hit-rate study is the reason this page exists. Measured on the 2025-12-05 session, hit rates in most buckets sit within a few points of the base rate - the table above prints those numbers as they are, and no winning rate is claimed from them. A single session is evidence about the session, not about the strategy."),
    ];
    $("page").replaceChildren(...parts);
    document.title = "Option flow · " + APP;
  }

  fetch("stock-data/flow.json").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(d => { D = d; draw(); })
    .catch(() => $("page").replaceChildren(h("h1", {}, "Option flow"), h("p", {}, "No option-flow data built yet: it needs a session of the option tape (scripts/fetch.py tape, then make data).")));
  return {draw};
})();
