"""Proxy provider port — proxies are the #1 scraping reliability lever (ARCHITECTURE §7).

Treat proxy IPs as a managed, health-scored resource: hand out healthy ones, report
failures/blocks, and quarantine flagged identities.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(slots=True)
class ProxyLease:
    url: str  # full proxy URL, e.g. http://user:pass@host:port
    proxy_id: str


class ProxyProvider(ABC):
    @abstractmethod
    async def acquire(self, marketplace: str) -> ProxyLease | None:
        """Return a healthy proxy lease (or None to go direct)."""
        raise NotImplementedError

    @abstractmethod
    async def report(self, proxy_id: str, *, success: bool, blocked: bool = False) -> None:
        """Feed back the outcome so the provider can score/quarantine the proxy."""
        raise NotImplementedError
