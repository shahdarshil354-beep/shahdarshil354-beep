#!/usr/bin/env python3
"""
Generate live cyberpunk-themed GitHub telemetry SVGs for a profile README.
Zero external dependencies — uses only the Python 3 standard library.

Environment variables:
  GH_STATS_TOKEN / GITHUB_TOKEN : GitHub API token (GraphQL + REST)
  GITHUB_USERNAME               : Target GitHub username (defaults to GITHUB_REPOSITORY_OWNER)
  STATS_JSON_INPUT              : Optional local JSON snapshot path (for offline testing)
"""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request
from typing import Any

LANG_COLORS = {
    "JavaScript": "#f7df1e",
    "TypeScript": "#3178c6",
    "Python": "#00f5ff",
    "HTML": "#ff5f56",
    "CSS": "#b983ff",
    "SQL": "#00ff9d",
    "Shell": "#89e051",
    "Java": "#ff9f43",
    "C": "#a8b9cc",
    "C++": "#ff2a85",
    "Go": "#00add8",
    "Rust": "#dea584",
    "JSON": "#90a4d4",
    "Markdown": "#7beeff",
}

HEATMAP_LEVELS = {
    0: "#111a30",
    1: "#0d4a5e",
    2: "#009fb7",
    3: "#7b2fff",
    4: "#ff2a85",
}


def graphql_query(token: str, query: str, variables: dict[str, Any]) -> dict[str, Any]:
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode("utf-8"),
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "cyberpunk-profile-telemetry/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if payload.get("errors"):
        raise RuntimeError(f"GraphQL errors: {payload['errors']}")
    return payload["data"]


def fetch_live_data(token: str, username: str) -> dict[str, Any]:
    query = """
    query($login: String!) {
      user(login: $login) {
        login
        name
        createdAt
        followers { totalCount }
        following { totalCount }
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
          totalCount
          nodes {
            name
            stargazerCount
            languages(first: 10, orderBy: { field: SIZE, direction: DESC }) {
              edges {
                size
                node { name color }
              }
            }
          }
        }
        contributionsCollection {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
          restrictedContributionsCount
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                color
              }
            }
          }
        }
      }
    }
    """
    data = graphql_query(token, query, {"login": username})
    return data["user"]


def compute_streaks(days: list[dict[str, Any]]) -> tuple[int, int]:
    """Return (current_streak, longest_streak) from chronological contribution days."""
    longest = 0
    running = 0
    for d in days:
        if d["contributionCount"] > 0:
            running += 1
            if running > longest:
                longest = running
        else:
            running = 0

    current = 0
    for idx in range(len(days) - 1, -1, -1):
        count = days[idx]["contributionCount"]
        if count > 0:
            current += 1
        elif idx == len(days) - 1:
            # Allow today to have 0 commits without breaking yesterday's active streak
            continue
        else:
            break
    return current, longest


def compute_languages(user: dict[str, Any]) -> list[tuple[str, int, float, str]]:
    totals: dict[str, int] = {}
    api_colors: dict[str, str] = {}
    for repo in user["repositories"]["nodes"]:
        for edge in repo.get("languages", {}).get("edges", []):
            name = edge["node"]["name"]
            size = int(edge["size"])
            totals[name] = totals.get(name, 0) + size
            if edge["node"].get("color"):
                api_colors[name] = edge["node"]["color"]

    grand_total = sum(totals.values())
    if grand_total <= 0:
        return []

    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:5]
    result = []
    for name, size in ranked:
        pct = (size / grand_total) * 100.0
        color = LANG_COLORS.get(name, api_colors.get(name, "#00f5ff"))
        result.append((name, size, pct, color))
    return result


def level_for_count(count: int, max_count: int) -> int:
    if count <= 0:
        return 0
    if max_count <= 4:
        return min(count, 4)
    ratio = count / max_count
    if ratio <= 0.25:
        return 1
    if ratio <= 0.5:
        return 2
    if ratio <= 0.75:
        return 3
    return 4


