"""MCP server that builds and audits UTM-tagged campaign links against GA4's rules.

GA4 rules come from Google's help pages:
- Campaign URLs: https://support.google.com/analytics/answer/10917952
- Default channel group: https://support.google.com/analytics/answer/9756891
Checks marked "House rule" are link hygiene, not GA4 behavior.
"""

import re
from typing import Annotated
from urllib.parse import parse_qsl, quote, urlsplit, urlunsplit

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field
from typing_extensions import TypedDict  # pydantic needs this one before Python 3.12

REQUIRED = ("utm_source", "utm_medium", "utm_campaign")
GA4_PARAMS = {"utm_id", "utm_source", "utm_medium", "utm_campaign", "utm_source_platform",
              "utm_term", "utm_content", "utm_creative_format", "utm_marketing_tactic"}

PAID = re.compile(r"^(.*cp.*|ppc|retargeting|paid.*)$")
SHOP_CAMPAIGN = re.compile(r"^(.*(([^a-df-z]|^)shop|shopping).*)$")
EMAIL = {"email", "e-mail", "e_mail", "e mail"}
SOCIAL = {"social", "social-network", "social-media", "sm", "social network", "social media"}

# GA4's manual-traffic channel rules, in the order the help page lists them.
# Rules that also match on Google's site lists (search, social, shopping, video) only use their tag parts here.
CHANNEL_RULES = [
    ("Direct", lambda s, m, c: s == "(direct)" and m in {"(not set)", "(none)"}),
    ("Cross-network", lambda s, m, c: "cross-network" in c),
    ("Paid Shopping", lambda s, m, c: bool(SHOP_CAMPAIGN.match(c)) and bool(PAID.match(m))),
    ("Display", lambda s, m, c: m in {"display", "banner", "expandable", "interstitial", "cpm"}),
    ("Paid Other", lambda s, m, c: bool(PAID.match(m))),
    ("Organic Shopping", lambda s, m, c: bool(SHOP_CAMPAIGN.match(c))),
    ("Organic Social", lambda s, m, c: m in SOCIAL),
    ("Organic Video", lambda s, m, c: bool(re.match(r"^(.*video.*)$", m))),
    ("Organic Search", lambda s, m, c: m == "organic"),
    ("AI Assistant", lambda s, m, c: m == "ai-assistant"),
    ("Referral", lambda s, m, c: m in {"referral", "app", "link"}),
    ("Email", lambda s, m, c: s in EMAIL or m in EMAIL),
    ("Affiliates", lambda s, m, c: m == "affiliate"),
    ("Audio", lambda s, m, c: m == "audio"),
    ("SMS", lambda s, m, c: s == "sms" or m == "sms"),
    ("Mobile Push Notifications", lambda s, m, c: m.endswith("push") or "mobile" in m or "notification" in m or s == "firebase"),
]
SITE_LIST_NOTE = ("GA4 also matches utm_source against its own lists of search, social, shopping and video sites, "
                  "which this tool does not include. Google does not document which rule wins when several match.")


def match_channels(source: str = "", medium: str = "", campaign: str = "") -> dict:
    """Every GA4 default channel rule these tags match, plus the paid channels a listed source would add."""
    s, m, c = source.lower(), medium.lower(), campaign.lower()  # GA4 channel rules are not case sensitive.
    matched = [name for name, rule in CHANNEL_RULES if rule(s, m, c)]
    if_listed = [ch for ch in ("Paid Shopping", "Paid Search", "Paid Social", "Paid Video")
                 if PAID.match(m) and ch not in matched]
    return {"matched_channels": matched or ["Unassigned"], "if_source_is_listed": if_listed, "note": SITE_LIST_NOTE}


def check_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ToolError(f"Not a full http(s) URL: {url!r}. Include the scheme, for example https://example.com/page.")


class Channels(TypedDict):
    matched_channels: list[str]
    if_source_is_listed: list[str]
    note: str


class AuditResult(TypedDict):
    url: str
    ok: bool
    issues: list[str]
    tags: dict[str, str]
    channels: Channels | None


class BuildResult(TypedDict):
    link: str
    ok: bool
    issues: list[str]
    tags: dict[str, str]
    channels: Channels | None


