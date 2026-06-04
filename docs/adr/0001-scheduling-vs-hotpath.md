# ADR-0001: Separate scrape scheduling from the hot-path pipeline

## Status
Accepted

## Context
The brief asks for "async-first", "instant alerts", and "Celery or equivalent". Celery's
sync-first model and broker round-trips add seconds of latency and fight async code (event
loop + pool teardown per task). A sniper that's seconds late loses the deal. But scheduling
*when* to scrape genuinely is a periodic-job problem that a queue handles well.

## Decision
Split the two concerns behind a `TaskQueue` port:

1. **Scheduling plane** — "canonical query Q is due, go scrape it." Latency-insensitive.
   Implemented on an **async-native queue (arq or TaskIQ)** over our existing Redis. Celery is
   permitted here behind the port if the team prefers its ops tooling.

2. **Hot path** — raw listing → dedup → value → scam → match → notify. Latency-critical.
   Implemented as a **Redis Streams** pipeline with consumer groups (ordered, replayable,
   at-least-once, backpressure), running **in-process stages** with no queue hops between
   detection and notification.

## Consequences
- (+) Detect→notify is sub-second; scheduling stays simple and observable.
- (+) Both planes scale by adding consumers to a stream group — horizontal, no rearchitect.
- (+) Replayability: we can reprocess `raw_listings` after a scoring-model change.
- (−) Two messaging concepts to operate (a queue *and* Streams) instead of one.
- (−) Redis becomes more load-bearing; mitigate with monitoring and an eventual migration path
  to Kafka if single-Redis throughput is exceeded (explicitly deferred — see ARCHITECTURE §10).

## Alternatives rejected
- **All-Celery:** fails the latency and async-first requirements on the hot path.
- **Kafka now:** correct at very large scale, premature today; Streams covers us with far less
  operational weight.
