from __future__ import annotations

from typing import Any, Dict, List, Optional

from .extract import ExtractionResult, FieldStats, Snapshot, parse_number
from .heal import suggest_html, suggest_json
from .models import FieldSpec, Issue, MonitorConfig

SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}


def compare(
    baseline: Snapshot,
    current: Snapshot,
    extraction: ExtractionResult,
    config: MonitorConfig,
) -> Dict[str, Any]:
    issues: List[Issue] = []
    t = config.thresholds
    if baseline.item_count > 0:
        if current.item_count == 0:
            issues.append(
                Issue(
                    code="ITEM_COUNT_ZERO",
                    severity="critical",
                    field="__items__",
                    message="No records were matched; the page or API response may be blocked, empty, or structurally changed.",
                    metrics={"baseline": baseline.item_count, "current": current.item_count},
                )
            )
        else:
            drop = (baseline.item_count - current.item_count) / baseline.item_count
            if drop >= t.count_drop_pct:
                issues.append(
                    Issue(
                        code="ITEM_COUNT_DROP",
                        severity="high" if drop >= 0.5 else "medium",
                        field="__items__",
                        message=f"Record count dropped {drop:.0%} from baseline.",
                        metrics={"baseline": baseline.item_count, "current": current.item_count},
                    )
                )

    specs = {spec.name: spec for spec in config.fields}
    for name, b in baseline.fields.items():
        c = current.fields.get(name)
        spec = specs.get(name)
        if c is None or spec is None:
            continue
        _compare_field(
            issues,
            name,
            spec,
            b,
            c,
            baseline,
            extraction,
            config,
        )

    max_rank = max((SEVERITY_RANK.get(i.severity, 0) for i in issues), default=0)
    if max_rank >= 4:
        status = "critical"
    elif max_rank >= 3:
        status = "high"
    elif max_rank >= 2:
        status = "warning"
    else:
        status = "healthy"
    return {
        "monitor": config.name,
        "status": status,
        "baseline_captured_at": baseline.captured_at,
        "checked_at": current.captured_at,
        "summary": {
            "issues": len(issues),
            "critical": sum(i.severity == "critical" for i in issues),
            "high": sum(i.severity == "high" for i in issues),
            "medium": sum(i.severity == "medium" for i in issues),
            "low": sum(i.severity == "low" for i in issues),
            "items_baseline": baseline.item_count,
            "items_current": current.item_count,
        },
        "issues": [i.to_dict() for i in issues],
        "field_health": {
            name: {
                "present": c.present,
                "total": c.total,
                "missing_rate": round(c.missing / max(1, c.total), 4),
                "types": c.types,
                "numeric_median": c.numeric_median,
                "samples": c.samples[:3],
            }
            for name, c in current.fields.items()
        },
    }


