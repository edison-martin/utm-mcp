import asyncio

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from utm_mcp import audit, build, guess_channel


def test_clean_link_passes():
    r = audit("https://example.com/?utm_source=google&utm_medium=cpc&utm_campaign=spring_sale")
    assert r["ok"] and r["issues"] == []


def test_flags_missing_caps_spaces_duplicates():
    r = audit("https://example.com/?utm_source=Facebook&utm_medium=paid%20social&utm_medium=cpc")
    text = " ".join(r["issues"])
    assert "Missing utm_campaign" in text
    assert "utm_source=Facebook has capitals" in text
    assert "has spaces" in text
    assert "utm_medium appears more than once" in text


def test_empty_value_flagged():
    assert "utm_campaign is empty." in audit("https://example.com/?utm_source=a&utm_medium=email&utm_campaign=")["issues"]


@pytest.mark.parametrize("medium,channel", [
    ("email", "Email"), ("organic", "Organic Search"), ("social", "Organic Social"),
    ("banner", "Display"), ("referral", "Referral"), ("affiliate", "Affiliates"),
    ("cpc", "Paid Search, Paid Social or Paid Video"), ("ppc", "Paid Search, Paid Social or Paid Video"),
    ("youtube_video", "Organic Video"), ("EMAIL", "Email"), ("newsletter", "Unassigned"),
])
def test_channel_guess(medium, channel):
    assert guess_channel(medium).startswith(channel)


def test_build_keeps_existing_query_and_fragment():
    r = build("https://example.com/page?ref=1#top", "newsletter", "email", "spring_sale", content="hero")
    assert r["link"] == "https://example.com/page?ref=1&utm_source=newsletter&utm_medium=email&utm_campaign=spring_sale&utm_content=hero#top"
    assert r["ok"] and r["likely_channel"] == "Email"


def test_build_replaces_old_utm_tags():
    r = build("https://example.com/?utm_source=old", "google", "cpc", "q1")
    assert r["link"].count("utm_source") == 1 and "utm_source=google" in r["link"]


def test_build_rejects_partial_url():
    with pytest.raises(ValueError):
        build("example.com", "google", "cpc", "q1")


def test_server_over_stdio():
    """Start the real server the way an MCP client does and call both tools."""
    async def run():
        params = StdioServerParameters(command="uv", args=["run", "utm-mcp"])
        async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
            await s.initialize()
            names = sorted(t.name for t in (await s.list_tools()).tools)
            assert names == ["audit_utm_link", "build_utm_link"]
            out = await s.call_tool("audit_utm_link", {"url": "https://example.com/?utm_source=Google"})
            assert not out.is_error and "has capitals" in out.content[0].text
            out = await s.call_tool("build_utm_link", {"url": "https://example.com", "source": "google",
                                                       "medium": "cpc", "campaign": "q1"})
            assert not out.is_error and "utm_campaign=q1" in out.content[0].text
    asyncio.run(run())
