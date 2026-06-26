#!/usr/bin/env python3
"""
update_airtable.py
------------------
Syncs classification results from results/summary_stats.json into the
Airtable WIF tracker (base appeanQcmn7WnfSUJ, table tblgt6Vm4pVCjU1wu).

Matches records by app name (case-insensitive substring match against
the Partner Name field) and updates:
  - Last Audit Date
  - Endpoint Compliance %
  - Violation Count
  - Outlier Count
  - Governance Flag (sets to "Needs Review" or "Compliant")
"""

import os
import json
import sys
import time
from pathlib import Path
from datetime import date

try:
    import requests
except ImportError:
    print("ERROR: requests not installed. Run: pip install requests")
    sys.exit(1)

AIRTABLE_BASE_ID = os.environ.get("AIRTABLE_BASE_ID", "appeanQcmn7WnfSUJ")
AIRTABLE_TABLE_ID = os.environ.get("AIRTABLE_TABLE_ID", "tblgt6Vm4pVCjU1wu")
AIRTABLE_API_KEY = os.environ["AIRTABLE_API_KEY"]

HEADERS = {
    "Authorization": f"Bearer {AIRTABLE_API_KEY}",
    "Content-Type": "application/json",
}

BASE_URL = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{AIRTABLE_TABLE_ID}"

# Field IDs in your WIF tracker — update these if field IDs differ
FIELD_PARTNER_NAME = "fldfvRK5VpRJTU0G0"
FIELD_LAST_AUDIT_DATE = "fldLastAuditDate"       # update with real field ID
FIELD_COMPLIANCE_PCT = "fldCompliancePct"         # update with real field ID
FIELD_VIOLATION_COUNT = "fldViolationCount"        # update with real field ID
FIELD_OUTLIER_COUNT = "fldOutlierCount"            # update with real field ID
FIELD_GOVERNANCE_FLAG = "fldGovernanceFlag"        # update with real field ID


def fetch_all_records() -> list[dict]:
    records = []
    offset = None
    while True:
        params = {"fields[]": FIELD_PARTNER_NAME}
        if offset:
            params["offset"] = offset
        resp = requests.get(BASE_URL, headers=HEADERS, params=params)
        resp.raise_for_status()
        data = resp.json()
        records.extend(data.get("records", []))
        offset = data.get("offset")
        if not offset:
            break
        time.sleep(0.2)
    return records


def find_record(records: list[dict], app_name: str) -> str | None:
    name_lower = app_name.lower()
    for r in records:
        partner = r.get("fields", {}).get(FIELD_PARTNER_NAME, "")
        if isinstance(partner, str) and (
            name_lower in partner.lower() or partner.lower() in name_lower
        ):
            return r["id"]
    return None


def patch_record(record_id: str, fields: dict):
    resp = requests.patch(
        f"{BASE_URL}/{record_id}",
        headers=HEADERS,
        json={"fields": fields},
    )
    resp.raise_for_status()
    return resp.json()


def main():
    stats = json.loads(Path("results/summary_stats.json").read_text())
    run_date = date.today().isoformat()

    print("Fetching all Airtable records...")
    all_records = fetch_all_records()
    print(f"Found {len(all_records)} records in WIF tracker")

    updated = 0
    not_found = []

    for app_id, s in stats.items():
        record_id = find_record(all_records, s["app_name"])
        if not record_id:
            not_found.append(s["app_name"])
            continue

        is_compliant = s["VIOLATION"] == 0 and s["OUTLIER"] == 0
        governance_flag = "Compliant" if is_compliant else (
            "Violation" if s["VIOLATION"] > 0 else "Needs Review"
        )

        fields = {
            FIELD_LAST_AUDIT_DATE: run_date,
            FIELD_COMPLIANCE_PCT: s["compliance_pct"],
            FIELD_VIOLATION_COUNT: s["VIOLATION"],
            FIELD_OUTLIER_COUNT: s["OUTLIER"],
            FIELD_GOVERNANCE_FLAG: governance_flag,
        }

        try:
            patch_record(record_id, fields)
            print(f"  Updated: {s['app_name']} ({governance_flag})")
            updated += 1
        except Exception as e:
            print(f"  ERROR updating {s['app_name']}: {e}")

        time.sleep(0.2)  # Airtable rate limit: 5 req/sec

    print(f"\nAirtable sync complete: {updated} updated, {len(not_found)} not matched")
    if not_found:
        print("Not matched in WIF tracker:")
        for name in not_found:
            print(f"  - {name}")


if __name__ == "__main__":
    main()
