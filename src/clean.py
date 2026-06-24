"""
Data is cleaned and standardized for Inside Airbnb listings data.
"""
import pandas as pd
import numpy as np
import re
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger(__name__)


def clean_price(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["price_clean"] = df["price_quote_price_per_night"]
    df["has_price"] = df["price_clean"].notna()
    return df


def parse_dates(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for col in ["host_since", "first_review", "last_review", "calendar_last_scraped", "last_scraped"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    return df


def parse_bathrooms(df: pd.DataFrame) -> pd.DataFrame:
    """bathrooms_text holds values like '1.5 baths', 'Half-bath', 'Shared half-bath'."""
    def extract(text):
        if pd.isna(text):
            return np.nan
        text = text.lower()
        if "half" in text:
            return 0.5
        match = re.search(r"(\d+(\.\d+)?)", text)
        return float(match.group(1)) if match else np.nan
    df = df.copy()
    df["bathrooms_clean"] = df["bathrooms_text"].apply(extract)
    return df


def standardize_categoricals(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for col in ["room_type", "property_type", "neighbourhood_cleansed"]:
        if col in df.columns:
            df[col] = df[col].astype(str).str.strip()
    return df


def validate_and_flag(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["flag_negative_price"] = df["price_clean"] < 0
    df["flag_invalid_lat"] = ~df["latitude"].between(-90, 90)
    df["flag_invalid_lon"] = ~df["longitude"].between(-180, 180)
    df["flag_zero_accommodates"] = df["accommodates"] <= 0
    n_flagged = df[[c for c in df.columns if c.startswith("flag_")]].any(axis=1).sum()
    logger.info(f"{n_flagged:,} rows flagged by validation rules (retained, not dropped)")
    return df


def clean_listings(df: pd.DataFrame) -> pd.DataFrame:
    df = clean_price(df)
    df = parse_dates(df)
    df = parse_bathrooms(df)
    df = standardize_categoricals(df)
    df = validate_and_flag(df)
    return df


if __name__ == "__main__":
    raw = pd.read_csv(Path("data/raw/listings.csv"), low_memory=False)
    cleaned = clean_listings(raw)
    Path("data/processed").mkdir(parents=True, exist_ok=True)
    cleaned.to_csv("data/processed/listings_clean.csv", index=False)
    logger.info(f"Saved cleaned listings: {cleaned.shape}")
    print(cleaned["has_price"].value_counts(normalize=True))
    print(cleaned["bathrooms_clean"].describe())