def render_stats_svg(user: dict[str, Any], synced_label: str) -> str:
    contrib = user["contributionsCollection"]
    cal = contrib["contributionCalendar"]
    total_contrib = int(cal["totalContributions"])
    days = [day for week in cal["weeks"] for day in week["contributionDays"]]
    current_streak, longest_streak = compute_streaks(days)

    repos = user["repositories"]
    repo_count = int(repos["totalCount"])
    stars = sum(int(r["stargazerCount"]) for r in repos["nodes"])
    followers = int(user["followers"]["totalCount"])
    prs_issues = int(contrib["totalPullRequestContributions"]) + int(contrib["totalIssueContributions"])

    metrics = [
        ("CONTRIBUTIONS (1Y)", f"{total_contrib:,}", "#00f5ff"),
        ("PUBLIC REPOS", f"{repo_count:,}", "#b983ff"),
        ("STARS EARNED", f"{stars:,}", "#ff5fa6"),
        ("FOLLOWERS", f"{followers:,}", "#00ff9d"),
        ("CURRENT STREAK", f"{current_streak}d", "#00f5ff"),
        ("LONGEST STREAK", f"{longest_streak}d", "#ff9f43"),
    ]

    cards = []
    for i, (label, value, color) in enumerate(metrics):
        col = i % 2
        row = i // 2
        x = 20 + col * 198
        y = 58 + row * 46
        cards.append(
            f'''    <rect x="{x}" y="{y}" width="186" height="38" rx="8" fill="#0b1227" stroke="{color}" stroke-opacity="0.35" stroke-width="1"/>
    <text x="{x + 12}" y="{y + 15}" class="mono" font-size="8.8" fill="#7c93bd" letter-spacing="0.7">{html.escape(label)}</text>
    <text x="{x + 174}" y="{y + 29}" class="mono" font-size="16" font-weight="700" fill="{color}" text-anchor="end">{html.escape(value)}</text>'''
        )

    cards_svg = "\n".join(cards)
    login = html.escape(user["login"])
    footer_right = f"PRs+ISSUES: {prs_issues}"

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 426 218" width="426" height="218" role="img" aria-label="Live GitHub Stats for {login}">
  <defs>
    <linearGradient id="sBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#060b19"/>
      <stop offset="100%" stop-color="#0e142b"/>
    </linearGradient>
    <linearGradient id="sBorder" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#00f5ff" stop-opacity="0.7"/>
      <stop offset="100%" stop-color="#7b2fff" stop-opacity="0.7"/>
    </linearGradient>
  </defs>
  <style>
    .mono {{ font-family: ui-monospace, 'SFMono-Regular', 'JetBrains Mono', 'Fira Code', Menlo, Consolas, monospace; }}
    @keyframes blinkDot {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.3; }} }}
    .live-dot {{ animation: blinkDot 1.8s ease-in-out infinite; }}
  </style>

  <rect x="1.5" y="1.5" width="423" height="215" rx="14" fill="url(#sBg)" stroke="url(#sBorder)" stroke-width="1.5"/>

  <text x="20" y="30" class="mono" font-size="11" fill="#00f5ff" font-weight="700" letter-spacing="1.1">// LIVE_TELEMETRY</text>
  <circle class="live-dot" cx="352" cy="26" r="3.4" fill="#00ff9d"/>
  <text x="362" y="30" class="mono" font-size="9.5" fill="#00ff9d" font-weight="600">SYNCED</text>
  <line x1="20" y1="42" x2="406" y2="42" stroke="#1b2948" stroke-width="1"/>

{cards_svg}

  <line x1="20" y1="196" x2="406" y2="196" stroke="#16213b" stroke-width="1"/>
  <text x="20" y="209" class="mono" font-size="8.6" fill="#5e76a3">UPDATED {html.escape(synced_label)}</text>
  <text x="406" y="209" class="mono" font-size="8.6" fill="#7c93bd" text-anchor="end">{html.escape(footer_right)}</text>
