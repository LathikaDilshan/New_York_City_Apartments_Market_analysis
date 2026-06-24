# Engineering Decision Log
## Expernetic Data Engineering Assignment - NYC Airbnb

---

## Decision 1: City Pivot - Melbourne → New York City
**Date:** Day 1
**Options considered:**
- Continue with Melbourne despite data issues
- Switch to another city

**Decision:** Switched to New York City.

**Rationale:** Systematic investigation of Melbourne's Inside Airbnb
snapshot revealed price data was ~100% null in both listings.csv and
calendar.csv. Since price underpins nearly every downstream task
(EDA distributions, hypothesis testing, regression, ML pricing),
proceeding with Melbourne would have made ~half the assignment
unworkable.

**Trade-offs accepted:** Lost ~half a day of setup work on Melbourne.
Gained a well-documented data quality investigation that itself became
a report finding.

---

## Decision 2: Price Field — price_quote_price_per_night over price
**Options considered:**
- Parse the string `price` field (e.g. "$120.00") using regex/str.replace
- Use `price_quote_price_per_night` (already numeric, same values)

**Decision:** Used `price_quote_price_per_night` as canonical price.

**Rationale:** Both fields contain identical values at identical
completeness (40.9% null). The quote field is already float64 —
no parsing required, no risk of currency-stripping bugs on edge
cases (e.g. "$1,200.00" thousands separator).

**Trade-offs accepted:** Slightly less transparent naming — mitigated
by renaming to `price_clean` in the cleaning step.

---

## Decision 3: Missing Price — Flag, Don't Impute
**Options considered:**
- Impute missing prices with neighbourhood median
- Fill with city-wide median
- Flag as non-bookable and exclude from price analysis

**Decision:** Created `has_price` boolean flag. Excluded price-null
rows from price-dependent analysis only — retained for all other
analysis (supply counts, geography, host analysis).

**Rationale:** Investigation showed missing price correlates strongly
with missing license (46% null for unlicensed vs 11% for licensed
listings), suggesting Local Law 18 non-compliance as the primary
driver. These listings are not bookable — imputing a price would
misrepresent their actual market status.

**Trade-offs accepted:** Reduces price analysis sample from 35,036
to ~20,700 listings. Accepted as necessary for analytical integrity.

---

## Decision 4: Neighbourhood Field — neighbourhood_cleansed
**Options considered:**
- `neighbourhood` (free text typed by host)
- `neighbourhood_cleansed` (matched against official geographic boundaries)

**Decision:** Used `neighbourhood_cleansed` exclusively for all
geographic analysis.

**Rationale:** `neighbourhood` is host-entered free text — frequently
inflated toward trendier-sounding nearby areas (e.g. "SoHo" instead
of "Chinatown"). `neighbourhood_cleansed` is matched by Inside Airbnb
against official boundary data, making it consistent and reliable
for aggregation.

**Trade-offs accepted:** None meaningful — neighbourhood_cleansed is
strictly more reliable for analytical purposes.

---

## Decision 5: Host Count Field — calculated_host_listings_count
**Options considered:**
- `host_listings_count` (host self-reported)
- `calculated_host_listings_count` (Inside Airbnb's own scraped count)

**Decision:** Used `calculated_host_listings_count`.

**Rationale:** Host self-reported counts can include listings on other
platforms or historical listings no longer active. Inside Airbnb's
calculated count reflects only current active Airbnb listings,
consistent with what we're analysing.

**Trade-offs accepted:** None — calculated count is strictly more
appropriate for this analysis.

---

## Decision 6: Occupancy Metric Naming
**Options considered:**
- Use calendar-derived occupancy as the primary occupancy metric
- Use Inside Airbnb's estimated_occupancy_l365d
- Retain both under distinct names

**Decision:** Retained both under distinct, explicit names:
- `forward_unavailability_rate` — % of next 365 days marked
  unavailable (from calendar.csv)
- `estimated_occupancy_l365d` — Inside Airbnb's own backward-looking
  review-inferred estimate (nights booked, past 365 days)

**Rationale:** QA cross-check revealed 79.7-point mean absolute
difference between the two metrics. Investigation confirmed they
measure fundamentally different things: one is forward-looking
availability, the other is backward-looking booking inference.
Treating them as interchangeable would be an analytical error.

**Trade-offs accepted:** Slightly more complexity in the master table.
Accepted — precision is worth the extra column.

---

## Decision 7: Schema Validation — Manifest-Based, Not Exact
**Options considered:**
- Validate that all expected columns exist exactly (crash if any missing)
- Validate only a minimal required-column manifest (warn if core
  columns missing, proceed if only non-critical columns differ)

**Decision:** Manifest-based validation with warnings, not exact
schema checking with crashes.

**Rationale:** Discovered that NYC's detailed listings file has 90
columns vs Melbourne's 79, with different naming conventions, and
the two city exports had their file roles reversed. Exact schema
checking would have crashed immediately on any city change —
making the pipeline fragile and non-reusable.

**Trade-offs accepted:** Less strict — a new column added by Inside
Airbnb won't trigger a warning. Mitigated by downstream column-
specific checks in the cleaning step.

---

## Decision 8: Database — DuckDB over SQLite / PostgreSQL
**Options considered:**
- SQLite (lightweight, built into Python)
- PostgreSQL (production-grade, requires server)
- DuckDB (in-process columnar analytical engine)

**Decision:** DuckDB.

**Rationale:** (1) Zero configuration — no server to install or manage.
(2) Native pandas interop — no serialisation overhead. (3) Columnar
execution handles the 12.7M-row calendar file efficiently in memory.
(4) SQL-compatible — all standard analytical queries work unchanged.

**Trade-offs accepted:** Less familiar than SQLite to some reviewers.
DuckDB is increasingly standard in the data engineering ecosystem
and is listed in the assignment's own Technical Toolkit Guidance.

---

## Decision 9: Orchestration — Sequential Python, No DAG Framework
**Options considered:**
- Prefect or Airflow DAG
- Sequential Python script (pipeline.py calls modules in order)

**Decision:** Sequential Python pipeline.

**Rationale:** Single city, single machine, one-week scope.
A DAG framework adds configuration overhead and dependency
complexity that is not proportionate for this use case.

**Trade-offs accepted:** No parallel execution, no retry logic beyond
basic try/catch, no scheduling. Explicitly noted: would switch to
Prefect for 4+ cities or any automated scheduling requirement.

---

## Decision 10: Sections 6/7/8 — Not Attempted
**Rationale:** Assignment brief states it is "intentionally scoped
beyond what can reasonably be completed in one week." Sections 6
(Data Science), 7 (AI/ML), and 8 (Open Innovation) are all labelled
Optional. Prioritising depth in Sections 3 (25% rubric weight) and
4–5 (40% combined) is consistent with the brief's explicit advice
that "a candidate who completes two sections with exceptional depth
will outperform one who attempts all sections superficially."