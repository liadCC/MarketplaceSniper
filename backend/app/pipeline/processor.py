"""raw_listings consumer — the pipeline hot path.

For each scraped listing: persist+score (ingest), fan out to subscribed searches
(match), update rollups, and emit deal events to BOTH the durable deal_events stream
(for the notifier) and the ephemeral pub/sub channel (for SSE). At-least-once via
consumer-group acks; poison messages are dead-lettered so they never block the group.
"""
from __future__ import annotations

import asyncio
import os
import signal
import socket

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.logging import get_logger, setup_logging
from app.core.streams import PubSubBus, StreamBus
from app.domain.dto import RawListing
from app.pipeline import rollup
from app.services import ingest_service, matching_service

logger = get_logger(__name__)
DEAD_LETTER = f"{settings.STREAM_RAW_LISTINGS}:dead"


class PipelineProcessor:
    def __init__(self) -> None:
        self.bus = StreamBus()
        self.pubsub = PubSubBus()
        self.consumer = f"pipeline-{socket.gethostname()}-{os.getpid()}"
        self._stop = asyncio.Event()

    async def _handle(self, fields: dict) -> None:
        raw = RawListing.model_validate_json(fields["data"])
        cq_id = raw.canonical_query_id
        async with AsyncSessionLocal() as db:
            result = await ingest_service.process(db, raw)
            events = await matching_service.match(
                db, result.listing, result.intelligence, cq_id
            )
            await rollup.update(
                db,
                marketplace=raw.marketplace.value,
                deal_score=result.intelligence.deal_score,
                estimated_savings=result.intelligence.estimated_savings,
                scam_probability=result.intelligence.scam_probability,
                scraped_at=result.listing.scraped_at,
            )
            await db.commit()

        # Emit AFTER commit so consumers never see an event for an unpersisted listing.
        for ev in events:
            payload = ev.model_dump_json()
            await self.bus.publish(settings.STREAM_DEAL_EVENTS, {"data": payload})
            await self.pubsub.publish(settings.PUBSUB_DEAL_CHANNEL, payload)

    async def run(self) -> None:
        logger.info("pipeline_started", consumer=self.consumer)
        stream, group = settings.STREAM_RAW_LISTINGS, settings.GROUP_PIPELINE
        await self.bus.ensure_group(stream, group)
        async for message_id, fields in self.bus.consume(stream, group, self.consumer):
            if self._stop.is_set():
                break
            try:
                await self._handle(fields)
            except Exception as exc:
                # Dead-letter the poison message + its error, then ack to keep flowing.
                logger.exception("pipeline_message_failed", message_id=message_id)
                try:
                    await self.bus.publish(
                        DEAD_LETTER, {"error": str(exc), **fields}
                    )
                except Exception:  # pragma: no cover
                    logger.error("dead_letter_failed", message_id=message_id)
            finally:
                await self.bus.ack(stream, group, message_id)
        logger.info("pipeline_stopped")

    def request_stop(self) -> None:
        self._stop.set()


async def main() -> None:
    setup_logging()
    processor = PipelineProcessor()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, processor.request_stop)
    await processor.run()


if __name__ == "__main__":
    asyncio.run(main())
