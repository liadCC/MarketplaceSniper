# Marketplace Sniper — Project Plan & Folder Structure

See `ARCHITECTURE.md` for the *why*. This is the *what* and *in what order*.

## Repository layout (monorepo)

```
MarketplaceSniper/
├── docs/                      # architecture, ADRs, this plan
├── backend/
│   ├── app/
│   │   ├── core/              # config, db, redis, security, logging, telemetry
│   │   ├── models/            # SQLAlchemy: split listings / listing_intelligence
│   │   ├── schemas/           # Pydantic v2 DTOs
│   │   ├── api/v1/            # auth, searches, listings, analytics, alerts, ai, sse
│   │   ├── ports/             # interfaces: TaskQueue, Scraper, Notifier, LLM, Proxy
│   │   ├── scrapers/          # adapters per marketplace + registry + base + proxy/breaker
│   │   ├── pipeline/          # stream consumers: dedup → resolve → value → scam → match
│   │   ├── intelligence/      # PURE libs: price_engine, scam_detector, search, dedup, resolver
│   │   ├── notifications/     # discord, telegram, email, push + dispatcher
│   │   ├── ai/                # grounded assistant (tool-calling) + prompts
│   │   ├── scheduler/         # adaptive canonical-query scheduler
│   │   └── main.py
│   ├── tests/                 # unit (intelligence) + integration (api, pipeline)
│   ├── alembic/               # migrations (incl. Timescale hypertable for price_history)
│   ├── Dockerfile             # one image, multiple commands (api | scraper | pipeline | scheduler)
│   └── pyproject.toml
├── frontend/                  # React + TS + Vite (built AFTER backend contracts freeze)
├── infra/
│   ├── docker-compose.yml     # pg(+timescale), redis, api, scraper, pipeline, scheduler, frontend
│   └── prometheus/ grafana/
└── .github/workflows/         # lint, type-check, test, build
```

The scraper / pipeline / scheduler / api all ship from **one backend image** with different
entrypoints — simplest thing that preserves the separate-process seam.

## Phased delivery

**Phase 0 — Foundations** ✅ in progress (scaffold agent)
Config, async DB session, Redis, structlog, security/JWT, base models, FastAPI app + health,
docker-compose, CI skeleton.

**Phase 1 — Domain core + contracts**
Corrected models (canonical_queries, listings/intelligence split, products), Pydantic
schemas, ports/interfaces, auth endpoints, search CRUD with **canonicalization** (the
coalescing logic), Alembic baseline. *Freeze the API contract here.*

**Phase 2 — Scraping plane**
`Scraper` port + `BaseScraper` (rate limit, retry, circuit breaker, proxy port, fingerprint).
eBay adapter first (has a real API — proves the pipeline without ban risk), then a Playwright
adapter (FB) behind isolation. Scheduler with adaptive cadence. Workers emit to `raw_listings`.

**Phase 3 — Intelligence pipeline**
Stream consumer group: dedup (content + perceptual hash + cluster), product resolution,
valuation (trimmed weighted-median + recency weight + cold-start fallback + confidence),
scam scoring (feature pipeline → pluggable scorer), persist, match, rollups. Unit-tested as
pure libs first, then wired into the consumer.

**Phase 4 — Notifications + real-time**
Dispatcher fan-out (Discord/Telegram/Email + push stub), delivery retries/status, SSE endpoint
backed by Redis pub/sub, `deal_events` consumer.

**Phase 5 — Analytics + AI**
Rollup-backed dashboard endpoints (served from replica/cache), price-trend queries off
Timescale, grounded AI assistant via tool-calling over the intelligence libs.

**Phase 6 — Frontend**
React dashboard against the now-frozen contracts: live feed (SSE), deal cards, search builder,
analytics charts, AI chat. Dark SaaS theme.

**Phase 7 — Hardening**
Prometheus metrics, OTel tracing, load test the pipeline, quotas/tiers, secrets-manager wiring,
security pass.

## Definition of done (per phase)
Type-checked (mypy), linted (ruff), unit tests for new pure logic, integration test for new
endpoints/consumers, docker-compose still boots, no secret in code.
