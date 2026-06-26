#!/usr/bin/env python3
"""
slack_alert.py
--------------
Posts a Slack digest of violations and outliers to the governance channel.
Only fires if there are findings to report.
"""

import os
import json
import sys
from pathlib import Path
from datetime import date

try:
    import requests
except ImportError:
    print("ERROR: requests not installed. Run: pip install requests")
    sys.exit(1)

SLACK_WEBHOOK_URL = os.environ.get("SLACK_WEBHOOK_URL", "")


def post(payload: dict):
    if not SLACK_WEBHOOK_URL:
        print("No SLACK_WEBHOOK_URL set — skipping Slack notification")
        return
    resp = requests.post(SLACK_WEBHOOK_URL, json=payload)
    resp.raise_for_status()


def main():
    outliers = json.loads(Path("results/outliers.json").read_text())
    stats = json.loads(Path("results/summary_stats.json").read_text())
    run_date = date.today().isoformat()

    violations = [o for o in outliers if o["classification"] == "VIOLATION"]
    flagged = [o for o in outliers if o["classification"] == "OUTLIER"]

    if not violations and not flagged:
        print("No violations or outliers — skipping Slack alert")
        return

    # Summary header block
    blocks = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": f"API Governance Audit — {run_date}"},
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"*{len(stats)} apps audited* | "
                    f":rotating_light: *{len(violations)} violations* | "
                    f":large_orange_square: *{len(flagged)} outliers*"
                ),
            },
        },
        {"type": "divider"},
    ]

    # Violations section
    if violations:
        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": "*:rotating_light: Violations — always-denied endpoints called*"},
        })
        # Group by app
        by_app: dict[str, list] = {}
        for v in violations:
            by_app.setdefault(v["app_name"], []).append(v)
        for app_name, items in list(by_app.items())[:10]:  # cap at 10 apps
            ep_list = "\n".join(
                f"  • `{i['method']} {i['endpoint']}` — {i['call_count']:,} calls, {i['tenant_count']} tenants"
                for i in items[:5]
            )
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*{app_name}* ({items[0]['category']})\n{ep_list}",
                },
            })
        blocks.append({"type": "divider"})

    # Outliers section (abbreviated)
    if flagged:
        by_app_outlier: dict[str, int] = {}
        for o in flagged:
            by_app_outlier[o["app_name"]] = by_app_outlier.get(o["app_name"], 0) + 1
        outlier_lines = "\n".join(
            f"• *{name}* — {count} non-canonical endpoint{'s' if count > 1 else ''}"
            for name, count in sorted(by_app_outlier.items(), key=lambda x: -x[1])[:15]
        )
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*:large_orange_square: Outliers — non-canonical endpoint calls*\n{outlier_lines}",
            },
        })
        blocks.append({"type": "divider"})

    blocks.append({
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": "Full reports committed to `reports/` in the governance repo. WIF tracker updated.",
        },
    })

    post({"blocks": blocks})
    print(f"Slack alert posted: {len(violations)} violations, {len(flagged)} outliers")


if __name__ == "__main__":
    main()
