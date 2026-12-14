"""Self-contained HTML sprint report.

The markup is the report the Talentino team has been using, with every
team-specific string (display name, targets, Jira base URL, tracked statuses,
labels, issue types) taken from the resolved TeamConfig instead of being
hardcoded. The output is a single file: Tailwind from CDN, all data inlined,
sortable tables, per-section comment boxes and markdown / Confluence export.
"""

from __future__ import annotations

import html
from typing import Any

from lib.team_config import TeamConfig

_ASSIGNEE_COLORS = (
    ("bg-blue-100", "text-blue-800", "border-blue-300"),
    ("bg-green-100", "text-green-800", "border-green-300"),
    ("bg-purple-100", "text-purple-800", "border-purple-300"),
    ("bg-pink-100", "text-pink-800", "border-pink-300"),
    ("bg-indigo-100", "text-indigo-800", "border-indigo-300"),
    ("bg-yellow-100", "text-yellow-800", "border-yellow-300"),
    ("bg-teal-100", "text-teal-800", "border-teal-300"),
    ("bg-orange-100", "text-orange-800", "border-orange-300"),
    ("bg-cyan-100", "text-cyan-800", "border-cyan-300"),
    ("bg-lime-100", "text-lime-800", "border-lime-300"),
)
_TYPE_STYLES = {
    "bug": ("🐛", "text-red-600"),
    "story": ("📖", "text-green-600"),
    "task": ("✓", "text-blue-600"),
}
_LOWER_IS_BETTER = ("breakdown_meter", "cycle_time")
_HIGHER_IS_BETTER = ("velocity", "sprint_goal")


def basis_label(as_of: str | None) -> str:
    """How to describe the point in time the numbers describe."""
    if not as_of:
        return "live Jira state"
    return f"state at sprint close, {as_of[:10]}"


def generate_assignee_color(name: str) -> str:
    """A stable badge colour per assignee, derived from the name."""
    if name == "Unassigned":
        return "bg-gray-100 text-gray-600 border-gray-300"
    hash_val = sum(ord(char) for char in name)
    bg, text, border = _ASSIGNEE_COLORS[hash_val % len(_ASSIGNEE_COLORS)]
    return f"{bg} {text} border {border}"


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _type_style(issue_type: str, cfg: TeamConfig) -> tuple[str, str]:
    return _TYPE_STYLES[cfg.type_kind(issue_type)]


def _slug(value: str) -> str:
    return "".join(char if char.isalnum() else "-" for char in value.lower())


def _duration_cell(days: float) -> str:
    return "—" if days < 0.1 else f"{days:.1f}d"


def _format_comparison(
    current_value: Any, previous_value: Any, metric_type: str, unit: str
) -> str:
    if previous_value is None:
        return ""
    try:
        current = float(current_value)
        previous = float(previous_value)
    except (ValueError, TypeError):
        return (
            f'<div class="text-xs text-gray-500 mt-1">Previous: '
            f"{_esc(previous_value)}{unit}</div>"
        )

    base_text = f'<div class="text-xs text-gray-500 mt-1">Previous: {previous}{unit}'
    if current == previous:
        return base_text + "</div>"

    diff = current - previous
    pct_change = abs(diff / previous * 100) if previous != 0 else 0
    arrow = "↗" if diff > 0 else "↘"
    improved = (diff < 0) if metric_type in _LOWER_IS_BETTER else (diff > 0)
    if metric_type in _LOWER_IS_BETTER or metric_type in _HIGHER_IS_BETTER:
        color = "text-green-600" if improved else "text-red-600"
        trend = "better" if improved else "worse"
    else:
        color = "text-gray-600"
        trend = "up" if diff > 0 else "down"

    change_text = (
        f' <span class="{color}">{arrow} {abs(diff):.1f}{unit} '
        f"({pct_change:.1f}% {trend})</span>"
    )
    return base_text + change_text + "</div>"


def _status_badge(status: str) -> tuple[str, str, str]:
    if status == "green":
        return (
            "✓ GREEN",
            "bg-green-100 text-green-800 border-green-300",
            "border-green-500",
        )
    return "✗ RED", "bg-red-100 text-red-800 border-red-300", "border-red-500"


def _sortable_th(
    table_id: str, index: int, label: str, align: str, extra: str = ""
) -> str:
    return f"""
                            <th class="sortable px-6 py-3 text-{align} text-xs font-bold text-gray-600 uppercase cursor-pointer hover:bg-gray-100" onclick="sortTableById('{table_id}', {index})"{extra}>
                                {label} <span class="sort-icon">▲</span>
                            </th>"""


def _assignee_cell(name: str) -> str:
    color = generate_assignee_color(name)
    return f"""
            <td class="px-6 py-4 whitespace-nowrap text-center">
                <span class="inline-block px-2 py-1 rounded-full text-xs font-semibold {color}">{_esc(name)}</span>
            </td>"""


def _key_cell(issue_key: str, cfg: TeamConfig) -> str:
    return f"""
            <td class="px-6 py-4 whitespace-nowrap text-sm font-mono">
                <a href="{cfg.browse_url(issue_key)}" target="_blank" class="text-blue-600 hover:text-blue-800 hover:underline font-semibold">{_esc(issue_key)}</a>
            </td>"""


def _type_cell(issue_type: str, cfg: TeamConfig, align: str = "center") -> str:
    icon, color = _type_style(issue_type, cfg)
    return f"""
            <td class="px-6 py-4 whitespace-nowrap text-sm text-{align}">
                <span class="{color} text-lg" title="{_esc(issue_type)}">{icon}</span>
            </td>"""


def _cycle_time_rows(issues: list[dict[str, Any]], cfg: TeamConfig) -> str:
    rows = ""
    details = [issue for issue in issues if issue["created"] and issue["resolved"]]
    details.sort(key=lambda issue: issue["cycle_time"] or 0)
    for issue in details:
        status_times = issue.get("status_times") or {}
        status_cells = ""
        for status in cfg.tracked_statuses:
            display = _duration_cell(status_times.get(status, 0) or 0)
            tone = "text-gray-400" if display == "—" else "text-gray-800 font-semibold"
            status_cells += (
                f'\n            <td class="px-6 py-4 text-center text-sm {tone}">'
                f"{display}</td>"
            )
        cycle = issue["cycle_time"] or 0
        lead = issue["lead_time"] or 0
        cycle_display = f"{cycle:.2f}d" if cycle else "—"
        lead_display = f"{lead:.2f}d" if lead else "—"
        rows += f"""
        <tr class="hover:bg-slate-50">{_type_cell(issue["type"], cfg)}{_key_cell(issue["key"], cfg)}
            <td class="px-6 py-4 text-sm text-gray-800">{_esc(issue["summary"][:50])}...</td>{_assignee_cell(issue["assignee"])}{status_cells}
            <td class="px-6 py-4 whitespace-nowrap text-sm text-right font-bold text-gray-900">{cycle_display}</td>
            <td class="px-6 py-4 whitespace-nowrap text-sm text-right text-gray-500 italic">{lead_display}</td>
        </tr>"""
    return rows


def _incomplete_rows(issues: list[dict[str, Any]], cfg: TeamConfig) -> str:
    rows = ""
    for issue in issues:
        if issue["original_estimate"] <= 0:
            continue
        reason = (
            "Not started"
            if cfg.is_initial(issue["status"])
            else f"Still {issue['status']} at sprint close"
        )
        rows += f"""
        <tr class="hover:bg-red-50">{_type_cell(issue["type"], cfg)}{_key_cell(issue["key"], cfg)}
            <td class="px-6 py-4 text-sm text-gray-800">{_esc(issue["summary"][:60])}...</td>{_assignee_cell(issue["assignee"])}
            <td class="px-6 py-4 whitespace-nowrap text-sm text-right font-bold text-gray-800">{issue["original_estimate"]:.1f}h</td>
            <td class="px-6 py-4 text-sm text-gray-600">{reason}</td>
        </tr>"""
    return rows


