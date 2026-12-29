"""Phase 2 Live Scraper Verification CLI.

Usage:
    python scripts/verify_scrapers.py --sources centanet,28hse
    python scripts/verify_scrapers.py --sources centanet,28hse,midland,ricacorp --quick
"""
from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import sys
from datetime import date
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.config import ESTATES
from scrapers.centanet import CentanetAdapter
from scrapers.hse28 import Hse28Adapter
from scrapers.midland import MidlandAdapter
from scrapers.ricacorp import RicacorpAdapter


def _json_default(obj):
    if isinstance(obj, date):
        return obj.isoformat()
    raise TypeError(f"Not serializable: {type(obj)}")


async def run_verify(sources: list[str], quick: bool) -> dict:
    sample_estates = (
        ESTATES[0],   # 昇悅居 (四小龍)
        ESTATES[4],   # 天晉 (將軍澳-市中心)
        ESTATES[14],  # 盈翠半島 (青衣-私樓)
        ESTATES[19],  # 宏福花園 (青衣-居屋/夾屋)
        ESTATES[26],  # 黃埔花園 (紅磡)
    )

    report: dict = {"verified_sources": {}}

    for src in sources:
        src = src.strip().lower()
        if src == "centanet":
            adapter = CentanetAdapter(
                tx_page_size=24 if quick else 48,
                listing_pages_per_district=1 if quick else 2,
            )
        elif src == "28hse":
            adapter = Hse28Adapter(estates=sample_estates if quick else ESTATES)
        elif src == "midland":
            adapter = MidlandAdapter(estates=sample_estates if quick else ESTATES)
        elif src == "ricacorp":
            adapter = RicacorpAdapter(
                district_codes=["west_kowloon", "tsing_yi"] if quick else None
            )
        else:
            print(f"Skipping unknown source: {src}")
            continue

        bundle = await adapter.scrape_all()
        price_cuts = [l for l in bundle.listings if l.is_price_cut]

        src_summary = {
            "transactions_parsed": len(bundle.transactions),
            "listings_parsed": len(bundle.listings),
            "price_cut_listings": len(price_cuts),
            "ccl_records_parsed": len(bundle.ccl_records),
            "warnings": bundle.warnings,
            "sample_transactions": [
                {
                    **dataclasses.asdict(tx),
                    "dedup_hash": tx.dedup_hash[:16],
                    "canonical_tx_hash": tx.canonical_tx_hash[:16],
                }
                for tx in bundle.transactions[:3]
            ],
            "sample_listings": [
                {
                    **dataclasses.asdict(ls),
                    "dedup_hash": ls.dedup_hash[:16],
                }
                for ls in (price_cuts[:2] + bundle.listings[:2])[:3]
            ],
            "sample_ccl": [dataclasses.asdict(c) for c in bundle.ccl_records[-5:]],
        }
        report["verified_sources"][src] = src_summary

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify live HK property scraper adapters")
    parser.add_argument(
        "--sources",
        default="centanet,28hse",
        help="Comma-separated list of sources (centanet,28hse,midland,ricacorp)",
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Limit sample estates/pages for fast live verification",
    )
    parser.add_argument(
        "--out",
        default=str(BACKEND_ROOT.parent / "data" / "phase2_live_sample.json"),
        help="Output JSON file path",
    )
    args = parser.parse_args()

    sources = [s for s in args.sources.split(",") if s.strip()]
    report = asyncio.run(run_verify(sources, quick=args.quick))

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=_json_default),
        encoding="utf-8",
    )

    for src, summary in report["verified_sources"].items():
        print(
            f"[{src}] tx={summary['transactions_parsed']} "
            f"listings={summary['listings_parsed']} "
            f"price_cuts={summary['price_cut_listings']} "
            f"ccl={summary['ccl_records_parsed']} "
            f"warnings={len(summary['warnings'])}"
        )
    print(f"Saved parsed JSON output to {out_path}")


if __name__ == "__main__":
    main()
