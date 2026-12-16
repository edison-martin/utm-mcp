# utm-mcp

An MCP server that lets Claude (or any MCP client) build and audit UTM campaign links against Google Analytics 4's own rules.

Bad UTM tags are a common reason campaign traffic lands in GA4's "Unassigned" channel or splits into duplicate rows. `Facebook` and `facebook` count as two sources. A medium like `newsletter` matches no default channel. This server catches those before a link ships.

## Tools

| Tool | What it does |
|---|---|
| `build_utm_link` | Adds `utm_source`, `utm_medium`, `utm_campaign` (plus optional `utm_content`, `utm_term`, `utm_id`) to a URL. Keeps the URL's other query values and `#fragment`. Returns the link with its audit. |
| `audit_utm_link` | Flags missing required tags, capitals, spaces, empty values and duplicate tags, then names the GA4 default channel the medium likely maps to. |

Example: auditing `https://example.com/?utm_source=Facebook&utm_medium=paid%20social`

```json
{
  "ok": false,
  "issues": [
    "Missing utm_campaign. GA4 reports it as (not set).",
    "utm_source=Facebook has capitals. GA4 values are case sensitive, so this splits reports. Use facebook.",
    "utm_medium='paid social' has spaces. Use _ or - instead."
  ],
  "likely_channel": "Paid Search, Paid Social or Paid Video (depends on utm_source)"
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

The tests cover the audit rules, the channel mapping, link building, and one end-to-end run that starts the server over stdio and calls both tools.

## Rules and limits

The rules come from Google's GA4 help pages:

- [Collect campaign data with custom URLs](https://support.google.com/analytics/answer/10917952): always set source, medium and campaign; values are case sensitive; use lowercase.
- [Default channel group](https://support.google.com/analytics/answer/9756891): the medium rules for each channel. Traffic that matches no rule is "Unassigned".

The channel guess uses the medium only. GA4 also matches sources against its own lists of search, social, shopping and video sites, so a source like `email` can change the result. Google Ads auto-tagged traffic follows separate rules.

## License

MIT