def audit(url: str) -> AuditResult:
    """Check a URL's UTM tags. Returns the issues found and the GA4 channels the tags match."""
    check_url(url)
    pairs = [(k, v) for k, v in parse_qsl(urlsplit(url).query, keep_blank_values=True) if k.lower().startswith("utm_")]
    names = [k.lower() for k, _ in pairs]
    tags = {k.lower(): v for k, v in pairs}
    issues = []

    for k in REQUIRED:
        if k not in names:
            issues.append(f"Missing {k}. GA4 reports missing UTM values as (not set).")
    for k in sorted({k for k in names if names.count(k) > 1}):
        issues.append(f"{k} appears more than once. House rule: keep one value per tag.")
    for k, v in pairs:
        if k != k.lower():
            issues.append(f"Parameter name {k} has capitals. Google's docs list only lowercase names: use {k.lower()}.")
        if k.lower() not in GA4_PARAMS:
            issues.append(f"{k} is not a UTM parameter GA4 supports.")
        if not v.strip():
            issues.append(f"{k} is empty.")
            continue
        elif v != v.lower():
            issues.append(f"{k}={v} has capitals. GA4 values are case sensitive, so this splits reports. Use {v.lower()}.")
        if any(ch != " " and (ch.isspace() or not ch.isprintable()) for ch in v):
            issues.append(f"{k}={v!r} has tabs, line breaks or hidden characters. Remove them.")
        elif " " in v:
            # Never loses a channel match: every spaced value in GA4's lists also appears in hyphen form.
            issues.append(f"{k}={v!r} has spaces. House rule: use {v.strip().replace(' ', '-')!r} instead.")

    has_tags = any(k in tags for k in REQUIRED)
    channels = match_channels(tags.get("utm_source", ""), tags.get("utm_medium", ""), tags.get("utm_campaign", "")) if has_tags else None
    return {"url": url, "ok": not issues, "issues": issues, "tags": tags, "channels": channels}


def build(url: str, source: str, medium: str, campaign: str, content: str = "", term: str = "", campaign_id: str = "") -> BuildResult:
    """Add UTM tags to a URL. Keeps every other query value and the #fragment exactly as they were."""
    check_url(url)
    if not (source.strip() and medium.strip() and campaign.strip()):
        raise ToolError("source, medium and campaign are all required. Google says to always set all three.")
    new = {"utm_source": source, "utm_medium": medium, "utm_campaign": campaign,
           "utm_content": content, "utm_term": term, "utm_id": campaign_id}
    parts = urlsplit(url)
    # Edit the raw query so unrelated values keep their exact form; drop old UTM tags in any letter case.
    new = {k: v for k, v in new.items() if v}  # Optional tags left blank keep any existing value.
    kept = [p for p in parts.query.split("&") if p.split("=", 1)[0].lower() not in new] if parts.query else []
    added = [f"{k}={quote(v, safe='')}" for k, v in new.items()]
    link = urlunsplit(parts._replace(query="&".join(kept + added)))
    return {"link": link, **{k: v for k, v in audit(link).items() if k != "url"}}


mcp = MCPServer("utm", version="0.2.0")
PURE = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)


@mcp.tool(annotations=PURE)
async def build_utm_link(
    url: Annotated[str, Field(description="Full http(s) landing page URL, for example https://example.com/pricing")],
    source: Annotated[str, Field(description="Where the traffic comes from, for example google or newsletter")],
    medium: Annotated[str, Field(description="Marketing medium, for example cpc, email or social")],
    campaign: Annotated[str, Field(description="Campaign name, for example spring_sale")],
    content: Annotated[str, Field(description="Optional: tells creatives apart, for example hero_banner")] = "",
    term: Annotated[str, Field(description="Optional: paid keyword")] = "",
    campaign_id: Annotated[str, Field(description="Optional: campaign ID, sent as utm_id")] = "",
) -> BuildResult:
    """Build a UTM-tagged campaign link for GA4, then audit it.
    Returns the link, any issues, and the GA4 default channel rules the tags match."""
    return build(url, source, medium, campaign, content, term, campaign_id)


@mcp.tool(annotations=PURE)
async def audit_utm_link(
    url: Annotated[str, Field(description="Full http(s) campaign link to check")],
) -> AuditResult:
    """Audit a campaign link's UTM tags: missing or unsupported tags, capitals, spaces, hidden characters,
    duplicates, and which GA4 default channel rules the tags match."""
    return audit(url)


def main() -> None:
    mcp.run(transport="stdio")