def _goal_rows(issues: list[dict[str, Any]], cfg: TeamConfig) -> str:
    rows = ""
    for issue in issues:
        done = issue["is_done"]
        status_class = (
            "bg-green-100 text-green-800 border border-green-300"
            if done
            else "bg-red-100 text-red-800 border border-red-300"
        )
        status_text = "✓ Done" if done else "✗ Not Done"
        rows += f"""
        <tr class="hover:bg-slate-50">{_type_cell(issue["type"], cfg)}{_key_cell(issue["key"], cfg)}
            <td class="px-6 py-4 text-sm text-gray-800">{_esc(issue["summary"])}</td>{_assignee_cell(issue["assignee"])}
            <td class="px-6 py-4 whitespace-nowrap text-center">
                <span class="inline-block px-3 py-1 rounded-full text-xs font-bold {status_class}">{status_text}</span>
            </td>
        </tr>"""
    return rows


def _issue_rows(issues: list[dict[str, Any]], cfg: TeamConfig) -> str:
    rows = ""
    for issue in issues:
        if issue["is_done"]:
            status_class = "bg-green-100 text-green-800 border-green-300"
        elif cfg.is_active(issue["status"]):
            status_class = "bg-blue-100 text-blue-800 border-blue-300"
        else:
            status_class = "bg-gray-100 text-gray-800 border-gray-300"

        time_spent = issue.get("time_spent") or 0
        time_spent_display = f"{time_spent:.1f}h" if time_spent > 0 else "—"

        label_badges = []
        if issue["is_goal"]:
            label_badges.append(
                '<span class="inline-block px-2 py-1 bg-purple-100 text-purple-800 '
                'rounded-full text-xs font-bold">🎯 Goal</span>'
            )
        if issue["is_placeholder"]:
            label_badges.append(
                '<span class="inline-block px-2 py-1 bg-amber-100 text-amber-800 '
                'rounded-full text-xs font-bold">📌 Placeholder</span>'
            )
        labels_html = (
            f'<div class="flex flex-wrap gap-1 justify-center">'
            f"{''.join(label_badges)}</div>"
            if label_badges
            else '<span class="text-gray-400">-</span>'
        )

        rows += f"""
            <tr class="hover:bg-slate-50">{_type_cell(issue["type"], cfg)}{_key_cell(issue["key"], cfg)}
                <td class="px-6 py-4 text-sm text-gray-800">{_esc(issue["summary"])}</td>{_assignee_cell(issue["assignee"])}
                <td class="px-6 py-4 whitespace-nowrap text-center">
                    <span class="inline-block px-3 py-1 rounded-full text-xs font-bold border {status_class}">{_esc(issue["status"])}</span>
                </td>
                <td class="px-6 py-4 whitespace-nowrap text-sm text-right font-bold text-gray-800">{issue["original_estimate"]:.1f}h</td>
                <td class="px-6 py-4 whitespace-nowrap text-sm text-right font-semibold text-green-700">{time_spent_display}</td>
                <td class="px-6 py-4 whitespace-nowrap text-center">
                    {labels_html}
                </td>
            </tr>"""
    return rows


def _cycle_time_headers(cfg: TeamConfig) -> str:
    table = "cycleTimeTable"
    headers = _sortable_th(table, 0, "Type", "center")
    headers += _sortable_th(table, 1, "Issue", "left")
    headers += _sortable_th(table, 2, "Summary", "left")
    headers += _sortable_th(table, 3, "Assignee", "center")
    for offset, status in enumerate(cfg.tracked_statuses):
        headers += _sortable_th(table, 4 + offset, _esc(status), "center")
    tracked = len(cfg.tracked_statuses)
    headers += _sortable_th(
        table,
        4 + tracked,
        "Cycle Time ⏱️",
        "right",
        ' title="Time from In Progress to Done"',
    )
    headers += _sortable_th(
        table,
        5 + tracked,
        "Lead Time 📅",
        "right",
        ' title="Time from Created to Done (not in cycle time calculation)"',
    )
    return headers


def _incomplete_headers() -> str:
    table = "incompleteTable"
    return (
        _sortable_th(table, 0, "Type", "center")
        + _sortable_th(table, 1, "Issue", "left")
        + _sortable_th(table, 2, "Summary", "left")
        + _sortable_th(table, 3, "Assignee", "center")
        + _sortable_th(table, 4, "Estimate", "right")
        + _sortable_th(table, 5, "Reason", "left")
    )


def _goal_headers() -> str:
    table = "goalTable"
    return (
        _sortable_th(table, 0, "Type", "center")
        + _sortable_th(table, 1, "Issue Key", "left")
        + _sortable_th(table, 2, "Summary", "left")
        + _sortable_th(table, 3, "Assignee", "center")
        + _sortable_th(table, 4, "Status", "center")
    )


def _issues_headers() -> str:
    table = "issuesTable"
    return (
        _sortable_th(table, 0, "Type", "center")
        + _sortable_th(table, 1, "Key", "left")
        + _sortable_th(table, 2, "Summary", "left")
        + _sortable_th(table, 3, "Assignee", "center")
        + _sortable_th(table, 4, "Status", "center")
        + _sortable_th(table, 5, "Estimate", "right")
        + _sortable_th(table, 6, "Log Time", "right")
        + _sortable_th(table, 7, "Labels", "center")
    )


def _insights(m: dict[str, Any]) -> str:
    blocks = []
    if m["breakdown_meter"]["status"] == "green":
        blocks.append(
            '<div class="p-3 bg-green-50 border-l-4 border-green-500 rounded">'
            '<p class="text-sm font-semibold text-green-800">✓ Well-Broken Down Work'
            f'</p><p class="text-xs text-green-700 mt-1">Average of '
            f"{m['breakdown_meter']['value']}h per ticket</p></div>"
        )
    if m["cycle_time"]["status"] == "red":
        blocks.append(
            '<div class="p-3 bg-red-50 border-l-4 border-red-500 rounded">'
            '<p class="text-sm font-semibold text-red-800">⚠ Long Cycle Time</p>'
            f'<p class="text-xs text-red-700 mt-1">{m["cycle_time"]["value"]} days '
            "median</p></div>"
        )
    if m["velocity"]["status"] == "red":
        blocks.append(
            '<div class="p-3 bg-red-50 border-l-4 border-red-500 rounded">'
            '<p class="text-sm font-semibold text-red-800">⚠ Low Velocity</p>'
            f'<p class="text-xs text-red-700 mt-1">{m["velocity"]["value"]}% '
            "completion</p></div>"
        )
    return "\n                    ".join(blocks)


