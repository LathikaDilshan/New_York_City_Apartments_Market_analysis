"""
Feature engineering and enrichments for cleaned listings data.
"""
import pandas as pd
import numpy as np
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger(__name__)


def compute_occupancy_from_calendar(calendar: pd.DataFrame) -> pd.DataFrame:
    """Percentage of next 365 days marked unavailable.(It
    includes host-blocked days and booked days. Inside Airbnb doesn't
    distinguish them. So it's an upper-bound proxy, not a precise booking
    count.)"""
    cal = calendar.copy()
    cal["is_unavailable"] = cal["available"].astype(str).str.lower().eq("f")
    occ = cal.groupby("listing_id")["is_unavailable"].agg(days_unavailable="sum", days_total="count")
    occ["occupancy_rate_proxy"] = occ["days_unavailable"] / occ["days_total"]
    return occ.reset_index()


def qa_check_occupancy(listings: pd.DataFrame, occ: pd.DataFrame) -> None:
    """Cross-check our calendar-derived occupancy against Inside Airbnb's own
    estimated_occupancy_l365d."""
    merged = listings[["id", "estimated_occupancy_l365d"]].merge(
        occ[["listing_id", "occupancy_rate_proxy"]], left_on="id", right_on="listing_id", how="left"
    )
    merged["our_pct"] = merged["occupancy_rate_proxy"] * 100
    merged["diff"] = (merged["our_pct"] - merged["estimated_occupancy_l365d"]).abs()
    logger.info(f"Occupancy QA — mean |difference| vs Inside Airbnb's estimate: {merged['diff'].mean():.1f} pts")


def qa_check_review_counts(listings: pd.DataFrame, reviews_summary: pd.DataFrame) -> None:
    """Cross-check our own review count (from reviews_summary.csv) against
    Inside Airbnb's number_of_reviews field."""
    counts = reviews_summary.groupby("listing_id").size().rename("computed_count")
    merged = listings[["id", "number_of_reviews"]].merge(counts, left_on="id", right_index=True, how="left")
    merged["computed_count"] = merged["computed_count"].fillna(0)
    mismatch_pct = (merged["number_of_reviews"] != merged["computed_count"]).mean() * 100
    logger.info(f"Review count QA — {mismatch_pct:.1f}% of listings have a mismatch")


def add_neighbourhood_aggregates(listings: pd.DataFrame) -> pd.DataFrame:
    agg = listings.groupby("neighbourhood_cleansed").agg(
        neighbourhood_median_price=("price_clean", "median"),
        neighbourhood_listing_count=("id", "count"),
        neighbourhood_avg_rating=("review_scores_rating", "mean"),
    ).reset_index()
    return listings.merge(agg, on="neighbourhood_cleansed", how="left")


def add_derived_fields(listings: pd.DataFrame) -> pd.DataFrame:
    df = listings.copy()
    df["host_tenure_years"] = df["hosts_time_as_host_years"]
    df["reviews_per_month_clean"] = df["reviews_per_month"].fillna(0)  # null = genuinely zero (validated earlier)
    safe_bedrooms = df["bedrooms"].replace(0, np.nan)
    df["price_per_bedroom"] = df["price_clean"] / safe_bedrooms
    return df


def build_master_table(raw_dir: Path, processed_dir: Path) -> pd.DataFrame:
    listings = pd.read_csv(processed_dir / "listings_clean.csv", low_memory=False)
    calendar = pd.read_csv(raw_dir / "calendar.csv", low_memory=False)
    reviews_summary = pd.read_csv(raw_dir / "reviews_summary.csv", low_memory=False)

    occ = compute_occupancy_from_calendar(calendar)
    qa_check_occupancy(listings, occ)
    qa_check_review_counts(listings, reviews_summary)

    listings = listings.merge(
        occ[["listing_id", "occupancy_rate_proxy"]], left_on="id", right_on="listing_id", how="left"
    ).drop(columns=["listing_id"])

    listings = add_neighbourhood_aggregates(listings)
    listings = add_derived_fields(listings)

    processed_dir.mkdir(parents=True, exist_ok=True)
    listings.to_csv(processed_dir / "listings_master.csv", index=False)
    logger.info(f"Saved master table: {listings.shape}")
    return listings


if __name__ == "__main__":
    build_master_table(Path("data/raw"), Path("data/processed"))