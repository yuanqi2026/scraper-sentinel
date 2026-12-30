from __future__ import annotations

import hashlib
import json
import math
import re
import statistics
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from .models import FieldSpec, Fingerprint, MonitorConfig

NUMBER_RE = re.compile(r"^[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$")
DATETIME_HINTS = (
    "%Y-%m-%d",
    "%Y-%m-%dT%H:%M:%S",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
)
EMPTY_VALUES = {"", "n/a", "na", "null", "none", "-", "—", "not available"}


@dataclass
class FieldStats:
    total: int = 0
    present: int = 0
    missing: int = 0
    empty: int = 0
    types: Dict[str, int] = field(default_factory=dict)
    unique: int = 0
    numeric_count: int = 0
    numeric_min: Optional[float] = None
    numeric_max: Optional[float] = None
    numeric_mean: Optional[float] = None
    numeric_median: Optional[float] = None
    samples: List[str] = field(default_factory=list)


@dataclass
class Snapshot:
    monitor: str
    captured_at: str
    source_hash: str
    content_length: int
    item_count: int
    fields: Dict[str, FieldStats]
    fingerprints: Dict[str, List[Fingerprint]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        result = asdict(self)
        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Snapshot":
        fields = {
            name: FieldStats(**stats) for name, stats in data.get("fields", {}).items()
        }
        fingerprints: Dict[str, List[Fingerprint]] = {}
        for name, rows in data.get("fingerprints", {}).items():
            fingerprints[name] = [Fingerprint(**row) for row in rows]
        return cls(
            monitor=data["monitor"],
            captured_at=data["captured_at"],
            source_hash=data["source_hash"],
            content_length=int(data.get("content_length") or 0),
            item_count=int(data.get("item_count") or 0),
            fields=fields,
            fingerprints=fingerprints,
        )


@dataclass
class ExtractionResult:
    snapshot: Snapshot
    raw_values: Dict[str, List[str]]
    json_data: Any = None
    html: str = ""


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def infer_type(value: str, declared: str = "auto") -> str:
    value = value.strip()
    if value.lower() in EMPTY_VALUES:
        return "null"
    if declared and declared != "auto":
        if declared == "number":
            return "number" if parse_number(value) is not None else "string"
        if declared == "datetime":
            return "datetime" if parse_datetime(value) else "string"
        if declared == "url":
            return "url" if value.startswith(("http://", "https://", "/")) else "string"
        return declared
    if NUMBER_RE.match(value) and parse_number(value) is not None:
        return "number"
    if value.startswith(("http://", "https://")):
        return "url"
    if parse_datetime(value):
        return "datetime"
    return "string"


def parse_number(value: str) -> Optional[float]:
    text = value.strip()
    # Strip one leading/trailing currency symbol or common percent sign.
    text = re.sub(r"^[¥￥$€£₹]\s*", "", text)
    text = re.sub(r"\s*(?:USD|CNY|RMB|EUR|GBP|INR|AUD|CAD|JPY)$", "", text, flags=re.I)
    if text.endswith("%"):
        text = text[:-1]
    if not NUMBER_RE.match(text):
        return None
    try:
        number = float(text.replace(",", ""))
        return number if math.isfinite(number) else None
    except ValueError:
        return None


def parse_datetime(value: str) -> bool:
    text = value.strip()
    if len(text) < 8 or len(text) > 40:
        return False
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        datetime.fromisoformat(text)
        return True
    except ValueError:
        pass
    for fmt in DATETIME_HINTS:
        try:
            datetime.strptime(text, fmt)
            return True
        except ValueError:
            continue
    return False


def extract(config: MonitorConfig, text: str, final_url: Optional[str] = None) -> ExtractionResult:
    if config.extraction_format == "json":
        return _extract_json(config, text)
    return _extract_html(config, text, final_url)


def _extract_json(config: MonitorConfig, text: str) -> ExtractionResult:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        # Treat malformed JSON as a structurally empty capture. The detector
        # reports the resulting field loss as a critical incident.
        data = {}
    raw_values: Dict[str, List[str]] = {}
    snapshots_fields: Dict[str, FieldStats] = {}
    fingerprints: Dict[str, List[Fingerprint]] = {}
    item_count = 0
    for spec in config.fields:
        values, total = extract_json_path(data, spec.path or "")
        item_count = max(item_count, total)
        raws = ["" if v is None else str(v) for v in values]
        raw_values[spec.name] = raws
        stats, fingerprints[spec.name] = _stats_and_fingerprints(
            raws, spec, config.extraction_format, total
        )
        snapshots_fields[spec.name] = stats
    if item_count == 0:
        item_count = _json_item_count(data, config.fields)
    digest = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
    snapshot = Snapshot(
        monitor=config.name,
        captured_at=utc_now(),
        source_hash=digest,
        content_length=len(text.encode("utf-8")),
        item_count=item_count,
        fields=snapshots_fields,
        fingerprints=fingerprints,
    )
    return ExtractionResult(snapshot=snapshot, raw_values=raw_values, json_data=data)


def _extract_html(
    config: MonitorConfig, text: str, final_url: Optional[str] = None
) -> ExtractionResult:
    soup = BeautifulSoup(text, "html.parser")
    items: List[Tag] = []
    scope: List[Any] = []
    if config.item_selector:
        items = [node for node in soup.select(config.item_selector) if isinstance(node, Tag)]
        scope = items
    else:
        scope = [soup]
    raw_values: Dict[str, List[str]] = {}
    snapshots_fields: Dict[str, FieldStats] = {}
    fingerprints: Dict[str, List[Fingerprint]] = {}
    for spec in config.fields:
        values: List[str] = []
        nodes: List[Tag] = []
        for root in scope:
            try:
                found = root.select(spec.selector or "")
            except Exception:
                found = []
            if found:
                node = found[0]
                if isinstance(node, Tag):
                    nodes.append(node)
                    values.append(_html_value(node, spec, config.base_url or final_url))
            else:
                values.append("")
        raw_values[spec.name] = values
        stats, fingerprints[spec.name] = _stats_and_fingerprints(
            values, spec, "html", len(scope)
        )
        if nodes:
            base_fp = fingerprints[spec.name]
            # Keep fingerprints aligned with observed numeric range and unique selectors.
            for node in nodes[:8]:
                fp = _node_fingerprint(node)
                fp.numeric_min = stats.numeric_min
                fp.numeric_max = stats.numeric_max
                if fp not in base_fp[:8]:
                    base_fp.append(fp)
            fingerprints[spec.name] = _dedupe_fp(base_fp)[:12]
        snapshots_fields[spec.name] = stats
    digest = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
    snapshot = Snapshot(
        monitor=config.name,
        captured_at=utc_now(),
        source_hash=digest,
        content_length=len(text.encode("utf-8")),
        item_count=len(scope),
        fields=snapshots_fields,
        fingerprints=fingerprints,
    )
    return ExtractionResult(
        snapshot=snapshot, raw_values=raw_values, html=text
    )


def _html_value(node: Tag, spec: FieldSpec, base_url: Optional[str]) -> str:
    if spec.attr.lower() in {"text", "innertext"}:
        return " ".join(node.get_text(" ", strip=True).split())
    value = node.get(spec.attr)
    if value is None:
        return ""
    if isinstance(value, list):
        value = " ".join(value)
    value = str(value).strip()
    if spec.value_type == "url" or spec.attr.lower() in {"href", "src"}:
        if base_url and value and not value.startswith(("http://", "https://", "data:", "mailto:")):
            value = urljoin(base_url, value)
    return value


def _stats_and_fingerprints(
    raw_values: List[str], spec: FieldSpec, fmt: str, total: int
) -> Tuple[FieldStats, List[Fingerprint]]:
    present = 0
    empty = 0
    types: Counter[str] = Counter()
    normalized: List[Any] = []
    samples: List[str] = []
    numeric_values: List[float] = []
    for raw in raw_values:
        text = raw.strip()
        if not text:
            empty += 1
            types["missing"] += 1
            normalized.append(None)
            continue
        present += 1
        if text.lower() in EMPTY_VALUES:
            empty += 1
        vtype = infer_type(text, spec.value_type)
        types[vtype] += 1
        normalized.append(text)
        if vtype == "number":
            number = parse_number(text)
            if number is not None:
                numeric_values.append(number)
        if len(samples) < 5 and text not in samples:
            samples.append(text[:240])
    unique = len(set(v for v in normalized if v is not None))
    stats = FieldStats(
        total=total,
        present=present,
        missing=max(0, total - present),
        empty=empty,
        types=dict(types),
        unique=unique,
        numeric_count=len(numeric_values),
        numeric_min=min(numeric_values) if numeric_values else None,
        numeric_max=max(numeric_values) if numeric_values else None,
        numeric_mean=round(statistics.mean(numeric_values), 6) if numeric_values else None,
        numeric_median=round(statistics.median(numeric_values), 6) if numeric_values else None,
        samples=samples,
    )
    fps: List[Fingerprint] = []
    if fmt == "json":
        leaf = (spec.path or "").split(".")[-1].replace("[]", "")
        fps.append(
            Fingerprint(
                tag="json",
                attrs={"leaf": leaf},
                classes=[],
                depth=len((spec.path or "").split(".")),
                numeric_min=stats.numeric_min,
                numeric_max=stats.numeric_max,
            )
        )
    return stats, fps


def _node_fingerprint(node: Tag) -> Fingerprint:
    attrs: Dict[str, str] = {}
    for key in ("id", "name", "itemprop", "data-testid", "role", "aria-label", "type"):
        value = node.get(key)
        if value and len(str(value)) <= 80:
            attrs[key] = str(value)
    classes = [c for c in (node.get("class") or []) if c and len(c) <= 80][:8]
    depth = 0
    parent = node.parent
    while isinstance(parent, Tag) and parent.name not in {"[document]", "html"}:
        depth += 1
        parent = parent.parent
    return Fingerprint(tag=node.name or "", attrs=attrs, classes=classes, depth=depth)


def _dedupe_fp(items: List[Fingerprint]) -> List[Fingerprint]:
    seen = set()
    result = []
    for fp in items:
        key = (
            fp.tag,
            tuple(sorted(fp.attrs.items())),
            tuple(fp.classes),
            fp.depth,
            fp.numeric_min,
            fp.numeric_max,
        )
        if key not in seen:
            seen.add(key)
            result.append(fp)
    return result


def tokenize_path(path: str) -> List[str]:
    return [part for part in path.split(".") if part]


def extract_json_path(data: Any, path: str) -> Tuple[List[Any], int]:
    """Extract values from a dotted path. A segment ending in [] expands a list.

    Returns (values, total_slots). total_slots counts expanded records, including
    records where the requested leaf is missing.
    """
    segments = tokenize_path(path)
    states: List[Any] = [data]
    expanded = False
    for index, segment in enumerate(segments):
        is_list = segment.endswith("[]")
        key = segment[:-2] if is_list else segment
        next_states: List[Any] = []
        missing_slots = 0
        for state in states:
            if not isinstance(state, dict):
                missing_slots += 1
                continue
            value = state.get(key)
            if is_list:
                if isinstance(value, list):
                    next_states.extend(value)
                    expanded = True
                elif value is None:
                    missing_slots += 1
                else:
                    next_states.append(value)
            else:
                if isinstance(value, dict) and index < len(segments) - 1:
                    next_states.append(value)
                elif key in state:
                    next_states.append(value)
                else:
                    next_states.append(_MISSING)
        if is_list and not next_states:
            return [], missing_slots or 1
        states = next_states
        if not states:
            return [], 1
    values = []
    missing = 0
    for state in states:
        if state is _MISSING:
            missing += 1
        else:
            values.append(state)
    total = len(states)
    if expanded and total == 0:
        total = 1
    return values, total


_MISSING = object()


def _json_item_count(data: Any, fields: List[FieldSpec]) -> int:
    # Fall back to the largest expanded list found in configured base paths.
    candidates: List[int] = []
    for spec in fields:
        segs = tokenize_path(spec.path or "")
        states = [data]
        for seg in segs:
            is_list = seg.endswith("[]")
            key = seg[:-2] if is_list else seg
            next_states = []
            for state in states:
                if not isinstance(state, dict):
                    continue
                val = state.get(key)
                if is_list and isinstance(val, list):
                    next_states.extend(val)
                elif key in state:
                    next_states.append(val)
            states = next_states
            if is_list:
                candidates.append(len(states))
            if not states:
                break
    return max(candidates) if candidates else 0


def flatten_json_leaves(data: Any) -> List[Tuple[str, str, str]]:
    """Return (path, value, inferred_type) for every scalar leaf.

    Array items share one normalized path segment ending in [].
    """
    leaves: List[Tuple[str, str, str]] = []

    def walk(value: Any, path: str) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                safe = str(key)
                walk(child, f"{path}.{safe}" if path else safe)
        elif isinstance(value, list):
            list_path = (path + "[]") if path else "[]"
            for child in value:
                walk(child, list_path)
        else:
            text = "" if value is None else str(value)
            leaves.append((path, text, infer_type(text)))

    walk(data, "")
    return leaves