def generate_html(
    metrics: dict[str, Any],
    cfg: TeamConfig,
    previous_metrics: dict[str, Any] | None = None,
) -> str:
    """Render the full single-file report."""
    m = metrics["metrics"]
    issues = metrics["issues"]
    prev_m = previous_metrics["metrics"] if previous_metrics else None
    prev_name = previous_metrics["sprint_name"] if previous_metrics else ""
    targets = cfg.targets

    bm_badge, bm_class, bm_border = _status_badge(m["breakdown_meter"]["status"])
    ct_badge, ct_class, ct_border = _status_badge(m["cycle_time"]["status"])
    vel_badge, vel_class, vel_border = _status_badge(m["velocity"]["status"])
    sg_badge, sg_class, sg_border = _status_badge(m["sprint_goal"]["status"])

    goal_issues = [issue for issue in issues if issue["is_goal"]]
    closed = [issue for issue in issues if issue["is_done"]]
    in_progress = [issue for issue in issues if cfg.is_active(issue["status"])]
    open_issues = [issue for issue in issues if cfg.is_initial(issue["status"])]
    blocked = [issue for issue in issues if cfg.is_blocked(issue["status"])]
    estimated = [issue for issue in issues if issue["original_estimate"] > 0]
    incomplete = [issue for issue in issues if not issue["is_done"]]
    incomplete_committed = [
        issue
        for issue in incomplete
        if issue["original_estimate"] > 0 or not cfg.is_initial(issue["status"])
    ]

    cycle_time_rows = _cycle_time_rows(issues, cfg)
    incomplete_rows = _incomplete_rows(incomplete_committed, cfg)
    goal_rows = _goal_rows(goal_issues, cfg)
    issues_html = _issue_rows(issues, cfg)

    prev_basis = basis_label(previous_metrics["as_of"]) if previous_metrics else ""
    comparison_note = (
        f'<p class="text-sm text-blue-200 mt-1">Compared against: {_esc(prev_name)}'
        f" — {_esc(prev_basis)}</p>"
        if prev_name
        else ""
    )
    basis_note = (
        f'<p class="text-sm text-blue-200 mt-1">Metrics reflect '
        f"{_esc(basis_label(metrics.get('as_of')))}</p>"
    )
    sprint_name = metrics["sprint_name"]
    file_slug = _slug(sprint_name)
    browse_base = f"{cfg.jira_base_url.rstrip('/')}/browse"
    cycle_start_label = " / ".join(cfg.cycle_start_statuses) or "In Progress"

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Sprint Metrics Report - {_esc(sprint_name)}</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <style>
        .sortable {{ cursor: pointer; user-select: none; }}
        .sortable:hover {{ background-color: #f3f4f6; }}
        .sort-icon {{ display: inline-block; margin-left: 0.25rem; opacity: 0.3; }}
        .sort-icon.active {{ opacity: 1; }}

        @media print {{
            .print\\:hidden {{ display: none !important; }}

            /* Portrait mode with readable text */
            body {{
                background: white !important;
                padding: 0.5cm !important;
                font-size: 9px !important;
                max-width: 100% !important;
                line-height: 1.2 !important;
            }}

            h1 {{ font-size: 16px !important; margin: 4px 0 !important; }}
            h2 {{ font-size: 13px !important; margin: 8px 0 4px 0 !important; padding-bottom: 2px !important; border-bottom: 2px solid #000 !important; }}
            h3 {{ font-size: 11px !important; margin: 6px 0 3px 0 !important; }}

            table {{
                font-size: 8px !important;
                margin: 4px 0 !important;
                width: 100% !important;
                border-collapse: collapse !important;
            }}

            th, td {{
                padding: 3px 4px !important;
                font-size: 8px !important;
                line-height: 1.1 !important;
                border: 1px solid #ddd !important;
            }}

            th {{
                background: #e5e7eb !important;
                color: #000 !important;
                font-weight: bold !important;
                font-size: 7px !important;
                text-transform: uppercase !important;
            }}

            /* Shrink summary for portrait */
            td:nth-child(3) {{
                max-width: 120px !important;
                font-size: 7px !important;
                overflow: hidden !important;
                text-overflow: ellipsis !important;
                white-space: nowrap !important;
            }}

            .metric-card, .section, .rounded-xl {{
                padding: 6px !important;
                margin: 4px 0 !important;
                page-break-inside: avoid !important;
            }}

            .comments-box {{
                padding: 6px !important;
                margin: 4px 0 !important;
                font-size: 8px !important;
                border: 2px solid #f59e0b !important;
                background: #fef3c7 !important;
            }}

            * {{
                box-shadow: none !important;
                text-shadow: none !important;
                border-radius: 0 !important;
            }}

            .border-green-500 {{ border-left: 3px solid #22c55e !important; background: white !important; }}
            .border-red-500 {{ border-left: 3px solid #ef4444 !important; background: white !important; }}
            .border-yellow-500 {{ border-left: 3px solid #f59e0b !important; background: white !important; }}
            .border-blue-500 {{ border-left: 3px solid #3b82f6 !important; background: white !important; }}

            .header, .bg-gradient-to-r {{
                background: #2563eb !important;
                padding: 8px !important;
                margin-bottom: 6px !important;
                color: white !important;
            }}

            .rounded-xl {{ page-break-inside: auto !important; }}
            tr {{ page-break-inside: avoid !important; }}

            .grid {{
                display: block !important;
                font-size: 8px !important;
            }}

            .grid > div {{
                display: inline-block !important;
                width: 48% !important;
                padding: 4px !important;
                margin: 2px !important;
            }}

            @page {{
                size: A4 portrait;
                margin: 1cm;
            }}

            .max-w-7xl, .max-w-1400px {{
                max-width: 100% !important;
                padding: 0 !important;
                margin: 0 !important;
            }}

            span.inline-block {{
                font-size: 7px !important;
                padding: 1px 4px !important;
                border-width: 1px !important;
            }}

            .status-badge, .badge {{
                font-size: 7px !important;
                padding: 2px 6px !important;
            }}

            p {{ margin: 2px 0 !important; }}
        }}
    </style>
</head>
<body class="bg-gradient-to-br from-slate-50 via-blue-50 to-indigo-50 min-h-screen p-8">
    <div class="max-w-7xl mx-auto">
        <!-- Export Buttons -->
        <div class="mb-6 flex gap-4 justify-end print:hidden">
            <button onclick="exportToMarkdown()" class="px-6 py-3 bg-blue-600 text-white rounded-lg hover:bg-blue-700 font-semibold shadow-lg flex items-center gap-2">
                <span>📄</span> Export to Markdown
            </button>
            <button onclick="exportToConfluenceHTML()" class="px-6 py-3 bg-purple-600 text-white rounded-lg hover:bg-purple-700 font-semibold shadow-lg flex items-center gap-2">
                <span>🌐</span> Export to HTML (Confluence)
            </button>
            <button onclick="window.print()" class="px-6 py-3 bg-green-600 text-white rounded-lg hover:bg-green-700 font-semibold shadow-lg flex items-center gap-2">
                <span>🖨️</span> Print / PDF
            </button>
        </div>

        <!-- Header -->
        <div class="bg-gradient-to-r from-blue-600 to-indigo-700 rounded-2xl shadow-2xl p-8 mb-8 text-white">
            <h1 class="text-4xl font-bold mb-2">📊 Sprint Metrics Report</h1>
            <p class="text-2xl font-semibold text-blue-100">{_esc(cfg.display_name)}</p>
            <p class="text-lg text-blue-200 mt-2">Sprint: {_esc(sprint_name)}</p>
            {basis_note}
            {comparison_note}
            <p class="text-sm text-blue-200 mt-4">Generated: {metrics["report_date"]}</p>
            <p class="text-lg font-bold mt-2">{metrics["total_issues"]} Total Issues</p>
        </div>

        <!-- Metric Cards -->
        <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-8">
            <div class="bg-white rounded-xl shadow-lg p-6 border-l-4 {bm_border}">
                <h3 class="text-sm font-bold text-gray-600 uppercase mb-2">📏 Breakdown Meter</h3>
                <div class="text-5xl font-bold text-gray-900 mb-2">{m["breakdown_meter"]["value"]}h</div>
                <div class="text-xs text-gray-500 mb-3">Target: {_esc(targets.breakdown_label)}</div>
                <span class="inline-block px-3 py-1 rounded-full text-xs font-bold border-2 {bm_class}">{bm_badge}</span>
                {_format_comparison(m["breakdown_meter"]["value"], prev_m["breakdown_meter"]["value"] if prev_m else None, "breakdown_meter", "h")}
                <div class="mt-4 pt-4 border-t border-gray-200">
                    <p class="text-sm text-gray-600">{m["breakdown_meter"]["committed"]} tickets committed</p>
                </div>
            </div>

            <div class="bg-white rounded-xl shadow-lg p-6 border-l-4 {ct_border}">
                <h3 class="text-sm font-bold text-gray-600 uppercase mb-2">⏱️ Cycle Time</h3>
                <div class="text-5xl font-bold text-gray-900 mb-2">{m["cycle_time"]["value"]}d</div>
                <div class="text-xs text-gray-500 mb-3">Target: {_esc(targets.cycle_time_label)}</div>
                <span class="inline-block px-3 py-1 rounded-full text-xs font-bold border-2 {ct_class}">{ct_badge}</span>
                {_format_comparison(m["cycle_time"]["value"], prev_m["cycle_time"]["value"] if prev_m else None, "cycle_time", "d")}
                <div class="mt-4 pt-4 border-t border-gray-200">
                    <p class="text-sm text-gray-600">{m["cycle_time"]["qualifying"]} qualifying issues</p>
                </div>
            </div>

            <div class="bg-white rounded-xl shadow-lg p-6 border-l-4 {vel_border}">
                <h3 class="text-sm font-bold text-gray-600 uppercase mb-2">🚀 Velocity</h3>
                <div class="text-5xl font-bold text-gray-900 mb-2">{m["velocity"]["value"]}%</div>
                <div class="text-xs text-gray-500 mb-3">Target: {_esc(targets.velocity_label)}</div>
                <span class="inline-block px-3 py-1 rounded-full text-xs font-bold border-2 {vel_class}">{vel_badge}</span>
                {_format_comparison(m["velocity"]["value"], prev_m["velocity"]["value"] if prev_m else None, "velocity", "%")}
                <div class="mt-4 pt-4 border-t border-gray-200">
                    <p class="text-sm text-gray-600">{m["velocity"]["completed"]}h / {m["velocity"]["committed"]}h</p>
                </div>
            </div>

            <div class="bg-white rounded-xl shadow-lg p-6 border-l-4 {sg_border}">
                <h3 class="text-sm font-bold text-gray-600 uppercase mb-2">🎯 Sprint Goal</h3>
                <div class="text-5xl font-bold text-gray-900 mb-2">{m["sprint_goal"]["value"]}%</div>
                <div class="text-xs text-gray-500 mb-3">Target: {_esc(targets.sprint_goal_label)}</div>
                <span class="inline-block px-3 py-1 rounded-full text-xs font-bold border-2 {sg_class}">{sg_badge}</span>
                {_format_comparison(m["sprint_goal"]["value"], prev_m["sprint_goal"]["value"] if prev_m else None, "sprint_goal", "%")}
                <div class="mt-4 pt-4 border-t border-gray-200">
                    <p class="text-sm text-gray-600">{m["sprint_goal"]["done"]} / {m["sprint_goal"]["total"]} completed</p>
                </div>
            </div>
        </div>

        <!-- Analysis -->
        <div class="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-8">
            <div class="bg-white rounded-xl shadow-lg p-6">
                <h2 class="text-xl font-bold text-gray-800 mb-4">📈 Issue Status Breakdown</h2>
                <div class="space-y-3">
                    <div class="flex items-center justify-between p-3 bg-green-50 rounded-lg">
                        <span class="font-semibold text-green-800">✓ Closed</span>
                        <span class="text-2xl font-bold text-green-900">{len(closed)}</span>
                    </div>
                    <div class="flex items-center justify-between p-3 bg-blue-50 rounded-lg">
                        <span class="font-semibold text-blue-800">🔄 In Progress / Review</span>
                        <span class="text-2xl font-bold text-blue-900">{len(in_progress)}</span>
                    </div>
                    <div class="flex items-center justify-between p-3 bg-gray-50 rounded-lg">
                        <span class="font-semibold text-gray-800">📋 {_esc(cfg.initial_status)}</span>
                        <span class="text-2xl font-bold text-gray-900">{len(open_issues)}</span>
                    </div>
                    <div class="flex items-center justify-between p-3 bg-red-50 rounded-lg">
                        <span class="font-semibold text-red-800">🚫 Blocked</span>
                        <span class="text-2xl font-bold text-red-900">{len(blocked)}</span>
                    </div>
                </div>
            </div>

            <div class="bg-white rounded-xl shadow-lg p-6">
                <h2 class="text-xl font-bold text-gray-800 mb-4">💡 Key Insights</h2>
                <div class="space-y-3">
                    {_insights(m)}
                    <div class="p-3 bg-blue-50 border-l-4 border-blue-500 rounded">
                        <p class="text-sm font-semibold text-blue-800">📊 Sprint Goals</p>
                        <p class="text-xs text-blue-700 mt-1">{m["sprint_goal"]["done"]}/{m["sprint_goal"]["total"]} issues completed</p>
                    </div>
                </div>
            </div>
        </div>

        <!-- Detailed Cycle Time Breakdown -->
        <div class="bg-white rounded-xl shadow-lg p-6 mb-8">
            <h2 class="text-2xl font-bold text-gray-800 mb-4">⏱️ 2. Cycle Time Details</h2>
            <div class="bg-blue-50 border-l-4 border-blue-500 p-4 mb-4 text-sm">
                <p class="text-blue-900 mb-2">
                    <strong>Median Cycle Time:</strong> {m["cycle_time"]["value"]} days — elapsed time from <strong>first "{_esc(cycle_start_label)}"</strong> to <strong>done</strong>.
                </p>
                <p class="text-blue-800 text-xs mb-2">
                    <strong>Qualifying issues: {m["cycle_time"]["qualifying"]}</strong>
                </p>
                <p class="text-gray-600 text-xs italic border-t border-gray-300 pt-2 mt-2">
                    📅 <strong>Lead Time</strong> (shown in gray) measures from ticket <strong>creation</strong> to <strong>done</strong> and is <u>not</u> included in cycle time calculation.
                    Lead time includes time before work started.
                </p>
            </div>
            <div class="overflow-x-auto">
                <table id="cycleTimeTable" class="min-w-full divide-y divide-gray-200">
                    <thead class="bg-gray-50">
                        <tr>{_cycle_time_headers(cfg)}
                        </tr>
                    </thead>
                    <tbody class="bg-white divide-y divide-gray-200">
                        {cycle_time_rows}
                    </tbody>
                </table>
            </div>

            <!-- Bug vs Task Cycle Time Breakdown -->
            <div class="mt-6 grid grid-cols-1 md:grid-cols-2 gap-4">
                <div class="bg-red-50 rounded-lg p-4 border-2 border-red-200">
                    <div class="flex items-center mb-2">
                        <span class="text-2xl mr-2">🐛</span>
                        <h3 class="text-lg font-bold text-red-900">Bugs Cycle Time</h3>
                    </div>
                    <div class="space-y-2">
                        <p class="text-sm text-red-800">
                            <strong>Average:</strong> <span class="text-2xl font-bold">{m["cycle_time"]["by_type"]["bugs"]["average"]}d</span>
                        </p>
                        <p class="text-sm text-red-800">
                            <strong>Median:</strong> <span class="text-xl font-semibold">{m["cycle_time"]["by_type"]["bugs"]["median"]}d</span>
                        </p>
                        <p class="text-xs text-red-700">
                            Based on {m["cycle_time"]["by_type"]["bugs"]["count"]} completed bugs
                        </p>
                    </div>
                </div>

                <div class="bg-blue-50 rounded-lg p-4 border-2 border-blue-200">
                    <div class="flex items-center mb-2">
                        <span class="text-2xl mr-2">✓</span>
                        <h3 class="text-lg font-bold text-blue-900">Tasks/Stories Cycle Time</h3>
                    </div>
                    <div class="space-y-2">
                        <p class="text-sm text-blue-800">
                            <strong>Average:</strong> <span class="text-2xl font-bold">{m["cycle_time"]["by_type"]["tasks"]["average"]}d</span>
                        </p>
                        <p class="text-sm text-blue-800">
                            <strong>Median:</strong> <span class="text-xl font-semibold">{m["cycle_time"]["by_type"]["tasks"]["median"]}d</span>
                        </p>
                        <p class="text-xs text-blue-700">
                            Based on {m["cycle_time"]["by_type"]["tasks"]["count"]} completed tasks/stories
                        </p>
                    </div>
                </div>
            </div>

            <!-- Comment Box for Cycle Time -->
            <div class="mt-6 print:break-inside-avoid">
                <label class="block text-sm font-semibold text-gray-700 mb-2">💬 Comments on Cycle Time:</label>
                <textarea
                    id="comment-cycle-time"
                    class="w-full px-4 py-3 border-2 border-gray-300 rounded-lg focus:border-blue-500 focus:ring-2 focus:ring-blue-200 resize-y print:border-0 print:p-0"
                    rows="3"
                    placeholder="Add your analysis, insights, or notes about cycle time here..."
                ></textarea>
            </div>
        </div>

        <!-- Detailed Velocity Breakdown -->
        <div class="bg-white rounded-xl shadow-lg p-6 mb-8">
            <h2 class="text-2xl font-bold text-gray-800 mb-4">🚀 3. Velocity Details</h2>
            <div class="bg-blue-50 border-l-4 border-blue-500 p-4 mb-4 text-sm">
                <p class="text-blue-900 mb-2">
                    <strong>Jira Velocity:</strong> {m["velocity"]["committed"]}h committed at sprint start,
                    {m["velocity"]["completed"]}h completed by sprint end → {m["velocity"]["value"]}%
                    (completed ÷ committed)
                </p>
                <p class="text-blue-800 text-xs">Mid-sprint additions excluded from these hours.</p>
            </div>

            <div class="grid grid-cols-1 md:grid-cols-3 gap-4 mb-6">
                <div class="bg-gray-50 rounded-lg p-4 border border-gray-200">
                    <p class="text-xs text-gray-600 mb-1">Committed (at sprint start)</p>
                    <p class="text-3xl font-bold text-gray-900">{m["velocity"]["committed"]}h</p>
                    <p class="text-xs text-gray-500 mt-1">({len(estimated)} issues)</p>
                </div>
                <div class="bg-green-50 rounded-lg p-4 border border-green-200">
                    <p class="text-xs text-green-700 mb-1">Completed (by sprint end)</p>
                    <p class="text-3xl font-bold text-green-900">{m["velocity"]["completed"]}h</p>
                    <p class="text-xs text-green-600 mt-1">({len(closed)} issues)</p>
                </div>
                <div class="bg-red-50 rounded-lg p-4 border border-red-200">
                    <p class="text-xs text-red-700 mb-1">Not Completed</p>
                    <p class="text-3xl font-bold text-red-900">{m["velocity"]["not_completed"]}h</p>
                    <p class="text-xs text-red-600 mt-1">({len(incomplete_committed)} issues)</p>
                </div>
            </div>

            <h3 class="text-lg font-bold text-gray-800 mb-3">Committed Incomplete Issues:</h3>
            <div class="overflow-x-auto">
                <table id="incompleteTable" class="min-w-full divide-y divide-gray-200">
                    <thead class="bg-gray-50">
                        <tr>{_incomplete_headers()}
                        </tr>
                    </thead>
                    <tbody class="bg-white divide-y divide-gray-200">
                        {incomplete_rows}
                    </tbody>
                </table>
            </div>

            <!-- Comment Box for Velocity -->
            <div class="mt-6 print:break-inside-avoid">
                <label class="block text-sm font-semibold text-gray-700 mb-2">💬 Comments on Velocity:</label>
                <textarea
                    id="comment-velocity"
                    class="w-full px-4 py-3 border-2 border-gray-300 rounded-lg focus:border-blue-500 focus:ring-2 focus:ring-blue-200 resize-y print:border-0 print:p-0"
                    rows="3"
                    placeholder="Add your analysis of velocity and completion rate here..."
                ></textarea>
            </div>
        </div>

        <!-- Detailed Sprint Goal Breakdown -->
        <div class="bg-white rounded-xl shadow-lg p-6 mb-8">
            <h2 class="text-2xl font-bold text-gray-800 mb-4">🎯 4. Sprint Goal Completion Rate</h2>
            <div class="bg-blue-50 border-l-4 border-blue-500 p-4 mb-4">
                <p class="text-blue-900 text-lg font-bold">
                    Completion Rate: {m["sprint_goal"]["value"]}%
                    ({m["sprint_goal"]["done"]}/{m["sprint_goal"]["total"]})
                </p>
            </div>
            <div class="overflow-x-auto">
                <table id="goalTable" class="min-w-full divide-y divide-gray-200">
                    <thead class="bg-gray-50">
                        <tr>{_goal_headers()}
                        </tr>
                    </thead>
                    <tbody class="bg-white divide-y divide-gray-200">
                        {goal_rows}
                    </tbody>
                </table>
            </div>

            <!-- Comment Box for Sprint Goal -->
            <div class="mt-6 print:break-inside-avoid">
                <label class="block text-sm font-semibold text-gray-700 mb-2">💬 Comments on Sprint Goal:</label>
                <textarea
                    id="comment-sprint-goal"
                    class="w-full px-4 py-3 border-2 border-gray-300 rounded-lg focus:border-blue-500 focus:ring-2 focus:ring-blue-200 resize-y print:border-0 print:p-0"
                    rows="3"
                    placeholder="Add your insights about sprint goal completion here..."
                ></textarea>
            </div>
        </div>

        <!-- All Issues Table -->
        <div class="bg-white rounded-xl shadow-lg p-6">
            <h2 class="text-2xl font-bold text-gray-800 mb-4">📋 All Sprint Issues ({metrics["total_issues"]})</h2>
            <div class="overflow-x-auto">
                <table id="issuesTable" class="min-w-full divide-y divide-gray-200">
                    <thead class="bg-gray-50">
                        <tr>{_issues_headers()}
                        </tr>
                    </thead>
                    <tbody class="bg-white divide-y divide-gray-200">
                        {issues_html}
                    </tbody>
                </table>
            </div>

            <!-- Comment Box for All Sprint Issues -->
            <div class="mt-6 print:break-inside-avoid">
                <label class="block text-sm font-semibold text-gray-700 mb-2">💬 General Comments & Summary:</label>
                <textarea
                    id="comment-summary"
                    class="w-full px-4 py-3 border-2 border-gray-300 rounded-lg focus:border-blue-500 focus:ring-2 focus:ring-blue-200 resize-y print:border-0 print:p-0"
                    rows="4"
                    placeholder="Add overall sprint summary, key takeaways, action items..."
                ></textarea>
            </div>
        </div>

        <script>
            const JIRA_BROWSE_BASE = '{browse_base}';

            // Store sort directions for each table
            const tableSortDirections = {{}};

            function sortTableById(tableId, columnIndex) {{
                const table = document.getElementById(tableId);
                const tbody = table.querySelector('tbody');
                const rows = Array.from(tbody.querySelectorAll('tr'));

                // Initialize sort directions for this table if not exists
                if (!tableSortDirections[tableId]) {{
                    const numColumns = table.querySelectorAll('thead th').length;
                    tableSortDirections[tableId] = Array(numColumns).fill(true);
                }}

                const isAscending = tableSortDirections[tableId][columnIndex];

                rows.sort((a, b) => {{
                    let aValue = a.cells[columnIndex].textContent.trim();
                    let bValue = b.cells[columnIndex].textContent.trim();

                    // Handle "—" (em dash) as special case - always sort to bottom
                    const aIsEmDash = aValue === '—';
                    const bIsEmDash = bValue === '—';
                    if (aIsEmDash && !bIsEmDash) return 1;
                    if (!aIsEmDash && bIsEmDash) return -1;
                    if (aIsEmDash && bIsEmDash) return 0;

                    // Try to parse as number with optional 'h' or 'd' suffix
                    const aNum = parseFloat(aValue.replace(/[hd]/g, ''));
                    const bNum = parseFloat(bValue.replace(/[hd]/g, ''));

                    if (!isNaN(aNum) && !isNaN(bNum)) {{
                        return isAscending ? aNum - bNum : bNum - aNum;
                    }}

                    // Special handling for Done/Not Done badges
                    if (aValue.includes('Done')) {{
                        const aIsDone = aValue.includes('✓ Done');
                        const bIsDone = bValue.includes('✓ Done');
                        if (aIsDone !== bIsDone) {{
                            return isAscending ? (aIsDone ? 1 : -1) : (bIsDone ? 1 : -1);
                        }}
                    }}

                    // Special handling for Labels (Goal / Placeholder vs -)
                    if (aValue.includes('Goal') || bValue.includes('Goal') ||
                        aValue.includes('Placeholder') || bValue.includes('Placeholder')) {{
                        const labelRank = (v) => {{
                            if (v.includes('Goal')) return 2;
                            if (v.includes('Placeholder')) return 1;
                            return 0;
                        }};
                        const aRank = labelRank(aValue);
                        const bRank = labelRank(bValue);
                        if (aRank !== bRank) {{
                            return isAscending ? aRank - bRank : bRank - aRank;
                        }}
                    }}

                    // Default string comparison
                    return isAscending
                        ? aValue.localeCompare(bValue)
                        : bValue.localeCompare(aValue);
                }});

                // Re-append sorted rows
                tbody.innerHTML = '';
                rows.forEach(row => tbody.appendChild(row));

                // Toggle sort direction
                tableSortDirections[tableId][columnIndex] = !isAscending;

                // Update sort icons
                table.querySelectorAll('.sort-icon').forEach(icon => {{
                    icon.classList.remove('active');
                    icon.textContent = '▲';
                }});
                const sortIcon = table.querySelectorAll('th')[columnIndex].querySelector('.sort-icon');
                sortIcon.classList.add('active');
                sortIcon.textContent = isAscending ? '▼' : '▲';
            }}

            // Backwards compatibility - keep sortTable for issuesTable
            function sortTable(columnIndex) {{
                sortTableById('issuesTable', columnIndex);
            }}

            // Helper function to convert HTML table to Markdown - remove emojis except ✅ ❌ ⚠️
            function tableToMarkdown(tableId, title) {{
                const table = document.getElementById(tableId);
                if (!table) return '';

                let md = '';

                // Get headers - remove ALL emojis from headers
                const headers = Array.from(table.querySelectorAll('thead th')).map(th => {{
                    let text = th.textContent.replace(/[▲▼]/g, '').trim();
                    text = text.replace(/[📊📏⏱️🚀🎯📋🐛📖✓💬🖨️🌐📄✅❌⚠️]/g, '').trim();
                    return text;
                }});

                // Build header row
                md += '| ' + headers.join(' | ') + ' |\\n';
                md += '|' + headers.map(() => ':---:').join('|') + '|\\n';

                // Get rows
                const rows = table.querySelectorAll('tbody tr');
                rows.forEach(row => {{
                    const cells = Array.from(row.querySelectorAll('td')).map((td, index) => {{
                        let text = td.textContent.trim();

                        // Handle links - show only the key
                        const link = td.querySelector('a');
                        if (link) {{
                            const key = link.textContent.trim();
                            return `[${{key}}](${{JIRA_BROWSE_BASE}}/${{key}})`;
                        }}

                        // Remove type emojis (bug, story, task icons)
                        text = text.replace(/🐛/g, '').replace(/📖/g, '').replace(/✓/g, '').trim();

                        // Normalize label badges for markdown
                        text = text.replace(/🎯 Goal/g, 'Goal').replace(/🎯/g, 'Goal');
                        text = text.replace(/📌 Placeholder/g, 'Placeholder').replace(/📌/g, 'Placeholder');

                        // Keep ✅ ❌ ⚠️ for status indicators
                        if (text.includes('Done') && !text.includes('✅') && !text.includes('❌')) {{
                            text = text.replace('Done', '✅');
                        }}
                        if (text.includes('Not Done') && !text.includes('❌')) {{
                            text = text.replace('Not Done', '❌');
                        }}

                        // Replace pipe characters that would break table
                        text = text.replace(/\\|/g, '\\\\|');

                        // Limit summary length for readability
                        if (headers[index] === 'Summary' && text.length > 60) {{
                            text = text.substring(0, 57) + '...';
                        }}

                        return text;
                    }});
                    md += '| ' + cells.join(' | ') + ' |\\n';
                }});

                md += '\\n';
                return md;
            }}

            // Export to Markdown with comments and all tables
            function exportToMarkdown() {{
                const comments = {{
                    'cycleTime': document.getElementById('comment-cycle-time')?.value || '',
                    'velocity': document.getElementById('comment-velocity')?.value || '',
                    'sprintGoal': document.getElementById('comment-sprint-goal')?.value || '',
                    'summary': document.getElementById('comment-summary')?.value || ''
                }};

                // Build markdown content - NO decorative emojis, keep ✅ ❌ ⚠️ only
                let markdown = `# Sprint Metrics Report\\n\\n`;
                markdown += `## {sprint_name}\\n\\n`;
                markdown += `> **Team:** {cfg.display_name}  \\n`;
                markdown += `> **Generated:** {metrics["report_date"]}  \\n`;
                markdown += `> **Total Issues:** {metrics["total_issues"]}\\n\\n`;

                markdown += `---\\n\\n`;

                // Breakdown Meter - no emoji
                markdown += `## Breakdown Meter\\n\\n`;
                markdown += `| Metric | Value |\\n`;
                markdown += `|:---|:---|\\n`;
                markdown += `| **Result** | **{m["breakdown_meter"]["value"]}h** |\\n`;
                markdown += `| **Target** | {targets.breakdown_label} |\\n`;
                markdown += `| **Status** | {"✅ **ON TARGET**" if m["breakdown_meter"]["status"] == "green" else "⚠️ **ABOVE TARGET**"} |\\n`;
                markdown += `| **Committed Tickets** | {m["breakdown_meter"]["committed"]} |\\n\\n`;

                markdown += `---\\n\\n`;

                // Cycle Time - no emoji
                markdown += `## Cycle Time\\n\\n`;
                markdown += `| Metric | Value |\\n`;
                markdown += `|:---|:---|\\n`;
                markdown += `| **Median Cycle Time** | **{m["cycle_time"]["value"]} days** |\\n`;
                markdown += `| **Target** | {targets.cycle_time_label} |\\n`;
                markdown += `| **Status** | {"✅ **ON TARGET**" if m["cycle_time"]["status"] == "green" else "⚠️ **ABOVE TARGET**"} |\\n`;
                markdown += `| **Qualifying Issues** | {m["cycle_time"]["qualifying"]} |\\n`;
                markdown += `| **Lead Time** (Created → Done) | {m["lead_time"]["value"]} days |\\n\\n`;

                // Cycle Time Details Table
                markdown += `### Cycle Time Details\\n\\n`;
                markdown += tableToMarkdown('cycleTimeTable', '');

                // Bug vs Task breakdown - no emojis
                markdown += `### Bug vs Task Breakdown\\n\\n`;
                markdown += `| Type | Median | Average | Count |\\n`;
                markdown += `|:---|:---:|:---:|:---:|\\n`;
                markdown += `| **Bugs** | {m["cycle_time"]["by_type"]["bugs"]["median"]}d | {m["cycle_time"]["by_type"]["bugs"]["average"]}d | {m["cycle_time"]["by_type"]["bugs"]["count"]} |\\n`;
                markdown += `| **Tasks/Stories** | {m["cycle_time"]["by_type"]["tasks"]["median"]}d | {m["cycle_time"]["by_type"]["tasks"]["average"]}d | {m["cycle_time"]["by_type"]["tasks"]["count"]} |\\n\\n`;

                if (comments.cycleTime) {{
                    markdown += `### Comments\\n\\n`;
                    markdown += `> ${{comments.cycleTime.split('\\n').join('  \\n> ')}}\\n\\n`;
                }}

                markdown += `---\\n\\n`;

                // Velocity - no emoji
                markdown += `## Velocity\\n\\n`;
                markdown += `| Metric | Value |\\n`;
                markdown += `|:---|:---|\\n`;
                markdown += `| **Completion Rate** | **{m["velocity"]["value"]}%** |\\n`;
                markdown += `| **Target** | {targets.velocity_label} |\\n`;
                markdown += `| **Status** | {"✅ **ON TARGET**" if m["velocity"]["status"] == "green" else "⚠️ **BELOW TARGET**"} |\\n`;
                markdown += `| **Committed** | {m["velocity"]["committed"]}h |\\n`;
                markdown += `| **Completed** | {m["velocity"]["completed"]}h |\\n`;
                markdown += `| **Not Completed** | {m["velocity"]["not_completed"]}h |\\n\\n`;

                // Incomplete Issues Table
                markdown += `### Committed Incomplete Issues\\n\\n`;
                markdown += tableToMarkdown('incompleteTable', '');

                if (comments.velocity) {{
                    markdown += `### Comments\\n\\n`;
                    markdown += `> ${{comments.velocity.split('\\n').join('  \\n> ')}}\\n\\n`;
                }}

                markdown += `---\\n\\n`;

                // Sprint Goal - no emoji
                markdown += `## Sprint Goal Completion\\n\\n`;
                markdown += `| Metric | Value |\\n`;
                markdown += `|:---|:---|\\n`;
                markdown += `| **Completion Rate** | **{m["sprint_goal"]["value"]}%** ({m["sprint_goal"]["done"]}/{m["sprint_goal"]["total"]}) |\\n`;
                markdown += `| **Target** | {targets.sprint_goal_label} |\\n`;
                markdown += `| **Status** | {"✅ **ON TARGET**" if m["sprint_goal"]["status"] == "green" else "⚠️ **BELOW TARGET**"} |\\n\\n`;

                // Sprint Goal Table
                markdown += `### Sprint Goal Issues\\n\\n`;
                markdown += tableToMarkdown('goalTable', '');

                if (comments.sprintGoal) {{
                    markdown += `### Comments\\n\\n`;
                    markdown += `> ${{comments.sprintGoal.split('\\n').join('  \\n> ')}}\\n\\n`;
                }}

                markdown += `---\\n\\n`;

                // All Sprint Issues - no emoji
                markdown += `## All Sprint Issues\\n\\n`;
                markdown += `**Total:** {metrics["total_issues"]} issues\\n\\n`;
                markdown += tableToMarkdown('issuesTable', '');

                // Summary
                if (comments.summary) {{
                    markdown += `---\\n\\n`;
                    markdown += `## Sprint Summary\\n\\n`;
                    markdown += `> ${{comments.summary.split('\\n').join('  \\n> ')}}\\n\\n`;
                }}

                markdown += `---\\n\\n`;
                markdown += `<sub>*Report exported on ${{new Date().toLocaleString()}}*</sub>\\n`;

                // Create download
                const blob = new Blob([markdown], {{ type: 'text/markdown' }});
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = 'sprint_metrics_{file_slug}.md';
                document.body.appendChild(a);
                a.click();
                document.body.removeChild(a);
                URL.revokeObjectURL(url);

                alert('✅ Markdown file downloaded successfully!\\n\\nAll tables and comments included.\\nReady to paste into Confluence or Jira.');
            }}

            // Export to clean HTML for Confluence (no decorative emojis, clean formatting)
            function exportToConfluenceHTML() {{
                const content = document.querySelector('.max-w-7xl').cloneNode(true);

                // Remove export buttons
                const buttons = content.querySelector('.print\\\\:hidden');
                if (buttons) buttons.remove();

                // Get comments and convert to plain divs
                content.querySelectorAll('textarea').forEach(textarea => {{
                    const value = textarea.value.trim();
                    if (value) {{
                        const div = document.createElement('div');
                        div.style.cssText = 'margin-top: 1rem; padding: 1rem; background-color: #fef3c7; border: 2px solid #fbbf24; border-radius: 0.5rem;';
                        div.innerHTML = '<strong>Comments:</strong><br>' + value.replace(/\\n/g, '<br>');
                        textarea.parentElement.replaceChild(div, textarea);
                    }} else {{
                        textarea.parentElement.remove();
                    }}
                }});

                // Remove ONLY decorative emojis, keep status indicators (✅ ❌ ⚠️)
                const removeEmojis = (node) => {{
                    if (node.nodeType === Node.TEXT_NODE) {{
                        node.textContent = node.textContent.replace(/[📊📏⏱️🚀🎯📋🐛📖✓💬🖨️🌐📄]/g, '');
                    }} else if (node.nodeType === Node.ELEMENT_NODE) {{
                        Array.from(node.childNodes).forEach(removeEmojis);
                    }}
                }};
                removeEmojis(content);

                // Keep the colourful styling by inlining it
                content.querySelectorAll('*').forEach(el => {{
                    if (el.classList && (el.classList.contains('bg-orange-100') ||
                        el.classList.contains('bg-green-100') ||
                        el.classList.contains('bg-purple-100') ||
                        el.classList.contains('bg-pink-100') ||
                        el.classList.contains('bg-cyan-100') ||
                        el.classList.contains('bg-yellow-100') ||
                        el.classList.contains('bg-blue-100'))) {{
                        let bgColor, textColor, borderColor;

                        if (el.classList.contains('bg-orange-100')) {{
                            bgColor = '#ffedd5'; textColor = '#9a3412'; borderColor = '#f97316';
                        }} else if (el.classList.contains('bg-green-100')) {{
                            bgColor = '#dcfce7'; textColor = '#166534'; borderColor = '#22c55e';
                        }} else if (el.classList.contains('bg-purple-100')) {{
                            bgColor = '#f3e8ff'; textColor = '#6b21a8'; borderColor = '#a855f7';
                        }} else if (el.classList.contains('bg-pink-100')) {{
                            bgColor = '#fce7f3'; textColor = '#9f1239'; borderColor = '#ec4899';
                        }} else if (el.classList.contains('bg-cyan-100')) {{
                            bgColor = '#cffafe'; textColor = '#155e75'; borderColor = '#06b6d4';
                        }} else if (el.classList.contains('bg-yellow-100')) {{
                            bgColor = '#fef3c7'; textColor = '#92400e'; borderColor = '#f59e0b';
                        }} else if (el.classList.contains('bg-blue-100')) {{
                            bgColor = '#dbeafe'; textColor = '#1e40af'; borderColor = '#3b82f6';
                        }}

                        el.style.cssText = `display: inline-block; padding: 4px 12px; border-radius: 9999px;
                                           background-color: ${{bgColor}}; color: ${{textColor}};
                                           border: 2px solid ${{borderColor}}; font-size: 12px; font-weight: 600;`;
                    }}

                    if (el.classList && el.classList.contains('border-green-500')) {{
                        el.style.cssText = 'background-color: white; padding: 1.5rem; margin-bottom: 2rem; border-radius: 0.75rem; box-shadow: 0 4px 6px rgba(0,0,0,0.1); border-left: 4px solid #22c55e;';
                    }}
                    if (el.classList && el.classList.contains('border-red-500')) {{
                        el.style.cssText = 'background-color: white; padding: 1.5rem; margin-bottom: 2rem; border-radius: 0.75rem; box-shadow: 0 4px 6px rgba(0,0,0,0.1); border-left: 4px solid #ef4444;';
                    }}
                    if (el.classList && el.classList.contains('border-yellow-500')) {{
                        el.style.cssText = 'background-color: white; padding: 1.5rem; margin-bottom: 2rem; border-radius: 0.75rem; box-shadow: 0 4px 6px rgba(0,0,0,0.1); border-left: 4px solid #f59e0b;';
                    }}
                    if (el.classList && el.classList.contains('border-blue-500')) {{
                        el.style.cssText = 'background-color: white; padding: 1.5rem; margin-bottom: 2rem; border-radius: 0.75rem; box-shadow: 0 4px 6px rgba(0,0,0,0.1); border-left: 4px solid #3b82f6;';
                    }}
                }});

                const htmlContent = content.innerHTML;
                const html = `<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Sprint Metrics Report - {_esc(sprint_name)}</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif;
            max-width: 1400px;
            margin: 0 auto;
            padding: 20px;
            background: linear-gradient(to bottom right, #eff6ff, #f0fdf4, #fef3c7);
            line-height: 1.6;
        }}

        h1 {{
            color: #1e3a8a;
            font-size: 2.5rem;
            margin-bottom: 0.5rem;
            font-weight: 700;
        }}

        h2 {{
            color: #1e40af;
            font-size: 1.75rem;
            margin-top: 3rem;
            margin-bottom: 1rem;
            border-bottom: 3px solid #3b82f6;
            padding-bottom: 0.75rem;
            font-weight: 600;
        }}

        h3 {{
            color: #374151;
            font-size: 1.25rem;
            margin-top: 2rem;
            margin-bottom: 1rem;
            font-weight: 600;
        }}

        table {{
            width: 100%;
            border-collapse: collapse;
            margin: 20px 0;
            background-color: white;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }}

        th {{
            background: linear-gradient(to bottom, #3b82f6, #2563eb);
            font-weight: bold;
            color: white;
            padding: 14px;
            text-align: center;
            border: 1px solid #2563eb;
            text-transform: uppercase;
            font-size: 11px;
            letter-spacing: 0.5px;
        }}

        td {{
            border: 1px solid #e5e7eb;
            padding: 12px;
            text-align: center;
        }}

        tr:nth-child(even) {{
            background: linear-gradient(to right, #f8fafc, #ffffff);
        }}

        tr:hover {{
            background: linear-gradient(to right, #dbeafe, #eff6ff) !important;
            transform: scale(1.01);
            transition: all 0.2s;
        }}

        a {{
            color: #2563eb;
            text-decoration: none;
            font-weight: 600;
        }}
        a:hover {{
            color: #1e40af;
            text-decoration: underline;
        }}

        .status-badge {{
            display: inline-block;
            padding: 6px 16px;
            border-radius: 20px;
            font-size: 12px;
            font-weight: 700;
            letter-spacing: 0.5px;
        }}

        .status-success, .bg-green-100 {{
            background-color: #d1fae5 !important;
            color: #065f46 !important;
            border: 2px solid #10b981 !important;
        }}

        .status-error, .bg-red-100 {{
            background-color: #fee2e2 !important;
            color: #991b1b !important;
            border: 2px solid #ef4444 !important;
        }}

        .status-warning, .bg-yellow-100 {{
            background-color: #fef3c7 !important;
            color: #92400e !important;
            border: 2px solid #f59e0b !important;
        }}

        .status-info, .bg-blue-100 {{
            background-color: #dbeafe !important;
            color: #1e40af !important;
            border: 2px solid #3b82f6 !important;
        }}

        .bg-orange-100 {{
            background-color: #ffedd5 !important;
            color: #9a3412 !important;
            border: 2px solid #f97316 !important;
            display: inline-block;
            padding: 4px 12px;
            border-radius: 9999px;
            font-size: 12px;
            font-weight: 600;
        }}

        .bg-purple-100 {{
            background-color: #f3e8ff !important;
            color: #6b21a8 !important;
            border: 2px solid #a855f7 !important;
            display: inline-block;
            padding: 4px 12px;
            border-radius: 9999px;
            font-size: 12px;
            font-weight: 600;
        }}

        .bg-pink-100 {{
            background-color: #fce7f3 !important;
            color: #9f1239 !important;
            border: 2px solid #ec4899 !important;
            display: inline-block;
            padding: 4px 12px;
            border-radius: 9999px;
            font-size: 12px;
            font-weight: 600;
        }}

        .bg-cyan-100 {{
            background-color: #cffafe !important;
            color: #155e75 !important;
            border: 2px solid #06b6d4 !important;
            display: inline-block;
            padding: 4px 12px;
            border-radius: 9999px;
            font-size: 12px;
            font-weight: 600;
        }}

        .border-green-500 {{
            border-left: 5px solid #22c55e !important;
            box-shadow: 0 4px 6px rgba(34, 197, 94, 0.2) !important;
        }}

        .border-red-500 {{
            border-left: 5px solid #ef4444 !important;
            box-shadow: 0 4px 6px rgba(239, 68, 68, 0.2) !important;
        }}

        .border-yellow-500 {{
            border-left: 5px solid #f59e0b !important;
            box-shadow: 0 4px 6px rgba(245, 158, 11, 0.2) !important;
        }}

        .border-blue-500 {{
            border-left: 5px solid #3b82f6 !important;
            box-shadow: 0 4px 6px rgba(59, 130, 246, 0.2) !important;
        }}

        .text-green, .text-green-700 {{ color: #16a34a !important; font-weight: 700; }}
        .text-red, .text-red-700 {{ color: #dc2626 !important; font-weight: 700; }}
        .text-yellow, .text-yellow-700 {{ color: #ca8a04 !important; font-weight: 700; }}
        .text-blue, .text-blue-700 {{ color: #2563eb !important; font-weight: 700; }}
        .text-gray {{ color: #6b7280; }}

        .metric-card {{
            background: white;
            border-radius: 12px;
            padding: 1.5rem;
            margin: 1rem 0;
            box-shadow: 0 4px 6px rgba(0,0,0,0.1);
        }}

        .card-green {{
            border-left: 5px solid #22c55e;
            background: linear-gradient(to right, #f0fdf4, #ffffff);
        }}

        .card-red {{
            border-left: 5px solid #ef4444;
            background: linear-gradient(to right, #fef2f2, #ffffff);
        }}

        .card-yellow {{
            border-left: 5px solid #f59e0b;
            background: linear-gradient(to right, #fefce8, #ffffff);
        }}

        .card-blue {{
            border-left: 5px solid #3b82f6;
            background: linear-gradient(to right, #eff6ff, #ffffff);
        }}

        .metric-value {{
            font-weight: 700;
            color: #0f172a;
            font-size: 1.2rem;
        }}

        .comments-box {{
            background: linear-gradient(135deg, #fef3c7 0%, #fef9c3 100%);
            border: 3px solid #f59e0b;
            border-radius: 8px;
            padding: 1.5rem;
            margin: 1.5rem 0;
            box-shadow: 0 4px 6px rgba(245, 158, 11, 0.2);
        }}

        .comments-box strong {{
            color: #92400e;
            font-size: 1.1rem;
            display: block;
            margin-bottom: 0.5rem;
        }}

        .section {{
            background: white;
            border-radius: 12px;
            padding: 2rem;
            margin: 2rem 0;
            box-shadow: 0 4px 6px rgba(0,0,0,0.08);
        }}

        .header {{
            background: linear-gradient(135deg, #2563eb 0%, #1e40af 100%);
            color: white;
            padding: 2.5rem;
            border-radius: 8px;
            margin-bottom: 2rem;
            box-shadow: 0 4px 12px rgba(37, 99, 235, 0.2);
        }}

        .header h1 {{
            color: white;
            margin: 0 0 0.5rem 0;
        }}

        .header p {{
            margin: 0.25rem 0;
            opacity: 0.95;
        }}

        hr {{
            border: none;
            border-top: 2px solid #e2e8f0;
            margin: 3rem 0;
        }}
    </style>
</head>
<body>
` + htmlContent + `
</body>
</html>`;

                // Create download
                const blob = new Blob([html], {{ type: 'text/html' }});
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = 'sprint_metrics_{file_slug}_confluence.html';
                document.body.appendChild(a);
                a.click();
                document.body.removeChild(a);
                URL.revokeObjectURL(url);

                alert('✅ Clean HTML file downloaded!\\n\\nNo decorative emojis, clean formatting.\\nReady to paste into Confluence as HTML.');
            }}
        </script>
    </div>
</body>
</html>'''
