import asyncio
import json

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.mcpserver.exceptions import ToolError

from utm_mcp import audit, build, match_channels

CLEAN = "https://example.com/?utm_source=google&utm_medium=cpc&utm_campaign=spring_sale"


def channels(medium, source="x", campaign="y"):
    return match_channels(source, medium, campaign)["matched_channels"]


def test_clean_link_passes():
    r = audit(CLEAN)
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


def test_space_advice_keeps_the_channel():
    # The suggested fix must map to the same GA4 channel as the original value.
    r = audit("https://example.com/?utm_source=x&utm_medium=social%20media&utm_campaign=y")
    assert "'social-media'" in " ".join(r["issues"])
    assert channels("social media") == channels("social-media") == ["Organic Social"]


def test_capitalized_names_flagged_and_counted_as_duplicates():
    r = audit("https://example.com/?UTM_SOURCE=google&utm_medium=cpc&utm_campaign=x&Utm_Campaign=y")
    text = " ".join(r["issues"])
    assert "UTM_SOURCE has capitals" in text and "Missing utm_source" not in text
    assert "utm_campaign appears more than once" in text


def test_hidden_characters_and_unknown_tags_flagged():
    text = " ".join(audit("https://example.com/?utm_source=goo%E2%80%8Bgle&utm_medium=cpc%0A&utm_campaign=x&utm_foo=1")["issues"])
    assert text.count("hidden characters") == 2
    assert "utm_foo is not a UTM parameter GA4 supports" in text


@pytest.mark.parametrize("medium,expected", [
    ("email", ["Email"]), ("organic", ["Organic Search"]), ("social", ["Organic Social"]),
    ("banner", ["Display"]), ("referral", ["Referral"]), ("affiliate", ["Affiliates"]),
    ("cpc", ["Paid Other"]), ("cpm", ["Display", "Paid Other"]), ("youtube_video", ["Organic Video"]),
    ("sms", ["SMS"]), ("audio", ["Audio"]), ("web_push", ["Mobile Push Notifications"]),
    ("ai-assistant", ["AI Assistant"]), ("EMAIL", ["Email"]), ("newsletter", ["Unassigned"]),
])
def test_channel_rules(medium, expected):
    assert channels(medium) == expected


def test_source_and_campaign_rules():
    assert channels("x", source="sms") == ["SMS"]
    assert channels("x", source="firebase") == ["Mobile Push Notifications"]
    assert channels("cpc", campaign="summer_shopping") == ["Paid Shopping", "Paid Other", "Organic Shopping"]
    assert channels("x", campaign="q1-cross-network") == ["Cross-network"]
    assert match_channels("google", "cpc", "x")["if_source_is_listed"] == ["Paid Shopping", "Paid Search", "Paid Social", "Paid Video"]


def test_build_keeps_existing_query_and_fragment_exactly():
    r = build("https://example.com/page?ref=1;b=2&flag#top", "newsletter", "email", "spring_sale", content="hero")
    assert r["link"] == ("https://example.com/page?ref=1;b=2&flag&utm_source=newsletter&utm_medium=email"
                         "&utm_campaign=spring_sale&utm_content=hero#top")
    assert r["ok"] and r["channels"]["matched_channels"] == ["Email"]


def test_build_replaces_old_utm_tags_in_any_case():
    r = build("https://example.com/?UTM_SOURCE=old&utm_source=old2", "google", "cpc", "q1")
    assert r["link"].lower().count("utm_source") == 1 and "utm_source=google" in r["link"]


def test_build_encodes_special_characters():
    r = build("https://example.com/", "a&b", "cpc", "x=y")
    assert "utm_source=a%26b" in r["link"] and r["tags"]["utm_source"] == "a&b"


@pytest.mark.parametrize("args", [
    ("example.com", "google", "cpc", "q1"),
    ("javascript:alert(1)", "google", "cpc", "q1"),
    ("https://example.com", "", "cpc", "q1"),
])
def test_build_rejects_bad_input(args):
    with pytest.raises(ToolError):
        build(*args)


def test_audit_rejects_non_http():
    with pytest.raises(ToolError):
        audit("javascript:alert(1)")


def test_server_over_stdio():
    """Start the real server the way an MCP client does and check what a client sees."""
    async def run():
        params = StdioServerParameters(command="uv", args=["run", "utm-mcp"])
        async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
            init = await s.initialize()
            assert init.server_info.version == "0.2.0"
            tools = {t.name: t for t in (await s.list_tools()).tools}
            assert sorted(tools) == ["audit_utm_link", "build_utm_link"]
            for t in tools.values():
                assert t.annotations.read_only_hint and t.annotations.idempotent_hint
                assert t.annotations.open_world_hint is False
                assert t.output_schema is not None
                assert all("description" in p for p in t.input_schema["properties"].values())

            out = await s.call_tool("audit_utm_link", {"url": "https://example.com/?utm_source=Google"})
            assert not out.is_error and out.structured_content["ok"] is False

            out = await s.call_tool("build_utm_link", {"url": "https://example.com", "source": "google",
                                                       "medium": "cpc", "campaign": "q1"})
            assert not out.is_error and "utm_campaign=q1" in out.structured_content["link"]

            # Errors must reach the model with a reason it can act on.
            out = await s.call_tool("build_utm_link", {"url": "example.com", "source": "google",
                                                       "medium": "cpc", "campaign": "q1"})
            assert out.is_error and "http(s)" in out.content[0].text
    asyncio.run(run())


def test_build_keeps_untouched_utm_tags_and_empty_segments():
    r = build("https://e.com/?utm_content=hero&utm_source_platform=x&a=1&&b=2", "g", "cpc", "q")
    assert r["link"] == "https://e.com/?utm_content=hero&utm_source_platform=x&a=1&&b=2&utm_source=g&utm_medium=cpc&utm_campaign=q"


def test_spaces_only_value_is_empty():
    issues = audit("https://e.com/?utm_source=a&utm_medium=%20&utm_campaign=x")["issues"]
    assert issues == ["utm_medium is empty."]


def test_direct_and_paid_shopping_if_listed():
    assert channels("(none)", source="(direct)") == ["Direct"]
    assert match_channels("shop.example", "cpc", "q1")["if_source_is_listed"][0] == "Paid Shopping"
    assert "Paid Shopping" not in match_channels("x", "cpc", "shopping")["if_source_is_listed"]
