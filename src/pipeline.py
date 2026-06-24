"""
The single entry point that runs the full pipeline in order.
"""
import argparse
import logging
import time
from pathlib import Path

from ingest import load_city_data, generate_data_quality_report, \
    detect_duplicates, validate_domain_rules, detect_outliers_iqr
from clean import clean_listings
from enrich import build_master_table
from model import build_star_schema

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("reports/pipeline.log", mode="w"),
    ]
)
logger = logging.getLogger(__name__)


def run_pipeline(raw_dir: Path, processed_dir: Path, db_path: Path) -> None:
    start = time.time()
    metadata = {"raw_dir": str(raw_dir), "started_at": time.strftime("%Y-%m-%dT%H:%M:%S")}

    # 1. Ingest
    logger.info("=" * 60)
    logger.info("STEP 1 — INGESTION & PROFILING")
    logger.info("=" * 60)
    dfs = load_city_data(raw_dir)
    generate_data_quality_report(dfs, Path("reports/data_quality_report.csv"))

    detect_duplicates(dfs["listings"], ["id"], "listings")
    detect_duplicates(dfs["reviews"], ["id"], "reviews")
    detect_duplicates(dfs["calendar"], ["listing_id", "date"], "calendar")
    validate_domain_rules(dfs["listings"])

    for col in ["accommodates", "number_of_reviews", "minimum_nights"]:
        outliers = detect_outliers_iqr(dfs["listings"], col)
        if len(outliers):
            logger.info(f"Outliers in '{col}': {outliers.sum():,}")

    metadata["ingestion_rows"] = {k: len(v) for k, v in dfs.items()}

    # 2. Clean
    logger.info("=" * 60)
    logger.info("STEP 2 — CLEANING & STANDARDIZATION")
    logger.info("=" * 60)
    listings_raw = dfs["listings"]
    listings_clean = clean_listings(listings_raw)
    processed_dir.mkdir(parents=True, exist_ok=True)
    listings_clean.to_csv(processed_dir / "listings_clean.csv", index=False)
    logger.info(f"Cleaned listings saved: {listings_clean.shape}")
    metadata["cleaning_output_rows"] = len(listings_clean)

    # 3. Enrich
    logger.info("=" * 60)
    logger.info("STEP 3 — ENRICHMENT & JOINING")
    logger.info("=" * 60)
    master = build_master_table(raw_dir, processed_dir)
    metadata["master_table_cols"] = master.shape[1]

    # 4. Model
    logger.info("=" * 60)
    logger.info("STEP 4 — DATA MODELING (STAR SCHEMA)")
    logger.info("=" * 60)
    build_star_schema(processed_dir, db_path)

    # Metadata log
    elapsed = round(time.time() - start, 1)
    metadata["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    metadata["elapsed_seconds"] = elapsed
    logger.info("=" * 60)
    logger.info(f"PIPELINE COMPLETE in {elapsed}s")
    logger.info(f"Metadata: {metadata}")
    logger.info("=" * 60)

    import json
    with open("reports/pipeline_metadata.json", "w") as f:
        json.dump(metadata, f, indent=2)
    logger.info("Pipeline metadata saved -> reports/pipeline_metadata.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--city", default="nyc", help="City identifier (for future multi-city support)")
    args = parser.parse_args()
    logger.info(f"Running pipeline for city: {args.city}")

    run_pipeline(
        raw_dir=Path("data/raw"),
        processed_dir=Path("data/processed"),
        db_path=Path("data/processed/airbnb_nyc.duckdb")
    )