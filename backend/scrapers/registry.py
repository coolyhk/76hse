from __future__ import annotations

from scrapers.base import BaseScraperAdapter
from scrapers.centanet import CentanetAdapter
from scrapers.hse28 import Hse28Adapter
from scrapers.midland import MidlandAdapter
from scrapers.ricacorp import RicacorpAdapter

ALL_SOURCES: tuple[str, ...] = ("centanet", "28hse", "midland", "ricacorp")


def get_adapter(source: str) -> BaseScraperAdapter:
    key = source.strip().lower()
    if key == "centanet":
        return CentanetAdapter()
    if key == "28hse":
        return Hse28Adapter()
    if key == "midland":
        return MidlandAdapter()
    if key == "ricacorp":
        return RicacorpAdapter()
    raise ValueError(f"Unsupported scraper source: {source}")
