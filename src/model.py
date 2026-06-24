"""
A star schema in DuckDB from the cleaned master table.
"""
import duckdb
import pandas as pd
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger(__name__)


def build_star_schema(processed_dir: Path, db_path: Path) -> None:
    master = pd.read_csv(processed_dir / "listings_master.csv", low_memory=False)
    assert "price_clean" in master.columns, "listings_master.csv missing 'price_clean' — re-run enrich.py"
    calendar = pd.read_csv(processed_dir.parent / "../data/raw/calendar.csv", low_memory=False)
    logger.info(f"Loaded master: {master.shape}, calendar: {calendar.shape}")

    con = duckdb.connect(str(db_path))

    # dim_host
    dim_host = master[[
        "host_id", "host_name", "host_is_superhost",
        "host_response_rate", "host_acceptance_rate",
        "host_identity_verified", "host_tenure_years",
        "calculated_host_listings_count"
    ]].drop_duplicates(subset=["host_id"]).copy()
    dim_host.columns = [
        "host_id", "host_name", "is_superhost",
        "response_rate", "acceptance_rate",
        "identity_verified", "tenure_years",
        "total_listings"
    ]
    con.execute("DROP TABLE IF EXISTS dim_host")
    con.execute("""
        CREATE TABLE dim_host AS SELECT * FROM dim_host
    """)
    logger.info(f"dim_host: {len(dim_host):,} rows")

    # dim_neighbourhood
    dim_neighbourhood = master[[
        "neighbourhood_cleansed",
        "neighbourhood_median_price",
        "neighbourhood_listing_count",
        "neighbourhood_avg_rating"
    ]].drop_duplicates(subset=["neighbourhood_cleansed"]).copy()
    dim_neighbourhood.insert(0, "neighbourhood_id",
                             range(1, len(dim_neighbourhood) + 1))
    con.execute("DROP TABLE IF EXISTS dim_neighbourhood")
    con.execute("CREATE TABLE dim_neighbourhood AS SELECT * FROM dim_neighbourhood")
    logger.info(f"dim_neighbourhood: {len(dim_neighbourhood):,} rows")

    # dim_listing
    dim_listing = master[[
        "id", "name", "room_type", "property_type",
        "accommodates", "bedrooms", "bathrooms_clean",
        "latitude", "longitude", "neighbourhood_cleansed",
        "has_price", "instant_bookable", "license"
    ]].copy()
    dim_listing = dim_listing.rename(columns={
        "id": "listing_id",
        "bathrooms_clean": "bathrooms"
    })

    # bringing neighbourhood_id
    dim_listing = dim_listing.merge(
        dim_neighbourhood[["neighbourhood_cleansed", "neighbourhood_id"]],
        on="neighbourhood_cleansed", how="left"
    )
    con.execute("DROP TABLE IF EXISTS dim_listing")
    con.execute("CREATE TABLE dim_listing AS SELECT * FROM dim_listing")
    logger.info(f"dim_listing: {len(dim_listing):,} rows")

    # dim_date (generated)

    dates = pd.to_datetime(calendar["date"].unique())
    dim_date = pd.DataFrame({
        "date_key": dates.strftime("%Y-%m-%d"),
        "full_date": dates,
        "year": dates.year,
        "month": dates.month,
        "month_name": dates.strftime("%B"),
        "day_of_week": dates.dayofweek,        # 0=Monday
        "day_name": dates.strftime("%A"),
        "is_weekend": dates.dayofweek >= 5,
        "quarter": dates.quarter,
    }).sort_values("full_date").reset_index(drop=True)
    con.execute("DROP TABLE IF EXISTS dim_date")
    con.execute("CREATE TABLE dim_date AS SELECT * FROM dim_date")
    logger.info(f"dim_date: {len(dim_date):,} rows")

    # fact_listing_day
    # Grain - one listing × one calendar day
    fact = calendar[["listing_id", "date", "available",
                     "minimum_nights", "maximum_nights"]].copy()
    fact["date_key"] = fact["date"]
    fact["is_available"] = fact["available"].str.lower().eq("t")
    fact = fact.drop(columns=["available", "date"])

    # Handle both old and new column name gracefully.
    occ_col = "forward_unavailability_rate" if "forward_unavailability_rate" in master.columns \
        else "occupancy_rate_proxy"
    logger.info(f"Using occupancy column: '{occ_col}'")

    listing_metrics = master[[
        "id", "price_clean", "review_scores_rating",
        "number_of_reviews", occ_col,
        "estimated_occupancy_l365d", "estimated_revenue_l365d",
        "host_id"
    ]].rename(columns={
        "id": "listing_id",
        "price_clean": "price",
        occ_col: "forward_unavailability_rate"
    })

    fact = fact.merge(listing_metrics, on="listing_id", how="left")
    con.execute("DROP TABLE IF EXISTS fact_listing_day")
    con.execute("CREATE TABLE fact_listing_day AS SELECT * FROM fact")
    logger.info(f"fact_listing_day: {len(fact):,} rows")


    logger.info("\n--- ANALYTICAL QUERIES AGAINST STAR SCHEMA ---")

    q1 = con.execute("""
        SELECT n.neighbourhood_cleansed,
               ROUND(AVG(f.price), 2) AS avg_price,
               COUNT(DISTINCT f.listing_id) AS listing_count
        FROM fact_listing_day f
        JOIN dim_listing l USING (listing_id)
        JOIN dim_neighbourhood n USING (neighbourhood_id)
        WHERE f.price IS NOT NULL
        GROUP BY n.neighbourhood_cleansed
        ORDER BY avg_price DESC
        LIMIT 10
    """).df()
    print("\nTop 10 neighbourhoods by average price:\n", q1.to_string(index=False))

    q2 = con.execute("""
        SELECT h.is_superhost,
               ROUND(AVG(f.price), 2) AS avg_price,
               ROUND(AVG(f.review_scores_rating), 2) AS avg_rating,
               COUNT(DISTINCT f.listing_id) AS listings
        FROM fact_listing_day f
        JOIN dim_host h USING (host_id)
        WHERE f.price IS NOT NULL
        GROUP BY h.is_superhost
    """).df()
    print("\nSuperhost vs non-superhost pricing:\n", q2.to_string(index=False))

    q3 = con.execute("""
        SELECT d.is_weekend,
               ROUND(AVG(f.price), 2) AS avg_price,
               ROUND(AVG(CAST(f.is_available AS INT)) * 100, 1) AS availability_pct
        FROM fact_listing_day f
        JOIN dim_date d USING (date_key)
        WHERE f.price IS NOT NULL
        GROUP BY d.is_weekend
    """).df()
    print("\nWeekend vs weekday pricing:\n", q3.to_string(index=False))

    con.close()
    logger.info(f"Star schema saved to {db_path}")


if __name__ == "__main__":
    build_star_schema(
        processed_dir=Path("data/processed"),
        db_path=Path("data/processed/airbnb_nyc.duckdb")
    )