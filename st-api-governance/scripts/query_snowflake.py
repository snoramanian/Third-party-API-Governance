#!/usr/bin/env python3
"""
query_snowflake.py
------------------
Queries Snowflake for endpoint usage per third-party app over a rolling
90-day window. Outputs results/raw_usage.json for the classify step.

Usage:
    python scripts/query_snowflake.py [--app-id <PUBLICID>]

Args:
    --app-id   Optional. Restrict query to a single app's PUBLICID.
               If omitted, queries all known partner apps.
"""

import os
import json
import argparse
import sys
from datetime import datetime
from pathlib import Path

try:
    import snowflake.connector
except ImportError:
    print("ERROR: snowflake-connector-python not installed. Run: pip install snowflake-connector-python")
    sys.exit(1)


QUERY = """
WITH app_categories AS (
    SELECT
        a.PUBLICID                          AS app_id,
        a.APPNAME                           AS app_name,
        a.DESCRIPTION                       AS description
    FROM TENANT_DATA.API.APPLICATION a
    WHERE 1=1
    {app_filter}
),
endpoint_usage AS (
    SELECT
        ac.app_id,
        ac.app_name,
        lm.ENDPOINT                         AS endpoint,
        lm.METHOD                           AS http_method,
        COUNT(*)                            AS call_count,
        COUNT(DISTINCT lm.TENANTID)         AS tenant_count,
        MIN(lm.CREATEDON)                   AS first_seen,
        MAX(lm.CREATEDON)                   AS last_seen
    FROM TENANT_DATA.API.LOG_METRICS lm
    JOIN TENANT_DATA.API.CLIENTCLAIMS cc
        ON lm.RESOURCEID = cc.RESOURCEID
    JOIN app_categories ac
        ON cc.PUBLICID = ac.app_id
    WHERE lm.CREATEDON >= DATEADD('day', -90, CURRENT_DATE())
    GROUP BY ac.app_id, ac.app_name, lm.ENDPOINT, lm.METHOD
),
declared_scopes AS (
    SELECT
        a.PUBLICID                          AS app_id,
        sv.SCOPES                           AS scope_string,
        sv.VERSION                          AS scope_version
    FROM TENANT_DATA.API.APPLICATION a
    JOIN (
        SELECT APPID, SCOPES, VERSION,
               ROW_NUMBER() OVER (PARTITION BY APPID ORDER BY VERSION DESC) AS rn
        FROM TENANT_DATA.API.APPSCOPESVERSIONS
    ) sv ON sv.APPID = a.ID AND sv.rn = 1
    JOIN app_categories ac ON ac.app_id = a.PUBLICID
)
SELECT
    eu.app_id,
    eu.app_name,
    eu.endpoint,
    eu.http_method,
    eu.call_count,
    eu.tenant_count,
    eu.first_seen,
    eu.last_seen,
    ds.scope_string         AS declared_scopes,
    ds.scope_version        AS declared_scope_version
FROM endpoint_usage eu
LEFT JOIN declared_scopes ds ON ds.app_id = eu.app_id
ORDER BY eu.app_id, eu.call_count DESC
"""


def get_connection():
    return snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        password=os.environ["SNOWFLAKE_PASSWORD"],
        warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE", "COMPUTE_WH"),
        database=os.environ.get("SNOWFLAKE_DATABASE", "TENANT_DATA"),
        schema=os.environ.get("SNOWFLAKE_SCHEMA", "API"),
    )


def run_query(app_id: str | None = None) -> list[dict]:
    app_filter = ""
    if app_id:
        app_filter = f"AND a.PUBLICID = '{app_id}'"

    query = QUERY.format(app_filter=app_filter)

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(query)
        cols = [col[0].lower() for col in cur.description]
        rows = [dict(zip(cols, row)) for row in cur.fetchall()]
        # Snowflake datetime → ISO string
        for row in rows:
            for k in ("first_seen", "last_seen"):
                if row.get(k) and hasattr(row[k], "isoformat"):
                    row[k] = row[k].isoformat()
        return rows
    finally:
        conn.close()


def group_by_app(rows: list[dict]) -> dict:
    apps: dict[str, dict] = {}
    for row in rows:
        aid = row["app_id"]
        if aid not in apps:
            apps[aid] = {
                "app_id": aid,
                "app_name": row["app_name"],
                "declared_scopes": row.get("declared_scopes", ""),
                "declared_scope_version": row.get("declared_scope_version"),
                "endpoints": [],
            }
        apps[aid]["endpoints"].append({
            "endpoint": row["endpoint"],
            "method": row["http_method"],
            "call_count": row["call_count"],
            "tenant_count": row["tenant_count"],
            "first_seen": row["first_seen"],
            "last_seen": row["last_seen"],
        })
    return apps


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--app-id", default=None, help="Restrict to a single app PUBLICID")
    args = parser.parse_args()

    print(f"[{datetime.utcnow().isoformat()}] Querying Snowflake...")
    rows = run_query(app_id=args.app_id)
    print(f"[{datetime.utcnow().isoformat()}] Retrieved {len(rows)} rows across {len(set(r['app_id'] for r in rows))} apps")

    grouped = group_by_app(rows)

    out_dir = Path("results")
    out_dir.mkdir(exist_ok=True)
    out_path = out_dir / "raw_usage.json"
    out_path.write_text(json.dumps(grouped, indent=2))
    print(f"[{datetime.utcnow().isoformat()}] Written to {out_path}")

    # Also write app count for downstream steps
    (out_dir / "app_count.txt").write_text(str(len(grouped)))


if __name__ == "__main__":
    main()
