# wp8 — Mini Ad Audit Agent (Google Ads API)

A read-only Python agent that audits Google Ads campaigns, flags underperforming ones, and generates a Markdown report. Built as a portfolio demonstration for AI automation work in paid search.

**No mutations** — every operation is a SELECT-only GAQL query.  
**Demo mode** — runs entirely without API credentials using synthetic data.

---

## Google Ads API Object Hierarchy

Understanding the hierarchy is essential for writing correct GAQL queries.

```
Manager Account (MCC)
└── Customer Account (customer_id)
    └── Campaign
        ├── Campaign Budget
        └── Ad Group
            ├── Ad
            └── Keywords (Keyword / BiddableAdGroupCriterion)
```

| Level | Key fields | Notes |
|---|---|---|
| **Account** | `customer.id`, `customer.descriptive_name` | Top-level billing unit |
| **Campaign** | `campaign.id`, `campaign.name`, `campaign.status`, `campaign_budget.amount_micros` | Controls daily budget, network, bidding strategy |
| **Ad Group** | `ad_group.id`, `ad_group.name`, `ad_group.status` | Groups keywords + ads; sets bids |
| **Ad** | `ad_group_ad.ad.id`, `ad_group_ad.ad.type` | Responsive Search Ads, Display, etc. |
| **Keyword** | `ad_group_criterion.keyword.text`, `ad_group_criterion.keyword.match_type` | BROAD / PHRASE / EXACT |

GAQL (Google Ads Query Language) follows SQL syntax but queries the **resource hierarchy above**. Metrics (`metrics.*`) and segments (`segments.*`) are added as extra columns on any resource.

---

## Quick Start

### 1. Demo mode (no credentials needed)

```bash
# Install only the stdlib — no google-ads package required for demo
python3 ad_audit_agent.py --demo

# Write demo report to a file
python3 ad_audit_agent.py --demo --output demo_report.md
```

The demo runs 5 synthetic campaigns with a realistic mix: healthy brand + retargeting/shopping campaigns, and two flagged campaigns (competitor conquesting with high CPA, broad discovery with zero conversions).

---

### 2. Real mode — step-by-step setup

#### Step A — Get a Test Manager Account

1. Go to [ads.google.com](https://ads.google.com) and sign in with a Google account.
2. Create a new account → choose **Switch to Expert Mode** → **Create an account without a campaign**.
3. To create a **Manager Account (MCC)**, go to [ads.google.com/home/tools/manager-accounts](https://ads.google.com/home/tools/manager-accounts) → **Create a manager account**.
4. Link sub-accounts to your MCC as needed.

#### Step B — Get a Developer Token

1. Sign in to your **Manager Account**.
2. Go to **Tools & Settings → API Center** (top-right gear icon).
3. Fill in the application details form. For testing, you can get a **Basic Access** token immediately.
4. Copy the `developer_token` value.
5. Docs: https://developers.google.com/google-ads/api/docs/first-call/dev-token

> **Test account vs. production:** A Basic Access developer token can only query test accounts until your application is approved. A Test Manager Account is sufficient for development.

#### Step C — Create OAuth2 Credentials

1. Open [Google Cloud Console](https://console.cloud.google.com/).
2. Create a project (or select one) → **APIs & Services → Library** → search **Google Ads API** → Enable.
3. **APIs & Services → Credentials → Create Credentials → OAuth 2.0 Client ID**.
4. Application type: **Desktop app**. Give it a name.
5. Download the JSON — note `client_id` and `client_secret`.

#### Step D — Generate a Refresh Token

```bash
pip install google-ads

# Use the official helper (comes with the library):
python -m google.ads.googleads.oauth2_flow \
    --client_id YOUR_CLIENT_ID \
    --client_secret YOUR_CLIENT_SECRET \
    --scopes https://www.googleapis.com/auth/adwords
```

A browser window will open. Authorise the app. The script prints the `refresh_token`.

#### Step E — Configure credentials

```bash
cp google-ads.yaml.example google-ads.yaml
# Edit google-ads.yaml — fill in developer_token, client_id, client_secret,
# refresh_token, login_customer_id
```

Or use environment variables:

```bash
export GOOGLE_ADS_DEVELOPER_TOKEN="your_token"
export GOOGLE_ADS_CLIENT_ID="your_client_id.apps.googleusercontent.com"
export GOOGLE_ADS_CLIENT_SECRET="your_secret"
export GOOGLE_ADS_REFRESH_TOKEN="your_refresh_token"
export GOOGLE_ADS_LOGIN_CUSTOMER_ID="1234567890"
export GOOGLE_ADS_CUSTOMER_ID="1234567890"
```

#### Step F — Run the agent

```bash
pip install -r requirements.txt

python3 ad_audit_agent.py --customer-id 123-456-7890

# Custom lookback window and file output:
python3 ad_audit_agent.py --customer-id 123-456-7890 --lookback-days 14 --output report.md
```

---

## Audit Rules

| Rule | Default threshold | Rationale |
|---|---|---|
| **High CPA** | > $50 per conversion | Cost-per-acquisition above acceptable unit economics |
| **Low CTR** | < 1% | Indicates poor ad relevance or keyword mismatch |
| **Zero conversions with spend** | 0 conv AND cost > $100 | Budget drain with no measurable return |

Edit `CPA_HIGH_THRESHOLD`, `CTR_LOW_THRESHOLD`, and `ZERO_CONV_MIN_SPEND` at the top of `ad_audit_agent.py` to match client KPIs.

---

## File Structure

```
wp8-google-ads/
├── ad_audit_agent.py       # Main agent
├── requirements.txt        # Dependencies
├── google-ads.yaml.example # Credentials template (safe to commit)
├── .gitignore              # Excludes google-ads.yaml and .env
├── README.md               # This file
├── CHEATSHEET.md           # Google Ads API quick reference
└── LICENSE                 # MIT License
```

---

## Security Notes

- `google-ads.yaml` is in `.gitignore` — never commit it.
- The agent never writes or modifies any Google Ads data.
- All GAQL queries use `SELECT` only; no `MUTATE` calls are made.
