"""MCP server that builds and audits UTM-tagged campaign links against GA4's rules.

Rules come from Google's GA4 help pages:
- Campaign URLs: https://support.google.com/analytics/answer/10917952
- Default channel group: https://support.google.com/analytics/answer/9756891
"""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from mcp.server import MCPServer

REQUIRED = ("utm_source", "utm_medium", "utm_campaign")

# Medium-only rules from GA4's default channel group (manual traffic).
# Paid and video channels also depend on the source, so those are reported as a range.
PAID = re.compile(r"^(.*cp.*|ppc|retargeting|paid.*)$")
MEDIUM_CHANNELS = [
    (lambda m: m in {"email", "e-mail", "e_mail", "e mail"}, "Email"),
    (lambda m: m == "organic", "Organic Search"),
    (lambda m: m in {"social", "social-network", "social-media", "sm", "social network", "social media"}, "Organic Social"),
    (lambda m: m in {"display", "banner", "expandable", "interstitial", "cpm"}, "Display"),
    (lambda m: m in {"referral", "app", "link"}, "Referral"),
    (lambda m: m == "affiliate", "Affiliates"),
    (lambda m: bool(PAID.match(m)), "Paid Search, Paid Social or Paid Video (depends on utm_source)"),
    (lambda m: bool(re.match(r"^(.*video.*)$", m)), "Organic Video"),
]


def guess_channel(medium: str) -> str:
    """GA4 default channel for a medium, ignoring source-based rules."""
    m = medium.lower()  # GA4 channel rules are not case sensitive.
    for test, channel in MEDIUM_CHANNELS:
        if test(m):
            return channel
    return "Unassigned (unless utm_source matches one of GA4's source lists)"


def audit(url: str) -> dict:
    """Check a URL's UTM tags. Returns the issues found and the likely GA4 channel."""
    pairs = [(k, v) for k, v in parse_qsl(urlsplit(url).query, keep_blank_values=True) if k.lower().startswith("utm_")]
    keys = [k for k, _ in pairs]
    tags = dict(pairs)
    issues = []

    for k in REQUIRED:
        if k not in tags:
            issues.append(f"Missing {k}. GA4 reports it as (not set).")
    for k in sorted({k for k in keys if keys.count(k) > 1}):
        issues.append(f"{k} appears more than once.")
    for k, v in pairs:
        if not v:
            issues.append(f"{k} is empty.")
        elif v != v.lower():
            issues.append(f"{k}={v} has capitals. GA4 values are case sensitive, so this splits reports. Use {v.lower()}.")
        if " " in v:
            issues.append(f"{k}={v!r} has spaces. Use _ or - instead.")

    medium = tags.get("utm_medium")
    return {
        "url": url,
        "ok": not issues,
        "issues": issues,
        "tags": tags,
        "likely_channel": guess_channel(medium) if medium else None,
    }


def build(url: str, source: str, medium: str, campaign: str, content: str = "", term: str = "", campaign_id: str = "") -> dict:
    """Add UTM tags to a URL, keeping its existing query and fragment. Returns the link and its audit."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError(f"Not a full http(s) URL: {url}")
    new = {"utm_source": source, "utm_medium": medium, "utm_campaign": campaign,
           "utm_content": content, "utm_term": term, "utm_id": campaign_id}
    kept = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in new]
    query = urlencode(kept + [(k, v) for k, v in new.items() if v])
    link = urlunsplit(parts._replace(query=query))
    return {"link": link, **{k: v for k, v in audit(link).items() if k != "url"}}


mcp = MCPServer("utm")


@mcp.tool()
async def build_utm_link(url: str, source: str, medium: str, campaign: str,
                         content: str = "", term: str = "", campaign_id: str = "") -> dict:
    """Build a UTM-tagged campaign link for GA4, then audit it.

    source: where traffic comes from (google, newsletter). medium: the channel type (cpc, email, social).
    campaign: the campaign name (spring_sale). Returns the link, any issues, and the GA4 channel it likely lands in.
    """
    return build(url, source, medium, campaign, content, term, campaign_id)


@mcp.tool()
async def audit_utm_link(url: str) -> dict:
    """Audit a campaign link's UTM tags against GA4's rules: missing tags, capitals, spaces,
    duplicates, and which GA4 default channel the medium likely maps to."""
    return audit(url)


def main() -> None:
    mcp.run(transport="stdio")
