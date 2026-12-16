# utm-mcp

[![test](https://github.com/edison-martin/utm-mcp/actions/workflows/test.yml/badge.svg)](https://github.com/edison-martin/utm-mcp/actions/workflows/test.yml)

An MCP server that lets Claude (or any MCP client) build and audit UTM campaign links against Google Analytics 4's own rules.

Bad UTM tags are a common reason campaign traffic splits into duplicate rows or lands in GA4's "Unassigned" channel. `Facebook` and `facebook` count as two sources. A medium like `newsletter` matches no default channel rule. This server catches those before a link ships.

## Tools

Both tools are pure functions: no network calls, no API keys. They carry MCP's `readOnlyHint` and `openWorldHint: false` annotations and return structured output with a schema.

| Tool | What it does |
|---|---|
| `build_utm_link` | Adds `utm_source`, `utm_medium` and `utm_campaign` (plus optional `utm_content`, `utm_term`, `utm_id`) to a URL. Replaces any existing copy of the tags you set, in any letter case. Keeps every other query value, including other UTM tags, and the `#fragment` exactly as they were. Returns the link with its audit. |
| `audit_utm_link` | Flags missing, unsupported, duplicate or empty tags, capitals, spaces and hidden characters. Lists every GA4 default channel rule the tags match. |

Bad input, such as a URL without `https://` or a missing source, returns an MCP tool error with a reason the model can act on.

Example: auditing `https://example.com/?utm_source=Facebook&utm_medium=paid%20social` (`url` and `tags` keys left out)

```json
{
  "ok": false,
  "issues": [
    "Missing utm_campaign. GA4 reports missing UTM values as (not set).",
    "utm_source=Facebook has capitals. GA4 values are case sensitive, so this splits reports. Use facebook.",
    "utm_medium='paid social' has spaces. House rule: use 'paid-social' instead."
  ],
  "channels": {
    "matched_channels": ["Paid Other"],
    "if_source_is_listed": ["Paid Shopping", "Paid Search", "Paid Social", "Paid Video"],
    "note": "GA4 also matches utm_source against its own lists of search, social, shopping and video sites, which this tool does not include. Google does not document which rule wins when several match."
  }
}
```

## Install

Needs [uv](https://docs.astral.sh/uv/). Add it to Claude Code:

```bash
claude mcp add utm -- uvx --from git+https://github.com/edison-martin/utm-mcp utm-mcp
```

Then ask Claude: "Audit this link: https://example.com/?utm_source=Google&utm_medium=CPC".

## Develop

```bash
git clone https://github.com/edison-martin/utm-mcp && cd utm-mcp
uv run pytest
```

33 tests cover the audit rules, every channel rule, link building and bad input. One test starts the server over stdio, like a real MCP client, and checks the annotations, output schemas, input descriptions, structured results and error messages. CI runs the suite on Python 3.10 and 3.13.

## Where the rules come from

GA4 rules, from Google's help pages:

- [Collect campaign data with custom URLs](https://support.google.com/analytics/answer/10917952): always set source, medium and campaign. Values are case sensitive, so use lowercase. Missing values show as (not set). The list of supported `utm_` parameters.
- [Default channel group](https://support.google.com/analytics/answer/9756891): the tag-based rule for each channel. Channel rules ignore case. Traffic that matches no rule is "Unassigned".

House rules (link hygiene, marked "House rule" in the output): one value per tag, and no spaces. The suggested hyphen form never loses a channel match, because every spaced value in GA4's lists (`e mail`, `social media`, `social network`) also appears with a hyphen.

## Limits

- GA4 also matches `utm_source` against its own lists of search, social, shopping and video sites. This tool doesn't include those lists, so it reports the paid channels a listed source would add separately.
- Google doesn't say which rule wins when several match, so the tool lists every match instead of guessing one.
- Google Ads, DV360 and CM360 traffic uses separate platform rules, which aren't covered.

## License

MIT