def _compare_field(
    issues: List[Issue],
    name: str,
    spec: FieldSpec,
    baseline: FieldStats,
    current: FieldStats,
    baseline_snapshot: Snapshot,
    extraction: ExtractionResult,
    config: MonitorConfig,
) -> None:
    t = config.thresholds
    b_total = max(1, baseline.total)
    c_total = max(1, current.total)
    b_missing_rate = baseline.missing / b_total
    c_missing_rate = current.missing / c_total
    missing_increase = c_missing_rate - b_missing_rate
    should_heal = False

    if baseline.present > 0 and current.present == 0:
        suggestions = _heal(
            config, spec, baseline, baseline_snapshot, extraction
        )
        issues.append(
            Issue(
                code="FIELD_MISSING",
                severity="critical",
                field=name,
                message=(
                    f"Field '{name}' disappeared from every record. "
                    "The configured selector/path no longer resolves."
                ),
                metrics={
                    "baseline_present": baseline.present,
                    "current_present": current.present,
                    "baseline_missing_rate": round(b_missing_rate, 4),
                    "current_missing_rate": 1.0,
                },
                suggestions=suggestions,
            )
        )
        should_heal = True
    elif baseline.present >= 2 and missing_increase >= t.missing_rate_increase:
        suggestions = _heal(
            config, spec, baseline, baseline_snapshot, extraction
        )
        issues.append(
            Issue(
                code="MISSING_RATE_INCREASE",
                severity="high" if missing_increase >= 0.3 else "medium",
                field=name,
                message=(
                    f"Missing rate for '{name}' rose from {b_missing_rate:.1%} "
                    f"to {c_missing_rate:.1%}."
                ),
                metrics={
                    "baseline": round(b_missing_rate, 4),
                    "current": round(c_missing_rate, 4),
                    "increase": round(missing_increase, 4),
                },
                suggestions=suggestions,
            )
        )
        should_heal = True

    b_empty_rate = baseline.empty / b_total
    c_empty_rate = current.empty / c_total
    if (
        baseline.present > 0
        and current.present > 0
        and c_empty_rate - b_empty_rate >= t.empty_rate_increase
    ):
        issues.append(
            Issue(
                code="EMPTY_VALUE_INCREASE",
                severity="high" if c_empty_rate - b_empty_rate >= 0.35 else "medium",
                field=name,
                message=(
                    f"Empty/placeholder values for '{name}' rose from "
                    f"{b_empty_rate:.1%} to {c_empty_rate:.1%}."
                ),
                metrics={
                    "baseline": round(b_empty_rate, 4),
                    "current": round(c_empty_rate, 4),
                },
            )
        )

    b_dom = _dominant_non_null_type(baseline.types)
    c_dom = _dominant_non_null_type(current.types)
    if baseline.present > 0 and current.present > 0 and b_dom and c_dom and b_dom != c_dom:
        suggestions = _heal(
            config, spec, baseline, baseline_snapshot, extraction
        )
        issues.append(
            Issue(
                code="TYPE_CHANGED",
                severity="high",
                field=name,
                message=(
                    f"Dominant value type for '{name}' changed from {b_dom} to {c_dom}. "
                    "Downstream parsing or aggregation may silently break."
                ),
                metrics={
                    "baseline_types": baseline.types,
                    "current_types": current.types,
                },
                suggestions=suggestions,
            )
        )
        should_heal = True

    if (
        baseline.numeric_count >= 3
        and baseline.numeric_median is not None
        and current.numeric_median is not None
        and current.numeric_count >= 2
    ):
        shift = abs(current.numeric_median - baseline.numeric_median) / max(
            abs(baseline.numeric_median), 1e-9
        )
        if shift >= t.median_shift_pct:
            issues.append(
                Issue(
                    code="NUMERIC_MEDIAN_SHIFT",
                    severity="high" if shift >= max(1.0, t.median_shift_pct * 3) else "medium",
                    field=name,
                    message=(
                        f"Median of '{name}' shifted {shift:.1%}, from "
                        f"{baseline.numeric_median:g} to {current.numeric_median:g}."
                    ),
                    metrics={
                        "baseline_median": baseline.numeric_median,
                        "current_median": current.numeric_median,
                        "shift_pct": round(shift, 4),
                        "baseline_range": [baseline.numeric_min, baseline.numeric_max],
                        "current_range": [current.numeric_min, current.numeric_max],
                    },
                )
            )

    if (
        baseline.numeric_count >= 5
        and baseline.numeric_min is not None
        and baseline.numeric_max is not None
    ):
        nums = [
            parse_number(raw)
            for raw in extraction.raw_values.get(name, [])
            if raw and raw.strip()
        ]
        nums = [n for n in nums if n is not None]
        if nums:
            span = baseline.numeric_max - baseline.numeric_min
            margin = max(span * 0.25, abs(baseline.numeric_max) * 0.1, 1.0)
            outside = sum(
                n < baseline.numeric_min - margin or n > baseline.numeric_max + margin
                for n in nums
            ) / len(nums)
            if outside >= t.out_of_range_ratio:
                issues.append(
                    Issue(
                        code="OUT_OF_BASELINE_RANGE",
                        severity="high" if outside >= 0.5 else "medium",
                        field=name,
                        message=(
                            f"{outside:.0%} of numeric values for '{name}' fall outside "
                            "the baseline range with tolerance."
                        ),
                        metrics={
                            "outside_ratio": round(outside, 4),
                            "baseline_range": [baseline.numeric_min, baseline.numeric_max],
                            "tolerance": margin,
                        },
                    )
                )

    if baseline.present >= 5 and baseline.unique >= 5 and current.present >= 3:
        b_unique_rate = baseline.unique / baseline.present
        c_unique_rate = current.unique / current.present
        if c_unique_rate <= 1 - t.unique_drop_pct and b_unique_rate - c_unique_rate >= 0.2:
            issues.append(
                Issue(
                    code="UNIQUENESS_COLLAPSE",
                    severity="high" if c_unique_rate < 0.25 else "medium",
                    field=name,
                    message=(
                        f"Unique-value rate for '{name}' fell from {b_unique_rate:.0%} "
                        f"to {c_unique_rate:.0%}; the scraper may be selecting the same node repeatedly."
                    ),
                    metrics={
                        "baseline_unique": baseline.unique,
                        "current_unique": current.unique,
                        "baseline_present": baseline.present,
                        "current_present": current.present,
                    },
                )
            )

    # If healing was needed but the first incident already attached suggestions,
    # avoid duplicating the same evidence on a second issue.
    if should_heal and issues:
        pass


def _dominant_non_null_type(types: Dict[str, int]) -> Optional[str]:
    filtered = {
        k: v for k, v in types.items() if k not in {"missing", "null"} and v > 0
    }
    if not filtered:
        return None
    return max(filtered.items(), key=lambda pair: pair[1])[0]


def _heal(
    config: MonitorConfig,
    spec: FieldSpec,
    baseline: FieldStats,
    baseline_snapshot: Snapshot,
    extraction: ExtractionResult,
) -> List[Dict[str, Any]]:
    try:
        if config.extraction_format == "json":
            return suggest_json(spec, baseline, extraction.json_data)
        return suggest_html(
            config,
            spec,
            baseline,
            baseline_snapshot.fingerprints.get(spec.name, []),
            extraction.html,
        )
    except Exception:
        # Repair suggestions are advisory. A healer failure must never hide the
        # underlying drift alert.
        return []

