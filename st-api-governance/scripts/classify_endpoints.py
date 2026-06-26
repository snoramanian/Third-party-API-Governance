#!/usr/bin/env python3
"""
classify_endpoints.py
---------------------
Reads results/raw_usage.json and config/canonical_scopes.json +
config/app_categories.json, then classifies each endpoint per app as:

  - CORE         : In the canonical allowed list for this category
  - NEEDS_REVIEW : In the requires_justification list
  - OUTLIER      : Not in canonical set; called by minority of apps in category
  - VIOLATION    : In the always_denied list — immediate escalation required
  - UNKNOWN_CAT  : App category not yet mapped

Writes:
  results/classified.json     — full detail
  results/outliers.json       — only OUTLIER + VIOLATION rows
  results/summary_stats.json  — counts per app for downstream reporting
"""

import json
from pathlib import Path
from datetime import datetime
from collections import defaultdict


def load(path: str) -> dict | list:
    return json.loads(Path(path).read_text())


def resolve_category(app_name: str, categories: dict) -> str:
    name_lower = app_name.lower()
    for category, patterns in categories.items():
        for pattern in patterns:
            if pattern.lower() in name_lower:
                return category
    return "UNKNOWN_CAT"


def classify_endpoint(endpoint: str, method: str, category: str, canonical: dict) -> str:
    if category == "UNKNOWN_CAT":
        return "UNKNOWN_CAT"

    cat_rules = canonical.get(category, {})
    allowed = cat_rules.get("allowed_scopes", [])
    needs_review = cat_rules.get("requires_justification", [])
    denied = cat_rules.get("always_denied", [])

    # Normalize endpoint → scope-like key for matching
    # e.g. /api/v2/appointments → appointments
    # Adjust this normalization to match your actual endpoint format
    ep_key = endpoint.strip("/").split("/")[-1].lower()
    ep_full = endpoint.lower()

    def matches(scope_list):
        for s in scope_list:
            base = s.split(":")[0].lower()
            if base in ep_full or base in ep_key:
                return True
        return False

    if matches(denied):
        return "VIOLATION"
    if matches(allowed):
        return "CORE"
    if matches(needs_review):
        return "NEEDS_REVIEW"
    return "OUTLIER"


def main():
    raw: dict = load("results/raw_usage.json")
    canonical: dict = load("config/canonical_scopes.json")
    categories: dict = load("config/app_categories.json")

    # Build per-category endpoint usage maps for outlier % calculation
    # endpoint → set of app_ids that call it, grouped by category
    category_endpoint_apps: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))

    for app_id, app_data in raw.items():
        cat = resolve_category(app_data["app_name"], categories)
        for ep in app_data["endpoints"]:
            key = f"{ep['method']}:{ep['endpoint']}"
            category_endpoint_apps[cat][key].add(app_id)

    # Count apps per category for percentage calculation
    category_app_counts: dict[str, int] = defaultdict(int)
    for app_id, app_data in raw.items():
        cat = resolve_category(app_data["app_name"], categories)
        category_app_counts[cat] += 1

    classified = {}
    outliers = []
    summary_stats = {}

    for app_id, app_data in raw.items():
        cat = resolve_category(app_data["app_name"], categories)
        total_apps_in_cat = category_app_counts[cat]

        classified_endpoints = []
        counts = {"CORE": 0, "NEEDS_REVIEW": 0, "OUTLIER": 0, "VIOLATION": 0, "UNKNOWN_CAT": 0}

        for ep in app_data["endpoints"]:
            key = f"{ep['method']}:{ep['endpoint']}"
            apps_using = len(category_endpoint_apps[cat][key])
            pct_of_cat = round(100.0 * apps_using / max(total_apps_in_cat, 1), 1)

            classification = classify_endpoint(ep["endpoint"], ep["method"], cat, canonical)

            # Demote to OUTLIER if fewer than 50% of category apps use it
            # and it's not already flagged as VIOLATION or NEEDS_REVIEW
            if classification == "CORE" and pct_of_cat < 50:
                classification = "OUTLIER"

            entry = {
                **ep,
                "classification": classification,
                "category": cat,
                "pct_of_category_apps_using": pct_of_cat,
                "apps_in_category_using_this": apps_using,
            }
            classified_endpoints.append(entry)
            counts[classification] = counts.get(classification, 0) + 1

            if classification in ("OUTLIER", "VIOLATION"):
                outliers.append({
                    "app_id": app_id,
                    "app_name": app_data["app_name"],
                    "category": cat,
                    **entry,
                })

        classified[app_id] = {
            "app_id": app_id,
            "app_name": app_data["app_name"],
            "category": cat,
            "declared_scopes": app_data.get("declared_scopes", ""),
            "endpoint_classifications": classified_endpoints,
            "counts": counts,
        }

        summary_stats[app_id] = {
            "app_name": app_data["app_name"],
            "category": cat,
            "total_endpoints_called": len(classified_endpoints),
            **counts,
            "compliance_pct": round(
                100.0 * counts["CORE"] / max(len(classified_endpoints), 1), 1
            ),
        }

    out = Path("results")
    out.mkdir(exist_ok=True)

    (out / "classified.json").write_text(json.dumps(classified, indent=2))
    (out / "outliers.json").write_text(json.dumps(outliers, indent=2))
    (out / "summary_stats.json").write_text(json.dumps(summary_stats, indent=2))

    total_violations = sum(1 for o in outliers if o["classification"] == "VIOLATION")
    total_outliers = sum(1 for o in outliers if o["classification"] == "OUTLIER")

    print(f"[{datetime.utcnow().isoformat()}] Classification complete")
    print(f"  Apps processed : {len(classified)}")
    print(f"  Violations     : {total_violations}")
    print(f"  Outliers       : {total_outliers}")

    # Set output for GitHub Actions
    print(f"::set-output name=violation_count::{total_violations}")
    print(f"::set-output name=outlier_count::{total_outliers}")


if __name__ == "__main__":
    main()
