from __future__ import annotations

from sqlalchemy import select, text

from app.database import SessionLocal
from app.models import RawListing
from scrapers.base import infer_bedrooms


def main() -> None:
    with SessionLocal() as db:
        rows = db.scalars(select(RawListing)).all()
        cw_before = [
            (r.source, r.bedrooms, round(r.saleable_area_sqft), (r.block_or_phase or "")[:24], (r.title or "")[:36])
            for r in rows
            if r.estate_code == "ching_wah_court"
        ]
        print(f"Total raw_listings: {len(rows)}")
        print(f"Before ching_wah_court (sample 12 of {len(cw_before)}):")
        for item in cw_before[:12]:
            print("  ", item)

        changed = 0
        for r in rows:
            txt = f"{r.block_or_phase or ''} {r.title or ''}".strip()
            area = float(r.saleable_area_sqft or 0)
            parsed, _ = infer_bedrooms(text=txt, area_sqft=area)
            max_sane = 10 if area >= 1200 else 5

            # Re-parse text-scraped portals (28hse/ricacorp), previously estimated rows,
            # or any suspiciously out-of-range bedroom counts (e.g., 4+ rooms on <480 sqft).
            if (
                r.source in ("28hse", "ricacorp")
                or r.bedrooms_estimated
                or (
                    r.bedrooms is not None
                    and (r.bedrooms < 0 or r.bedrooms > max_sane or (area < 480 and r.bedrooms >= 4))
                )
            ):
                new_b = parsed
            else:
                new_b = r.bedrooms if (r.bedrooms is not None and 0 <= r.bedrooms <= max_sane) else parsed

            if r.bedrooms != new_b or bool(r.bedrooms_estimated) is not False:
                r.bedrooms = new_b
                r.bedrooms_estimated = False
                changed += 1

        db.commit()
        integrity = db.execute(text("PRAGMA integrity_check;")).scalar()
        print(f"Updated rows: {changed} / {len(rows)} | PRAGMA integrity_check: {integrity}")

        cw_after = [
            (r.source, r.bedrooms, round(r.saleable_area_sqft), (r.block_or_phase or "")[:24], (r.title or "")[:36])
            for r in rows
            if r.estate_code == "ching_wah_court"
        ]
        print(f"After ching_wah_court (sample 12 of {len(cw_after)}):")
        for item in cw_after[:12]:
            print("  ", item)

        bad_cw = [
            (r.id, r.source, r.bedrooms, r.saleable_area_sqft, r.title)
            for r in rows
            if r.estate_code == "ching_wah_court"
            and r.saleable_area_sqft <= 450
            and r.bedrooms is not None
            and r.bedrooms >= 4
        ]
        print("Remaining bad ching_wah_court (<=450 sqft with >=4 rooms):", len(bad_cw))


if __name__ == "__main__":
    main()
