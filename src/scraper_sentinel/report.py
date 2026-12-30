from __future__ import annotations

import json
from typing import Any, Dict


SEVERITY_LABEL = {
    "critical": "CRITICAL",
    "high": "HIGH",
    "medium": "MEDIUM",
    "low": "LOW",
}


def render_markdown(report: Dict[str, Any]) -> str:
    s = report["summary"]
    status = report["status"].upper()
    lines = [
        f"# ScraperSentinel report: {report['monitor']}",
        "",
        f"**Status:** `{status}` · **Issues:** {s['issues']} "
        f"(critical {s['critical']}, high {s['high']}, medium {s['medium']}, low {s['low']})",
        "",
        f"- Baseline captured: `{report['baseline_captured_at']}`",
        f"- Checked at: `{report['checked_at']}`",
        f"- Records: {s['items_baseline']} → {s['items_current']}",
        "",
    ]
    issues = report.get("issues") or []
    if not issues:
        lines += [
            "## Result",
            "",
            "No silent drift detected. Record count, field presence, value types, numeric ranges and uniqueness remain within the configured thresholds.",
            "",
            "## Field health",
            "",
            "| Field | Present | Missing rate | Types | Median | Samples |",
            "|---|---:|---:|---|---:|---|",
        ]
        for name, health in report.get("field_health", {}).items():
            samples = " · ".join(_escape(x)[:48] for x in health.get("samples", [])[:2])
            lines.append(
                f"| `{name}` | {health['present']}/{health['total']} | "
                f"{health['missing_rate']:.1%} | {_format_types(health['types'])} | "
                f"{health['numeric_median'] if health['numeric_median'] is not None else '—'} | "
                f"{samples} |"
            )
        lines.append("")
        return "\n".join(lines)

    lines += [
        "## Incidents",
        "",
        "| Severity | Field | Code | Finding |",
        "|---|---|---|---|",
    ]
    for issue in issues:
        lines.append(
            f"| **{SEVERITY_LABEL.get(issue['severity'], issue['severity'])}** | "
            f"`{issue['field']}` | `{issue['code']}` | {_escape(issue['message'])} |"
        )
    lines.append("")
    for issue in issues:
        lines += [
            f"### {SEVERITY_LABEL.get(issue['severity'], issue['severity'])} · `{issue['field']}` · {issue['code']}",
            "",
            issue["message"],
            "",
        ]
        if issue.get("metrics"):
            lines += ["**Evidence**", "", "```json", json.dumps(issue["metrics"], indent=2), "```", ""]
        suggestions = issue.get("suggestions") or []
        if suggestions:
            lines += ["**Suggested repair candidates** — review before applying.", ""]
            for idx, suggestion in enumerate(suggestions, 1):
                target = suggestion.get("selector") or suggestion.get("path") or "?"
                lines.append(
                    f"{idx}. `{target}` — confidence **{suggestion.get('confidence', 0):.0%}**"
                )
                if suggestion.get("reason"):
                    lines.append(f"   - Why: {suggestion['reason']}")
                if suggestion.get("sample_values"):
                    lines.append(
                        "   - Current sample: "
                        + ", ".join(f"`{_escape(x)}`" for x in suggestion["sample_values"][:3])
                    )
            lines.append("")
    lines += [
        "---",
        "",
        "Repair candidates are advisory. Validate a patch against saved fixtures, then run `sentinel accept` to adopt an intentional change as the new baseline.",
        "",
    ]
    return "\n".join(lines)


def _format_types(types: Dict[str, int]) -> str:
    return ", ".join(f"{name}:{count}" for name, count in sorted(types.items()))


def _escape(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")

