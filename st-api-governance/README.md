# ServiceTitan API Governance Automation

Automated governance pipeline for third-party partner API scope compliance.
Runs on a weekly schedule (or manually) to audit every registered partner app
against its declared category's canonical scope set.

## What it does

| Job | Purpose |
|---|---|
| `query-snowflake` | Pulls endpoint usage per app ID over a rolling 90-day window |
| `classify-endpoints` | Labels each endpoint as Core / Common / Outlier per partner category |
| `generate-report` | Writes a per-app Markdown report committed back to `reports/` |
| `update-airtable` | Syncs classification results into the WIF tracker |
| `slack-alert` | Posts a digest of outlier findings to the governance Slack channel |

## Secrets required

Set these in **Settings → Secrets and variables → Actions**:

| Secret | Description |
|---|---|
| `SNOWFLAKE_ACCOUNT` | e.g. `jw56142.west-us-2.azure` |
| `SNOWFLAKE_USER` | Service account username |
| `SNOWFLAKE_PASSWORD` | Service account password |
| `SNOWFLAKE_WAREHOUSE` | Compute warehouse name |
| `SNOWFLAKE_DATABASE` | e.g. `TENANT_DATA` |
| `SNOWFLAKE_SCHEMA` | e.g. `API` |
| `AIRTABLE_API_KEY` | Airtable personal access token |
| `AIRTABLE_BASE_ID` | `appeanQcmn7WnfSUJ` |
| `AIRTABLE_TABLE_ID` | `tblgt6Vm4pVCjU1wu` |
| `SLACK_WEBHOOK_URL` | Incoming webhook URL for governance channel |

## Running manually

Go to **Actions → API Governance Audit → Run workflow**.
You can optionally pass a specific `app_id` to audit a single partner.

## Report output

Each run produces:
- `reports/YYYY-MM-DD/summary.md` — full cross-partner summary
- `reports/YYYY-MM-DD/<app_id>.md` — per-app breakdown
- `reports/YYYY-MM-DD/outliers.json` — machine-readable outlier list for downstream use

## Config

Edit `config/canonical_scopes.json` to update the allowed scope set per category.
Edit `config/app_categories.json` to add or reclassify partner apps.
