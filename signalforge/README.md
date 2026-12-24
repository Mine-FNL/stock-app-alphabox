# SignalForge Market Intelligence

A full-stack trading research workspace with explainable stock alerts, options flow, dark-pool analysis, multi-chart studies, deterministic strategy replay, community discussion, education, and installable PWA support.

## Important data boundary

The application ships with a clearly labeled deterministic simulation. Prices, prints, news, ratings, events, and performance are synthetic. No exchange feed is connected and no live entitlement is claimed. A production feed requires server-side provider credentials, a streaming ingestion worker, reference/open-interest baselines, and appropriate exchange/redistribution rights.

## Run

```bash
npm install
npm run db:push
npm run dev
```

The Hono server and Vite frontend run on port 3000. Production:

```bash
npm run build
npm start
```

## Verify

```bash
npm run check
npm run test
npm run build
```

The test suite covers deterministic tape invariants, OHLC integrity, backtest determinism, per-trade risk constraints, commissions, and all strategy families.

## Architecture

- React, TypeScript, Vite, Tailwind CSS, and Radix/shadcn components
- Hono, tRPC, Drizzle ORM, MySQL, and optional Kimi OAuth
- Lightweight Charts for candlestick rendering and persistent drawings
- Recharts for flow, distribution, equity, and drawdown analytics
- vite-plugin-pwa with network-first navigation and immediate version updates
- Route-level code splitting and locally hosted IBM Plex fonts

Anonymous users can evaluate the full simulated workspace. Watchlists, rules, settings, notes, drawings, screens, backtests, and lesson progress persist locally where applicable. Signed-in users additionally sync supported workspace data and can post persistent community messages.

## Core research loop

Scan → filter → inspect evidence and invalidation → open chart → annotate → replay/export. Scores describe anomaly strength and liquidity confirmation, not expected profitability. Post-alert high is descriptive and not a realized return.