</svg>
'''


def render_languages_svg(user: dict[str, Any], synced_label: str) -> str:
    langs = compute_languages(user)
    if not langs:
        rows_svg = '  <text x="213" y="120" class="mono" font-size="11" fill="#7c93bd" text-anchor="middle">No public language data yet</text>'
        top_lang = "READY"
    else:
        top_lang = langs[0][0].upper()
        parts = []
        bar_max_w = 386.0
        for idx, (name, _size, pct, color) in enumerate(langs):
            y = 60 + idx * 27
            fill_w = max(8.0, (pct / 100.0) * bar_max_w)
            parts.append(
                f'''  <g>
    <circle cx="24" cy="{y + 6}" r="4" fill="{color}"/>
    <text x="36" y="{y + 10}" class="mono" font-size="10.8" fill="#e6f0ff" font-weight="600">{html.escape(name)}</text>
    <text x="406" y="{y + 10}" class="mono" font-size="10.5" fill="{color}" text-anchor="end" font-weight="700">{pct:.1f}%</text>
    <rect x="20" y="{y + 16}" width="386" height="6" rx="3" fill="#131f3a"/>
    <rect class="lbar" x="20" y="{y + 16}" width="{fill_w:.1f}" height="6" rx="3" fill="{color}"/>
  </g>'''
            )
        rows_svg = "\n".join(parts)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 426 218" width="426" height="218" role="img" aria-label="Language Breakdown for {html.escape(user["login"])}">
  <defs>
    <linearGradient id="lBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#060b19"/>
      <stop offset="100%" stop-color="#140d29"/>
    </linearGradient>
    <linearGradient id="lBorder" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#7b2fff" stop-opacity="0.7"/>
      <stop offset="100%" stop-color="#ff2a85" stop-opacity="0.7"/>
    </linearGradient>
  </defs>
  <style>
    .mono {{ font-family: ui-monospace, 'SFMono-Regular', 'JetBrains Mono', 'Fira Code', Menlo, Consolas, monospace; }}
    @keyframes slideBar {{ from {{ transform: scaleX(0); }} to {{ transform: scaleX(1); }} }}
    .lbar {{ transform-box: fill-box; transform-origin: left center; animation: slideBar 1.1s ease-out both; }}
  </style>

  <rect x="1.5" y="1.5" width="423" height="215" rx="14" fill="url(#lBg)" stroke="url(#lBorder)" stroke-width="1.5"/>

  <text x="20" y="30" class="mono" font-size="11" fill="#ff5fa6" font-weight="700" letter-spacing="1.1">// LANG_RADAR</text>
  <text x="406" y="30" class="mono" font-size="9.5" fill="#c79aff" text-anchor="end" font-weight="600">TOP: {html.escape(top_lang)}</text>
  <line x1="20" y1="42" x2="406" y2="42" stroke="#221e42" stroke-width="1"/>

{rows_svg}

  <line x1="20" y1="196" x2="406" y2="196" stroke="#1e1b38" stroke-width="1"/>
  <text x="20" y="209" class="mono" font-size="8.6" fill="#6f6699">NON-FORK PUBLIC REPOS</text>
  <text x="406" y="209" class="mono" font-size="8.6" fill="#7c93bd" text-anchor="end">{html.escape(synced_label)}</text>
</svg>
'''


