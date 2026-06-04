# Marketplace Sniper — System Architecture

> Status: **design / pre-implementation**. This document is the source of truth for
> structural decisions. It deliberately challenges the original spec where the spec
> would not survive contact with production traffic.

---

## 0. TL;DR — what the redesign changes and why

The original brief is a good *product* spec but contains five architectural decisions
that will not scale. The redesign fixes them:

| # | Naive spec says | Why it breaks | Redesign |
|---|-----------------|---------------|----------|
| 1 | Poll each user's saved search on an interval | N_users × N_searches × N_marketplaces × frequency → request explosion → instant IP bans | **Query coalescing**: scrape per *canonical query*, fan results out to all subscribed searches |
| 2 | Celery tasks for everything, including the hot path | Celery is sync-first; `asyncio.run()` per task thrashes connection pools. Broker round-trips add seconds — fatal for a "sniper" | **Two-tier**: async task queue for *scheduling*; **Redis Streams** for the low-latency detect→score→notify pipeline |
| 3 | One `Listing` table holding raw + derived fields | Raw scrape data and derived intelligence (deal score, scam score) have different lifecycles and recompute cadences | Split `listings` (raw, immutable-ish) from `listing_intelligence` (derived, versioned) |
| 4 | `PriceHistory.product_identifier` as a free-text string | "iPhone 15 Pro Max 256GB" ≠ "Apple iPhone15 ProMax (256gb) mint" — they never cluster, so fair-price is garbage | **Product Resolution layer** maps messy titles → canonical product IDs before valuation |
| 5 | Scrapers live in the API process | A hung headless browser takes down your API; scraping scales on a totally different axis | Scrapers are an **independently deployable worker fleet** from day one |

Everything else in the spec (FastAPI, Postgres, Redis, React, pluggable AI) is sound and kept.

The guiding principle: **a modular monolith for the API/intelligence/notification core, but
the scraping fleet and the processing pipeline are separate failure-and-scaling domains.**
We are not doing microservices-for-resume-points; we are drawing the two seams that
actually differ in scaling profile.

---

## 1. Brutal review of the naive design

### 1.1 Per-user polling is the single biggest scalability bug
Back-of-envelope: 10,000 users × 5 searches × 5 marketplaces, polled every 5 min
= **250,000 scrape jobs / 5 min ≈ 833 req/s sustained**, before retries. Every
marketplace will rate-limit or ban you within minutes, and the egress/proxy cost is
brutal. Worse, most of those queries are *duplicates* — thousands of users all watch
"RTX 4090" and "iPhone 15".

**Fix — query coalescing.** A `SavedSearch` is a *subscription*. We canonicalize it into
a `CanonicalQuery` (normalized keywords + filters + marketplace). We scrape **once per
canonical query** on an adaptive cadence, then **match** results against every saved
search subscribed to it. 250k jobs collapse to *hundreds* of distinct canonical queries.
This is the difference between a hobby project and something that survives 100k users.

### 1.2 Celery is the wrong default for an "async-first sniper"
The brief says *async-first* and *instant alerts*, then says *Celery*. These conflict:
- Celery tasks are sync. Async code runs via `asyncio.run()` per task → a fresh event
  loop and torn-down connection pools on every invocation. Death by a thousand cuts.
- Broker enqueue → worker prefetch → execute adds **seconds** of latency. A sniper that's
  5 seconds slow loses the deal.

**Fix — split scheduling from processing:**
- **Scheduling** (periodic "go scrape canonical query X"): an async-native queue
  (`arq` or `TaskIQ`) on the Redis we already run. Latency here doesn't matter.
- **Hot path** (raw listing → dedup → value → scam → match → notify): a **Redis Streams**
  pipeline with consumer groups. Ordered, replayable, at-least-once, backpressure-aware,
  and sub-second end-to-end. This is the part that must be fast.

(If the team has deep Celery ops muscle, Celery *can* stay for scheduling behind our
`TaskQueue` interface — see ADR-0001 — but it must not be on the hot path.)

