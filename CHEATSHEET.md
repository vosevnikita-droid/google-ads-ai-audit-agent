# Google Ads API — Quick Reference Cheatsheet

> One-page reference for proposals, interviews, and discovery calls.

---

## Object Hierarchy

```
Manager Account (MCC)  ← login_customer_id
└── Customer Account   ← customer_id (10 digits)
    └── Campaign       ← budget, network, bidding strategy
        └── Ad Group   ← keyword bids, ad rotation
            ├── Ads    ← RSA, Display, Video, Shopping
            └── Keywords / Criteria
```

---

## Key Resources & Fields (GAQL)

| Resource | Useful SELECT fields |
|---|---|
| `campaign` | `campaign.id`, `campaign.name`, `campaign.status`, `campaign.advertising_channel_type`, `campaign.bidding_strategy_type` |
| `campaign_budget` | `campaign_budget.amount_micros`, `campaign_budget.delivery_method` |
| `ad_group` | `ad_group.id`, `ad_group.name`, `ad_group.status`, `ad_group.type`, `ad_group.cpc_bid_micros` |
| `ad_group_ad` | `ad_group_ad.ad.id`, `ad_group_ad.ad.type`, `ad_group_ad.status`, `ad_group_ad.ad.final_urls` |
| `ad_group_criterion` | `ad_group_criterion.keyword.text`, `ad_group_criterion.keyword.match_type`, `ad_group_criterion.status`, `ad_group_criterion.quality_info.quality_score` |

---

## Key Metrics

| Metric field | Meaning |
|---|---|
| `metrics.impressions` | Times ad was shown |
| `metrics.clicks` | Clicks on ad |
| `metrics.ctr` | Clicks / Impressions |
| `metrics.cost_micros` | Spend in micros (÷ 1,000,000 = $) |
| `metrics.average_cpc` | Avg cost-per-click (micros) |
| `metrics.conversions` | Total conversions (float) |
| `metrics.conversions_value` | Revenue from conversions |
| `metrics.cost_per_conversion` | Cost / Conversions (micros) |
| `metrics.value_per_conversion` | Conv. value / Conversions |
| `metrics.search_impression_share` | Your impressions / eligible impressions |
| `metrics.search_top_impression_share` | % of time in top 3 |
| `metrics.quality_score` | (on keyword resource) 1–10 |

---

## GAQL Syntax

```sql
SELECT
    campaign.id,
    campaign.name,
    metrics.impressions,
    metrics.cost_micros
FROM campaign
WHERE campaign.status = 'ENABLED'
  AND segments.date BETWEEN '2026-01-01' AND '2026-01-31'  -- example date range
ORDER BY metrics.cost_micros DESC
LIMIT 50
```

**Key rules:**
- `FROM` takes exactly one resource type.
- Metrics are always aggregated over the selected segments.
- `segments.date` is the most common date filter.
- No JOINs — traverse hierarchy by selecting from child resource (e.g., `FROM ad_group_criterion` gives both ad_group and campaign fields).
- All monetary values are in **micros** (millionths of the account currency).

---

## Campaign Types

| Type (`advertising_channel_type`) | Description |
|---|---|
| `SEARCH` | Text ads on Google Search |
| `DISPLAY` | Banner ads on Google Display Network |
| `SHOPPING` | Product listing ads (PLAs) |
| `VIDEO` | YouTube ads |
| `PERFORMANCE_MAX` | Automated cross-channel (pMax) |
| `SMART` | Legacy Smart campaigns |

---

## Bidding Strategies

| Strategy | Best for |
|---|---|
| `TARGET_CPA` | Maximize conversions at target cost |
| `TARGET_ROAS` | Maximize value at target return |
| `MAXIMIZE_CONVERSIONS` | Spend budget, maximize conversions |
| `MAXIMIZE_CONVERSION_VALUE` | Spend budget, maximize value |
| `MANUAL_CPC` | Manual control (legacy) |
| `ENHANCED_CPC` | Manual + smart adjustments |
| `TARGET_IMPRESSION_SHARE` | Brand/awareness goals |

---

## Common Audit Checks

| Check | GAQL hint |
|---|---|
| Zero-conversion campaigns with spend | `metrics.conversions = 0` + `metrics.cost_micros > 0` |
| High CPA campaigns | `metrics.cost_per_conversion > X` |
| Low CTR keywords | `metrics.ctr < 0.01` on `ad_group_criterion` |
| Low Quality Score keywords | `ad_group_criterion.quality_info.quality_score < 5` |
| Impression share lost to budget | `metrics.search_budget_lost_impression_share` |
| Impression share lost to rank | `metrics.search_rank_lost_impression_share` |
| Duplicate keywords | compare `keyword.text` + `match_type` across ad groups |

---

## Auth Quick Reference

| Credential | Where to get it |
|---|---|
| `developer_token` | Google Ads UI → Tools → API Center |
| `client_id` / `client_secret` | Google Cloud Console → OAuth 2.0 Credentials |
| `refresh_token` | Run OAuth2 flow once (`generate_user_credentials.py`) |
| `login_customer_id` | MCC account ID (top-right in Google Ads UI) |
| `customer_id` | Sub-account ID to query |

---

## Python Client Basics

```python
from google.ads.googleads.client import GoogleAdsClient

# Load from yaml (default: google-ads.yaml)
client = GoogleAdsClient.load_from_storage("google-ads.yaml")

# Or from environment variables (GOOGLE_ADS_*)
client = GoogleAdsClient.load_from_env()

# Run a GAQL query
service = client.get_service("GoogleAdsService")
response = service.search(customer_id="1234567890", query=GAQL_QUERY)
for row in response:
    print(row.campaign.name, row.metrics.impressions)
```

---

## Useful Links

- API Reference: https://developers.google.com/google-ads/api/reference/rpc
- GAQL builder: https://developers.google.com/google-ads/api/fields/v17/overview_query_builder
- Python examples: https://github.com/googleads/google-ads-python/tree/main/examples
- Rate limits: https://developers.google.com/google-ads/api/docs/best-practices/quotas
- Error codes: https://developers.google.com/google-ads/api/reference/rpc/latest/GoogleAdsFailure
