"""
ad_audit_agent.py — Mini Ad Audit Agent for Google Ads API
============================================================
Read-only agent that audits Google Ads campaigns and flags underperforming ones.
No mutations — all operations are SELECT-only GAQL queries.

Usage:
    python ad_audit_agent.py --demo                  # synthetic demo data, no API needed
    python ad_audit_agent.py --customer-id 123-456-7890
    python ad_audit_agent.py --customer-id 123-456-7890 --output report.md
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Optional import: google-ads client. Not required in --demo mode.
# ---------------------------------------------------------------------------
try:
    from google.ads.googleads.client import GoogleAdsClient
    from google.ads.googleads.errors import GoogleAdsException
    _GOOGLE_ADS_AVAILABLE = True
except ImportError:
    _GOOGLE_ADS_AVAILABLE = False
    GoogleAdsClient = None  # type: ignore[assignment,misc]
    GoogleAdsException = Exception  # type: ignore[assignment,misc]


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
# All secrets come from environment variables OR from google-ads.yaml.
# Set these env vars (or populate google-ads.yaml — see google-ads.yaml.example).
#
#   GOOGLE_ADS_DEVELOPER_TOKEN   — from Google Ads API Center
#   GOOGLE_ADS_CLIENT_ID         — OAuth2 client ID from Google Cloud Console
#   GOOGLE_ADS_CLIENT_SECRET     — OAuth2 client secret from Google Cloud Console
#   GOOGLE_ADS_REFRESH_TOKEN     — obtained via OAuth2 flow (see README)
#   GOOGLE_ADS_LOGIN_CUSTOMER_ID — Manager Account (MCC) ID, digits only, no dashes
#
# If GOOGLE_ADS_YAML_PATH is set, the client loads credentials from that file
# instead of individual env vars. Useful for local dev.

YAML_PATH = os.environ.get("GOOGLE_ADS_YAML_PATH", "google-ads.yaml")

# ---------------------------------------------------------------------------
# Thresholds for flagging underperforming campaigns
# ---------------------------------------------------------------------------
# Tune these to match your client's KPIs.
CPA_HIGH_THRESHOLD = 50.0       # flag if cost_per_conversion > $50
CTR_LOW_THRESHOLD = 0.01        # flag if ctr < 1 %
ZERO_CONV_MIN_SPEND = 100.0     # flag if conversions == 0 AND cost > $100
LOOKBACK_DAYS = 30              # report window


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------
@dataclass
class Campaign:
    id: str
    name: str
    status: str
    budget_micros: int          # budget in micros (1 unit = 1_000_000 micros)

    @property
    def budget_dollars(self) -> float:
        return self.budget_micros / 1_000_000


@dataclass
class CampaignMetrics:
    campaign_id: str
    campaign_name: str
    impressions: int = 0
    clicks: int = 0
    cost_micros: int = 0
    conversions: float = 0.0
    conversion_value: float = 0.0

    @property
    def cost(self) -> float:
        return self.cost_micros / 1_000_000

    @property
    def ctr(self) -> float:
        return (self.clicks / self.impressions) if self.impressions > 0 else 0.0

    @property
    def cpa(self) -> float:
        return (self.cost / self.conversions) if self.conversions > 0 else float("inf")

    @property
    def roas(self) -> float:
        return (self.conversion_value / self.cost) if self.cost > 0 else 0.0


@dataclass
class AuditFlag:
    campaign_id: str
    campaign_name: str
    reasons: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        return f"[FLAG] {self.campaign_name} ({self.campaign_id}): {'; '.join(self.reasons)}"


# ---------------------------------------------------------------------------
# GAQL queries
# ---------------------------------------------------------------------------
def _campaigns_query(customer_id: str) -> str:
    """
    GAQL: fetch enabled and paused campaigns with their budgets.
    We exclude removed campaigns to keep the report actionable.
    """
    return """
        SELECT
            campaign.id,
            campaign.name,
            campaign.status,
            campaign_budget.amount_micros
        FROM campaign
        WHERE campaign.status IN ('ENABLED', 'PAUSED')
        ORDER BY campaign.name
    """


def _metrics_query(campaign_id: str, start_date: str, end_date: str) -> str:
    """
    GAQL: fetch aggregated performance metrics for a single campaign.
    Date range uses ISO format: YYYY-MM-DD.
    """
    return f"""
        SELECT
            campaign.id,
            campaign.name,
            metrics.impressions,
            metrics.clicks,
            metrics.cost_micros,
            metrics.conversions,
            metrics.conversions_value
        FROM campaign
        WHERE campaign.id = {campaign_id}
          AND segments.date BETWEEN '{start_date}' AND '{end_date}'
    """


# ---------------------------------------------------------------------------
# API layer — real mode
# ---------------------------------------------------------------------------
def _build_client() -> "GoogleAdsClient":
    """Initialise the Google Ads client from yaml or env vars."""
    if not _GOOGLE_ADS_AVAILABLE:
        raise ImportError(
            "google-ads package not installed. Run: pip install google-ads"
        )
    yaml_path = Path(YAML_PATH)
    if yaml_path.exists():
        return GoogleAdsClient.load_from_storage(str(yaml_path))
    # Fall back to env vars: the SDK reads GOOGLE_ADS_* automatically.
    return GoogleAdsClient.load_from_env()


def get_campaigns(client: "GoogleAdsClient", customer_id: str) -> list[Campaign]:
    """
    Fetch all active/paused campaigns for the given customer.
    customer_id: 10-digit string, dashes optional (e.g. '123-456-7890' or '1234567890').
    """
    clean_id = customer_id.replace("-", "")
    ga_service = client.get_service("GoogleAdsService")
    query = _campaigns_query(clean_id)

    campaigns: list[Campaign] = []
    try:
        response = ga_service.search(customer_id=clean_id, query=query)
        for row in response:
            campaigns.append(Campaign(
                id=str(row.campaign.id),
                name=row.campaign.name,
                status=row.campaign.status.name,
                budget_micros=row.campaign_budget.amount_micros,
            ))
    except GoogleAdsException as ex:
        _handle_google_ads_exception(ex)
    return campaigns


def get_metrics(
    client: "GoogleAdsClient",
    customer_id: str,
    campaign_id: str,
    lookback_days: int = LOOKBACK_DAYS,
) -> Optional[CampaignMetrics]:
    """
    Fetch aggregated metrics for a single campaign over the last `lookback_days` days.
    Returns None if no data found.
    """
    clean_id = customer_id.replace("-", "")
    end = date.today()
    start = end - timedelta(days=lookback_days)
    ga_service = client.get_service("GoogleAdsService")
    query = _metrics_query(campaign_id, start.isoformat(), end.isoformat())

    try:
        response = ga_service.search(customer_id=clean_id, query=query)
        for row in response:
            return CampaignMetrics(
                campaign_id=str(row.campaign.id),
                campaign_name=row.campaign.name,
                impressions=row.metrics.impressions,
                clicks=row.metrics.clicks,
                cost_micros=row.metrics.cost_micros,
                conversions=row.metrics.conversions,
                conversion_value=row.metrics.conversions_value,
            )
    except GoogleAdsException as ex:
        _handle_google_ads_exception(ex)
    return None


def _handle_google_ads_exception(ex: Exception) -> None:
    """Log Google Ads API errors without crashing — rate-limit friendly."""
    if hasattr(ex, "failure"):
        for error in ex.failure.errors:
            print(f"  [API ERROR] {error.error_code}: {error.message}", file=sys.stderr)
            # Respect rate limits: if RESOURCE_EXHAUSTED, pause briefly.
            if "RESOURCE_EXHAUSTED" in str(error.error_code):
                print("  [RATE LIMIT] Backing off 5 seconds...", file=sys.stderr)
                time.sleep(5)
    else:
        print(f"  [API ERROR] {ex}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Audit logic
# ---------------------------------------------------------------------------
def flag_underperforming(metrics_list: list[CampaignMetrics]) -> list[AuditFlag]:
    """
    Apply three audit rules and return a list of flagged campaigns.

    Rules:
      1. High CPA  — cost_per_conversion > CPA_HIGH_THRESHOLD
      2. Low CTR   — ctr < CTR_LOW_THRESHOLD (and campaign had impressions)
      3. Zero conv — conversions == 0 AND cost > ZERO_CONV_MIN_SPEND
    """
    flags: list[AuditFlag] = []
    for m in metrics_list:
        reasons: list[str] = []

        # Rule 1: High CPA
        if m.conversions > 0 and m.cpa > CPA_HIGH_THRESHOLD:
            reasons.append(
                f"High CPA ${m.cpa:.2f} > threshold ${CPA_HIGH_THRESHOLD:.2f}"
            )

        # Rule 2: Low CTR
        if m.impressions > 0 and m.ctr < CTR_LOW_THRESHOLD:
            reasons.append(
                f"Low CTR {m.ctr:.2%} < threshold {CTR_LOW_THRESHOLD:.2%}"
            )

        # Rule 3: Spend with zero conversions
        if m.conversions == 0 and m.cost > ZERO_CONV_MIN_SPEND:
            reasons.append(
                f"Zero conversions with ${m.cost:.2f} spend (> ${ZERO_CONV_MIN_SPEND:.0f} threshold)"
            )

        if reasons:
            flags.append(AuditFlag(
                campaign_id=m.campaign_id,
                campaign_name=m.campaign_name,
                reasons=reasons,
            ))

    return flags


# ---------------------------------------------------------------------------
# Report generation
# ---------------------------------------------------------------------------
def generate_report(
    metrics_list: list[CampaignMetrics],
    flags: list[AuditFlag],
    demo_mode: bool = False,
    customer_id: str = "N/A",
    lookback_days: int = LOOKBACK_DAYS,
) -> str:
    """
    Render a Markdown audit report.
    Returns the report as a string (caller decides where to write it).
    """
    today = date.today().isoformat()
    mode_label = " ⚠️ DEMO DATA — synthetic, not real account" if demo_mode else ""

    lines: list[str] = [
        f"# Google Ads Audit Report{mode_label}",
        f"",
        f"**Customer ID:** `{customer_id}`  ",
        f"**Report date:** {today}  ",
        f"**Lookback window:** last {lookback_days} days  ",
        f"**Campaigns analysed:** {len(metrics_list)}  ",
        f"**Flags raised:** {len(flags)}  ",
        f"",
        f"---",
        f"",
        f"## Campaign Performance Summary",
        f"",
        f"| Campaign | Impressions | Clicks | CTR | Cost | Conversions | CPA | ROAS |",
        f"|---|---|---|---|---|---|---|---|",
    ]

    for m in sorted(metrics_list, key=lambda x: x.cost, reverse=True):
        cpa_str = f"${m.cpa:.2f}" if m.conversions > 0 else "—"
        roas_str = f"{m.roas:.2f}x" if m.cost > 0 else "—"
        lines.append(
            f"| {m.campaign_name} | {m.impressions:,} | {m.clicks:,} "
            f"| {m.ctr:.2%} | ${m.cost:.2f} | {m.conversions:.1f} "
            f"| {cpa_str} | {roas_str} |"
        )

    lines += [
        f"",
        f"---",
        f"",
        f"## Underperforming Campaigns",
        f"",
    ]

    if not flags:
        lines.append("_No campaigns flagged. All metrics within thresholds._")
    else:
        lines.append(f"**{len(flags)} campaign(s) flagged for review:**")
        lines.append("")
        for flag in flags:
            lines.append(f"### {flag.campaign_name} `[id: {flag.campaign_id}]`")
            for reason in flag.reasons:
                lines.append(f"- {reason}")
            lines.append("")

    lines += [
        f"---",
        f"",
        f"## Audit Rules Applied",
        f"",
        f"| Rule | Threshold |",
        f"|---|---|",
        f"| High CPA | > ${CPA_HIGH_THRESHOLD:.2f} per conversion |",
        f"| Low CTR | < {CTR_LOW_THRESHOLD:.0%} |",
        f"| Zero conversions with spend | 0 conv AND cost > ${ZERO_CONV_MIN_SPEND:.0f} |",
        f"",
        f"---",
        f"",
        f"_Report generated by ad_audit_agent.py — read-only, no mutations performed._",
    ]

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Demo mode — synthetic data (clearly labelled)
# ---------------------------------------------------------------------------
def _demo_metrics() -> list[CampaignMetrics]:
    """
    Synthetic demo dataset. Represents a realistic (but entirely fictional)
    account with a mix of healthy and underperforming campaigns.
    All figures are invented — do NOT use as benchmarks.
    """
    return [
        CampaignMetrics(
            campaign_id="111000001",
            campaign_name="[DEMO] Brand — Exact Match",
            impressions=45_200,
            clicks=3_840,
            cost_micros=1_920_000_000,   # $1,920
            conversions=128.0,
            conversion_value=12_800.0,
        ),
        CampaignMetrics(
            campaign_id="111000002",
            campaign_name="[DEMO] Competitor Conquesting",
            impressions=82_000,
            clicks=574,
            cost_micros=4_300_000_000,   # $4,300
            conversions=3.0,
            conversion_value=210.0,
        ),
        CampaignMetrics(
            campaign_id="111000003",
            campaign_name="[DEMO] Broad Discovery — New Audiences",
            impressions=210_000,
            clicks=840,
            cost_micros=5_600_000_000,   # $5,600
            conversions=0.0,
            conversion_value=0.0,
        ),
        CampaignMetrics(
            campaign_id="111000004",
            campaign_name="[DEMO] Retargeting — 30d Visitors",
            impressions=18_000,
            clicks=1_260,
            cost_micros=1_260_000_000,   # $1,260
            conversions=63.0,
            conversion_value=9_450.0,
        ),
        CampaignMetrics(
            campaign_id="111000005",
            campaign_name="[DEMO] Shopping — Top Products",
            impressions=95_000,
            clicks=4_275,
            cost_micros=8_550_000_000,   # $8,550
            conversions=285.0,
            conversion_value=57_000.0,
        ),
    ]


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(
        description="Mini Ad Audit Agent — Google Ads read-only auditor"
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run with synthetic demo data (no API credentials required)",
    )
    parser.add_argument(
        "--customer-id",
        default=os.environ.get("GOOGLE_ADS_CUSTOMER_ID", ""),
        help="Google Ads customer ID (e.g. 123-456-7890). "
             "Can also be set via GOOGLE_ADS_CUSTOMER_ID env var.",
    )
    parser.add_argument(
        "--output",
        default="",
        help="Path to write the Markdown report. Defaults to stdout.",
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=LOOKBACK_DAYS,
        help=f"Number of days to look back for metrics (default: {LOOKBACK_DAYS})",
    )
    args = parser.parse_args()

    # ---- Demo mode --------------------------------------------------------
    if args.demo:
        print("[INFO] Running in DEMO mode — synthetic data only.", file=sys.stderr)
        metrics_list = _demo_metrics()
        flags = flag_underperforming(metrics_list)
        report = generate_report(
            metrics_list,
            flags,
            demo_mode=True,
            customer_id="DEMO-ACCOUNT",
            lookback_days=args.lookback_days,
        )
        _output_report(report, args.output)
        return

    # ---- Real mode --------------------------------------------------------
    if not args.customer_id:
        print(
            "[ERROR] Provide --customer-id or set GOOGLE_ADS_CUSTOMER_ID env var.\n"
            "        Use --demo for a credential-free demo run.",
            file=sys.stderr,
        )
        sys.exit(1)

    if not _GOOGLE_ADS_AVAILABLE:
        print(
            "[ERROR] google-ads package not installed. Run: pip install google-ads",
            file=sys.stderr,
        )
        sys.exit(1)

    print(f"[INFO] Connecting to Google Ads API for customer {args.customer_id}...",
          file=sys.stderr)
    client = _build_client()

    print("[INFO] Fetching campaigns...", file=sys.stderr)
    campaigns = get_campaigns(client, args.customer_id)
    if not campaigns:
        print("[WARN] No campaigns found (or all removed). Nothing to audit.",
              file=sys.stderr)
        return

    print(f"[INFO] Found {len(campaigns)} campaign(s). Fetching metrics...",
          file=sys.stderr)
    metrics_list: list[CampaignMetrics] = []
    for idx, campaign in enumerate(campaigns, 1):
        print(f"  [{idx}/{len(campaigns)}] {campaign.name}", file=sys.stderr)
        m = get_metrics(client, args.customer_id, campaign.id, args.lookback_days)
        if m:
            metrics_list.append(m)
        # Polite pause between requests to stay within rate limits.
        time.sleep(0.1)

    flags = flag_underperforming(metrics_list)
    report = generate_report(
        metrics_list,
        flags,
        demo_mode=False,
        customer_id=args.customer_id,
        lookback_days=args.lookback_days,
    )
    _output_report(report, args.output)
    print(
        f"[INFO] Audit complete. {len(flags)} flag(s) raised across "
        f"{len(metrics_list)} campaign(s).",
        file=sys.stderr,
    )


def _output_report(report: str, output_path: str) -> None:
    """Write report to file or print to stdout."""
    if output_path:
        Path(output_path).write_text(report, encoding="utf-8")
        print(f"[INFO] Report written to {output_path}", file=sys.stderr)
    else:
        print(report)


if __name__ == "__main__":
    main()