### 1.3 Mixing raw and derived data in one table
`deal_score`, `fair_price`, `scam_probability` are **recomputed** as price history grows
and as the scam corpus updates. Stuffing them next to immutable scrape fields means every
re-score rewrites wide rows, fights the scrape writer for locks, and loses history of how a
score evolved. Split:
- `listings` — what we scraped (raw, append-mostly).
- `listing_intelligence` — derived scores, **versioned** (`scored_at`, `model_version`),
  so we can A/B valuation models and explain "why did the score change".

### 1.4 Fair-price needs entity resolution, not string equality
Weighted-median over `product_identifier` only works if identifiers actually match. They
won't. We need a **Product Resolution Service**: listing title/attrs → canonical product
(+ variant: storage, color, condition). Without it, the price engine is averaging across
unrelated items and the "confidence" number is fiction.

Also missing from the naive engine: **cold-start fallback** (no history → cross-marketplace
reference / MSRP), **outlier rejection** (a $1 scam listing wrecks the median — use
trimmed/winsorized stats), and **recency weighting** (a 6-month-old sale ≠ today's price).

### 1.5 Scam detection by keyword list is trivially evaded
A static `SCAM_KEYWORDS` list is high-false-positive and bypassed by paraphrase. The real
signal is **cross-listing correlation** — the same photos/description posted by many
"sellers" is a scam ring — which requires the dedup/clustering infra anyway. Design scam
detection as a **feature-extraction pipeline → pluggable scorer** (heuristics now, ML model
later behind the same interface), not a hardcoded function. Image checks need *perceptual*
hashing + cross-listing clustering, not exact-hash dedup.

### 1.6 No real-time delivery design on the backend
The frontend spec wants a live feed via WebSocket, but the backend has no push channel and,
critically, no **fan-out backplane**. With >1 API instance, a deal event must reach a client
connected to *any* instance. **Fix:** publish deal events to Redis pub/sub; each API
instance subscribes and pushes to its local connections. Prefer **SSE** over WebSocket for
the one-directional feed (simpler, auto-reconnect, proxy-friendly); reserve WS for genuinely
bidirectional needs (none yet).

### 1.7 Dashboard analytics will hammer the primary DB
"Live feed + price graphs + trends + best deals" computed on every load = expensive scans on
your write-primary. **Fix:** precompute rollups in the stream pipeline into an
`analytics_rollup` table (and/or materialized views refreshed off-peak), serve reads from a
**read replica**, and cache hot aggregates in Redis with explicit TTLs.

### 1.8 Time-series data in a vanilla table with no partitioning
`price_history` is literally time-series and will be the largest, hottest table. Vanilla
Postgres with no partitioning → index bloat and slow range scans. **Fix:** TimescaleDB
hypertable (or native monthly partitioning if we want to avoid the extension), plus a
retention/continuous-aggregate policy.

### 1.9 The AI assistant must be grounded, not generative
"Is this a fair price?" answered by a raw LLM = confident hallucination. The assistant must
be a **thin orchestration over our own price/scam engines** using tool/function-calling: the
LLM calls `get_fair_price(listing)` and `get_scam_analysis(listing)` and only *narrates* the
structured result. The LLM is never the source of truth for numbers. This also keeps it cheap
and cache-friendly.

### 1.10 Security / multi-tenancy gaps
- `.env` is **not** secrets management. Dev uses `.env`; prod uses a real secrets manager
  (Vault / AWS Secrets Manager / Doppler). Flagged, not hand-waved.
- Users' notification creds (Telegram tokens, webhook URLs) are sensitive → **encrypt at
  rest** (app-level envelope encryption), never log them.
- Scraping is a **per-user cost externality** → quotas/tiers and per-user rate limits on
  search creation, or one user creates 10k searches and bankrupts the proxy budget.

### 1.11 Legal/ToS reality (a senior engineer says this out loud)
Facebook Marketplace actively fights scraping and its ToS prohibits it. This is a **product
and legal risk**, not just a technical one. The adapter architecture must let us degrade
gracefully (official APIs where they exist — eBay has a real API; Mercari/Yahoo partial) and
isolate the high-risk, high-maintenance FB adapter so its breakage doesn't sink the platform.
We build the capability; the decision to point it at a given marketplace is a business call
that should be explicit.

### 1.12 Observability is not "proper logging"
For a scraping platform the metrics that matter are: **scrape success/ban rate per
marketplace**, **queue depth / consumer lag**, **end-to-end deal latency** (listing appeared →
user notified), and **proxy health**. Without Prometheus metrics + OpenTelemetry tracing you
are blind on exactly the things that fail. Structured logs alone won't cut it.

---

## 2. Target architecture

```
                         ┌──────────────────────┐
                         │   Frontend (React)   │
                         └───────┬──────────┬────┘
                            REST │          │ SSE (live feed)
                         ┌───────▼──────────▼─────────────────────┐
                         │        API (FastAPI, modular monolith)  │
                         │  auth · search CRUD · serving reads     │
                         │  SSE endpoint (Redis pub/sub backplane) │
                         │  AI orchestration (tool-calling)        │
                         └───┬───────────────┬──────────────┬──────┘
              writes/reads   │        reads  │              │ pub/sub
                    ┌────────▼───┐   ┌────────▼─────┐   ┌────▼─────────┐
                    │ Postgres   │   │ Read replica │   │   Redis      │
                    │ (+Timescale│   │ (dashboards) │   │ cache·streams│
                    │  pricehist)│   └──────────────┘   │ ·pubsub·queue│
                    └────────────┘                      └────┬─────────┘
                                                             │
   ┌─────────────────────────────────────────────────────────────────────┐
   │                          ASYNC BACKGROUND PLANE                        │
   │                                                                        │
   │  ┌───────────────┐  enqueue   ┌───────────────────────────────────┐   │
   │  │  Scheduler    │──canonical─▶│   Scrape Queue (arq/TaskIQ)       │   │
   │  │ adaptive      │  scrape job └───────────────┬───────────────────┘   │
   │  │ cadence per   │                             │ pull                  │
   │  │ canonical qry │             ┌───────────────▼───────────────────┐   │
   │  └───────────────┘             │  SCRAPER FLEET (separate deploy)  │   │
   │                                │  per-marketplace adapters         │   │
   │                                │  Playwright/httpx · proxy pool ·  │   │
   │                                │  fingerprinting · circuit breakers│   │
   │                                └───────────────┬───────────────────┘   │
   │                                  XADD raw_listings stream              │
   │                          ┌───────────────────────▼──────────────────┐  │
   │                          │  PROCESSING PIPELINE (consumer groups)    │  │
   │                          │  1 Dedup/cluster  2 Product Resolution    │  │
   │                          │  3 Valuation      4 Scam scoring          │  │
   │                          │  5 Persist (listings + intelligence)      │  │
   │                          │  6 Match vs subscribed searches           │  │
   │                          │  7 Rollups for analytics                  │  │
   │                          └───────────────────────┬──────────────────┘  │
   │                                XADD deal_events stream                  │
   │              ┌───────────────────────┬───────────────────────┐         │
   │     ┌────────▼────────┐     ┌─────────▼────────┐    ┌──────────▼──────┐ │
   │     │ Notifier fan-out│     │ SSE pusher (via  │    │ Webhook/Push    │ │
   │     │ Discord·TG·Email│     │ Redis pub/sub)   │    │ providers       │ │
   │     └─────────────────┘     └──────────────────┘    └─────────────────┘ │
   └─────────────────────────────────────────────────────────────────────────┘
```

### Data flow (the hot path), end to end
1. **Scheduler** decides canonical query `Q` is due → enqueues a scrape job.
2. A **scraper worker** claims it, scrapes the marketplace adapter, `XADD`s each
   `RawListing` to the `raw_listings` stream. Worker never touches the API DB directly.
3. **Pipeline** consumer group reads the stream: dedup → resolve product → value → scam →
   persist `listings`+`listing_intelligence` → match against `SavedSearch` subscriptions →
   update analytics rollups → `XADD` `deal_events` for matches above each search's threshold.
4. **Notifier** and **SSE pusher** consume `deal_events` and fan out instantly.

Target end-to-end (scrape returns → user notified): **< 2 s** for high-value deals, dominated
by scrape time, because steps 3–4 are in-process stream stages, not queue hops.

---

## 3. Component responsibilities (single-responsibility seams)

| Component | Owns | Explicitly does NOT |
|-----------|------|---------------------|
| **API** | auth, CRUD, read-serving, SSE, AI orchestration | scrape, run ML, block on I/O fan-out |
| **Scheduler** | when to scrape each canonical query (adaptive) | how to scrape |
| **Scraper fleet** | marketplace adapters, proxies, anti-ban, emit raw | scoring, persistence, business logic |
| **Pipeline** | dedup, resolution, valuation, scam, persist, match, rollup | talking to marketplaces |
| **Notifier** | channel fan-out + delivery retries | deciding what's a deal |
| **Intelligence libs** | pure valuation/scam/search logic (no I/O) | orchestration |

The intelligence modules (price, scam, search, dedup) are written as **pure, side-effect-free
libraries** so they're unit-testable in isolation and reusable by both the pipeline and the
AI assistant's tool calls.

---

## 4. Corrected data model

```
users(id, email, hashed_password, username, is_active, is_verified,
      tier, created_at)

saved_searches(id, user_id→users, name, raw_query, filters jsonb,
      canonical_query_id→canonical_queries, deal_score_threshold,
      scam_max_threshold, notify_channels jsonb, is_active, created_at)
      -- a SUBSCRIPTION; many searches → one canonical query

canonical_queries(id, fingerprint UNIQUE, normalized_keywords,
      marketplaces text[], filters jsonb, scrape_interval_seconds,
      last_scraped_at, next_due_at, subscriber_count, health jsonb)
      -- the unit of scraping; coalesces duplicate user searches

products(id, canonical_name, brand, category, attributes jsonb,
      msrp, reference_currency)
      -- entity-resolution target for valuation

listings(id, marketplace, external_id, product_id→products NULL,
      title, description, price, currency, condition, location,
      url, images jsonb, seller_ref, listed_at, scraped_at,
      content_hash, image_phash, cluster_id, is_active)
      UNIQUE(marketplace, external_id)
      -- RAW scrape data

listing_intelligence(id, listing_id→listings, model_version,
      fair_price, deal_score, estimated_savings, confidence,
      scam_probability, scam_flags jsonb, scored_at)
      -- DERIVED, versioned (one row per (listing, model_version))

price_history(time, product_id→products, marketplace, condition,
      price, currency, sold)
      -- TimescaleDB hypertable, partitioned by time

alerts(id, user_id, listing_id, search_id, type, channels jsonb,
      sent_at, delivery_status jsonb, is_read)

watchlists(id, user_id, name, product_id NULL, keywords, target_price,
      created_at)

analytics_rollup(bucket_time, user_id NULL, marketplace,
      deals_found, avg_deal_score, est_savings, scam_alerts)
      -- precomputed; dashboards never scan raw tables
```

Indexing notes: `listings(content_hash)` and `listings(image_phash)` for dedup;
`listings(cluster_id)` for scam-ring correlation; `canonical_queries(next_due_at)` for the
scheduler's "what's due" scan; `listing_intelligence(deal_score DESC, scored_at)` partial
index on active listings for "top deals".

---

## 5. Scaling strategy (the numbers)

| Pressure point | Mechanism |
|----------------|-----------|
| Scrape volume | Query coalescing (≈100× reduction) + adaptive cadence (slow down quiet queries) |
| Marketplace bans | Per-marketplace circuit breakers, residential proxy pool, fingerprint rotation, quarantine flagged identities |
| DB write load | Raw/derived split, append-mostly listings, batch inserts from pipeline |
| DB read load | Read replica + Redis cache + precomputed rollups |
| Time-series growth | TimescaleDB hypertable + retention + continuous aggregates |
| Hot-path latency | Redis Streams pipeline (no queue hops on detect→notify) |
| Real-time fan-out | Redis pub/sub backplane, SSE to clients |
| Stateless scale-out | API and pipeline workers are stateless; scale horizontally; all shared state in PG/Redis |

Capacity sketch: a single pipeline worker handling ~1k listings/s after dedup is plenty for
launch; both scraper fleet and pipeline scale by adding consumers to the same consumer group
(Redis Streams handles partition/ack), so growth is "add pods", not "rearchitect".

---

## 6. Technology decisions (full ADRs in `docs/adr/`)

| Decision | Choice | Headline tradeoff |
|----------|--------|-------------------|
| Hot-path transport | **Redis Streams** (not Celery) | replayable/low-latency vs another consumer-group concept to operate |
| Scrape scheduling queue | **arq / TaskIQ** (async-native) | aligns with async-first vs smaller ecosystem than Celery (kept swappable behind a `TaskQueue` port) |
| Price time-series | **TimescaleDB** | best-in-class time-series vs an extension to operate (fallback: native partitioning) |
| Real-time to client | **SSE + Redis pub/sub** | simple/proxy-friendly vs no client→server channel (not needed yet) |
| AI | **Tool-calling over our own engines** | grounded + cheap vs more orchestration code |
| Deployment shape | **Modular monolith + separate scraper/pipeline workers** | two scaling domains without microservice tax |

We keep ports/adapters (hexagonal) around the volatile bits — `TaskQueue`, `Scraper`,
`NotificationProvider`, `LLMProvider`, `ProxyProvider` — so each of the above is replaceable
without touching business logic. That's the SOLID payoff the brief asked for, applied where
churn actually happens.

---

## 7. Anti-ban & scraping reality
- **Proxies are the product.** A rotating residential proxy pool (`ProxyProvider` port) is the
  #1 reliability lever; treat proxy IPs as a managed, health-scored resource and quarantine
  flagged ones.
- **Per-marketplace circuit breaker:** on 429/challenge/CAPTCHA signal, trip the breaker for
  that marketplace, back off exponentially, and let the scheduler reroute.
- **Fingerprint hygiene:** `playwright-stealth`, randomized viewport/UA/timezone, human-ish
  delays, session/cookie reuse where allowed.
- **Adapter isolation:** FB Marketplace (highest ban risk, JS-heavy → Playwright) is isolated
  so its frequent breakage can't degrade eBay (real API) or others.

## 8. Security & multi-tenancy
- JWT access + refresh; rotation on refresh; short access TTL.
- Argon2/bcrypt password hashing; rate-limited auth endpoints.
- Per-user quotas (searches, scrape budget) by tier; per-route rate limiting (Redis token
  bucket).
- Secrets: `.env` for dev only; real secrets manager in prod. User notification creds encrypted
  at rest; never logged.
- Strict input validation (Pydantic v2) and parameterized queries (SQLAlchemy) throughout.

## 9. Observability
- **Metrics (Prometheus):** scrape success/ban rate per marketplace, consumer-group lag, queue
  depth, end-to-end deal latency histogram, proxy pool health, notification delivery rate.
- **Tracing (OpenTelemetry):** one trace from scrape job → pipeline stages → notification.
- **Logs (structlog, JSON):** correlation IDs across the plane; PII/secret redaction.

## 10. Deliberately deferred (YAGNI — we will NOT build these yet)
- Microservice decomposition beyond the two seams (API-core vs scraper/pipeline).
- A trained ML scam/valuation model (heuristics behind the same interface ship first).
- Kafka (Redis Streams is sufficient until we outgrow single-Redis throughput).
- Kubernetes/service mesh (docker-compose for dev; the workers are k8s-ready when needed).
- Mobile push beyond a provider stub.

Building these now would be the *opposite* mistake from the toy project — premature
complexity. The seams above mean we can add them without a rewrite.
```
