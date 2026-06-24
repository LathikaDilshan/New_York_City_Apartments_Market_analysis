"""
Ingestion, profiling, and validation for Inside Airbnb data.
"""
import pandas as pd
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger(__name__)

EXPECTED_FILES = {
    "listings": "listings.csv",
    "listings_summary": "listings_summary.csv",
    "calendar": "calendar.csv",
    "reviews": "reviews.csv",
    "reviews_summary": "reviews_summary.csv",
    "neighbourhoods": "neighbourhoods.csv",
}

# Minimal "core" columns the pipeline actually depends on, not the full
# schema. Extra/missing columns around this core are fine and expected.
REQUIRED_COLUMNS = {
    "listings": ["id", "host_id", "latitude", "longitude", "room_type",
                 "accommodates", "price", "neighbourhood_cleansed"],
    "calendar": ["listing_id", "date", "available"],
    "reviews": ["listing_id", "id", "date", "comments"],
    "reviews_summary": ["listing_id", "date"],
    "neighbourhoods": ["neighbourhood_group", "neighbourhood"],
}


def load_city_data(raw_dir: Path) -> dict:
    dfs = {}
    for name, filename in EXPECTED_FILES.items():
        filepath = raw_dir / filename
        if not filepath.exists():
            raise FileNotFoundError(f"Expected file missing: {filepath}")
        logger.info(f"Loading {filename}...")
        dfs[name] = pd.read_csv(filepath, low_memory=False)
        logger.info(f"  -> {dfs[name].shape[0]:,} rows x {dfs[name].shape[1]} cols")
    return dfs


def validate_schema(dfs: dict) -> None:
    """Check minimal required columns exist per table.
    """
    for name, required in REQUIRED_COLUMNS.items():
        if name not in dfs:
            continue
        missing = [c for c in required if c not in dfs[name].columns]
        if missing:
            logger.warning(f"{name}: MISSING required columns: {missing}")
        else:
            logger.info(f"{name}: required columns OK ({dfs[name].shape[1]} total columns)")


def profile_dataset(df: pd.DataFrame, name: str) -> pd.DataFrame:
    profile = pd.DataFrame({
        "dtype": df.dtypes.astype(str),
        "n_missing": df.isna().sum(),
        "pct_missing": (df.isna().mean() * 100).round(2),
        "n_unique": df.nunique(),
    })
    profile.insert(0, "table", name)
    profile.insert(1, "column", profile.index)
    return profile.reset_index(drop=True)


def generate_data_quality_report(dfs: dict, output_path: Path) -> pd.DataFrame:
    report = pd.concat([profile_dataset(df, name) for name, df in dfs.items()], ignore_index=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    report.to_csv(output_path, index=False)
    logger.info(f"Data quality report saved -> {output_path}")
    return report


def detect_duplicates(df: pd.DataFrame, subset: list, name: str) -> int:
    missing = [c for c in subset if c not in df.columns]
    if missing:
        logger.warning(f"{name}: can't check duplicates, missing columns {missing}")
        return -1
    n_dupes = int(df.duplicated(subset=subset).sum())
    logger.info(f"{name}: {n_dupes:,} duplicate rows on {subset}")
    return n_dupes


def validate_domain_rules(listings: pd.DataFrame) -> pd.DataFrame:
    """Only runs a check if its required column actually exists."""
    flags = pd.DataFrame(index=listings.index)
    checks = {
        "invalid_lat": ("latitude", lambda s: ~s.between(-90, 90)),
        "invalid_lon": ("longitude", lambda s: ~s.between(-180, 180)),
        "bad_accommodates": ("accommodates", lambda s: s <= 0),
        "bad_beds": ("beds", lambda s: s < 0),
    }
    for flag_name, (col, check_fn) in checks.items():
        if col in listings.columns:
            flags[flag_name] = check_fn(listings[col])
        else:
            logger.warning(f"Skipping '{flag_name}': column '{col}' not found")
    n_flagged = int(flags.any(axis=1).sum()) if not flags.empty else 0
    logger.info(f"{n_flagged:,} listings flagged by domain validation rules")
    return flags


def detect_outliers_iqr(df: pd.DataFrame, column: str, multiplier: float = 1.5) -> pd.Series:
    if column not in df.columns:
        logger.warning(f"Column '{column}' not found, skipping outlier check")
        return pd.Series(dtype=bool)
    series = df[column]
    q1, q3 = series.quantile([0.25, 0.75])
    iqr = q3 - q1
    lower, upper = q1 - multiplier * iqr, q3 + multiplier * iqr
    is_outlier = ~series.between(lower, upper)
    is_outlier[series.isna()] = False
    return is_outlier


if __name__ == "__main__":
    raw_dir = Path("data/raw")
    dfs = load_city_data(raw_dir)

    validate_schema(dfs)
    generate_data_quality_report(dfs, Path("reports/data_quality_report.csv"))

    detect_duplicates(dfs["listings"], ["id"], "listings")
    detect_duplicates(dfs["reviews"], ["id"], "reviews")
    detect_duplicates(dfs["calendar"], ["listing_id", "date"], "calendar")

    flags = validate_domain_rules(dfs["listings"])

    for col in ["accommodates", "number_of_reviews", "availability_365", "minimum_nights", "beds"]:
        n_missing = dfs["listings"][col].isna().sum()
        outliers = detect_outliers_iqr(dfs["listings"], col)
        n_outliers = int(outliers.sum()) if len(outliers) else 0
        logger.info(f"'{col}': {n_missing:,} missing | {n_outliers:,} outliers (IQR)")