def render_heatmap_svg(user: dict[str, Any], synced_label: str) -> str:
    cal = user["contributionsCollection"]["contributionCalendar"]
    weeks = cal["weeks"][-53:]
    all_counts = [d["contributionCount"] for w in weeks for d in w["contributionDays"]]
    max_count = max(all_counts) if all_counts else 0
    total_contrib = int(cal["totalContributions"])

    cell = 12
    gap = 3.2
    start_x = 40
    start_y = 48

    rects = []
    for wi, week in enumerate(weeks):
        x = start_x + wi * (cell + gap)
        for di, day in enumerate(week["contributionDays"]):
            y = start_y + di * (cell + gap)
            count = int(day["contributionCount"])
            lvl = level_for_count(count, max_count)
            fill = HEATMAP_LEVELS[lvl]
            label = f"{day['date']}: {count} contribution{'s' if count != 1 else ''}"
            rects.append(
                f'  <rect x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" rx="2.6" fill="{fill}"><title>{html.escape(label)}</title></rect>'
            )

    grid_svg = "\n".join(rects)

    legend_x = 698
    legend_items = []
    for lvl in range(5):
        lx = legend_x + lvl * 18
        legend_items.append(
            f'  <rect x="{lx}" y="160" width="12" height="12" rx="2.5" fill="{HEATMAP_LEVELS[lvl]}"/>'
        )
    legend_svg = "\n".join(legend_items)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 186" width="880" height="186" role="img" aria-label="Contribution Activity Heatmap for {html.escape(user["login"])}">
  <defs>
    <linearGradient id="hBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#060a16"/>
      <stop offset="100%" stop-color="#0d1328"/>
    </linearGradient>
    <linearGradient id="hBorder" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#00f5ff" stop-opacity="0.45"/>
      <stop offset="50%" stop-color="#7b2fff" stop-opacity="0.5"/>
      <stop offset="100%" stop-color="#ff2a85" stop-opacity="0.45"/>
    </linearGradient>
  </defs>
  <style>
    .mono {{ font-family: ui-monospace, 'SFMono-Regular', 'JetBrains Mono', 'Fira Code', Menlo, Consolas, monospace; }}
  </style>

  <rect x="2" y="2" width="876" height="182" rx="14" fill="url(#hBg)" stroke="url(#hBorder)" stroke-width="1.5"/>

  <text x="24" y="30" class="mono" font-size="11.2" fill="#00ff9d" font-weight="700" letter-spacing="1.2">// ACTIVITY_PULSE.LOG</text>
  <text x="856" y="30" class="mono" font-size="10.2" fill="#b4c4e4" text-anchor="end">{total_contrib:,} CONTRIBUTIONS IN THE LAST YEAR</text>

  <!-- Weekday markers -->
  <text x="24" y="71" class="mono" font-size="8.5" fill="#5e76a3">M</text>
  <text x="24" y="101" class="mono" font-size="8.5" fill="#5e76a3">W</text>
  <text x="24" y="132" class="mono" font-size="8.5" fill="#5e76a3">F</text>

{grid_svg}

  <text x="24" y="170" class="mono" font-size="8.8" fill="#5e76a3">AUTO-SYNCED VIA GITHUB ACTIONS · {html.escape(synced_label)}</text>
  <text x="688" y="170" class="mono" font-size="8.8" fill="#7c93bd" text-anchor="end">LESS</text>
{legend_svg}
  <text x="796" y="170" class="mono" font-size="8.8" fill="#7c93bd">MORE</text>
</svg>
'''


def main() -> int:
    repo_root = pathlib.Path(__file__).resolve().parent.parent
    out_dir = repo_root / "assets" / "generated"
    out_dir.mkdir(parents=True, exist_ok=True)

    json_input = os.environ.get("STATS_JSON_INPUT")
    if json_input:
        raw = json.loads(pathlib.Path(json_input).read_text(encoding="utf-8"))
        user = raw["data"]["user"] if "data" in raw else raw
    else:
        token = os.environ.get("GH_STATS_TOKEN") or os.environ.get("GITHUB_TOKEN")
        username = (
            os.environ.get("GITHUB_USERNAME")
            or os.environ.get("GITHUB_REPOSITORY_OWNER")
            or "shahdarshil354-beep"
        )
        if not token:
            print("ERROR: Missing GITHUB_TOKEN / GH_STATS_TOKEN (or STATS_JSON_INPUT).", file=sys.stderr)
            return 1
        try:
            user = fetch_live_data(token, username)
        except urllib.error.HTTPError as exc:
            print(f"ERROR: GitHub API HTTP {exc.code}: {exc.read().decode('utf-8', 'ignore')}", file=sys.stderr)
            return 1

    synced_label = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    (out_dir / "live-stats.svg").write_text(render_stats_svg(user, synced_label), encoding="utf-8")
    (out_dir / "lang-radar.svg").write_text(render_languages_svg(user, synced_label), encoding="utf-8")
    (out_dir / "activity-pulse.svg").write_text(render_heatmap_svg(user, synced_label), encoding="utf-8")

    print(f"Generated 3 cyberpunk telemetry SVGs in {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
