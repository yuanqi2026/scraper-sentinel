from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from .extract import (
    EMPTY_VALUES,
    FieldStats,
    Fingerprint,
    _html_value,
    _node_fingerprint,
    flatten_json_leaves,
    infer_type,
    parse_number,
)
from .models import FieldSpec, MonitorConfig

SKIP_TAGS = {"script", "style", "noscript", "template", "meta", "link", "head"}


def suggest_html(
    config: MonitorConfig,
    spec: FieldSpec,
    baseline: FieldStats,
    fingerprints: List[Fingerprint],
    html: str,
    limit: int = 3,
) -> List[Dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    fps = [fp for fp in fingerprints if fp.tag != "json"]
    if not fps:
        return []
    # Use the most common tag as the anchor, while still scoring against all
    # previously observed fingerprints.
    all_nodes = [
        n
        for n in soup.find_all(True)
        if isinstance(n, Tag) and n.name not in SKIP_TAGS
    ]
    if len(all_nodes) > 15000:
        all_nodes = all_nodes[:15000]
    ranked: List[Tuple[float, str, Tag, str]] = []
    covers: Dict[str, int] = {}
    roots: List[Tag] = []
    if config.item_selector:
        try:
            roots = [n for n in soup.select(config.item_selector) if isinstance(n, Tag)]
        except Exception:
            roots = []
    for node in all_nodes:
        score, reasons = _score_node(node, spec, baseline, fps)
        if score < 0.38:
            continue
        raw = _html_value(node, spec, config.base_url or config.url)
        if not raw or raw.lower() in EMPTY_VALUES:
            continue
        path = None
        if roots:
            owner = next((root for root in roots if node is root or root in node.parents), None)
            if owner is not None and node is not owner:
                path = _relative_css_path(owner, node)
        if not path:
            path = _unique_css_path(soup, node)
        if not path or path == spec.selector:
            continue
        reason = "; ".join(reasons[:3]) or "structural similarity to baseline field"
        ranked.append((min(0.98, score), path, node, reason))
        covers[path] = covers.get(path, 0) + 1
    ranked.sort(key=lambda row: (-row[0], len(row[1])))
    result: List[Dict[str, Any]] = []
    seen_paths = set()
    for score, path, _node, reason in ranked:
        if path in seen_paths:
            continue
        seen_paths.add(path)
        coverage = covers.get(path, 1)
        # A candidate that resolves on several records is far more useful than
        # a one-off absolute path to a single DOM node.
        boosted = min(0.99, score + min(0.12, max(0, coverage - 1) * 0.04))
        result.append(
            {
                "kind": "css",
                "selector": path,
                "attr": spec.attr,
                "confidence": round(boosted, 3),
                "matches": coverage,
                "reason": reason + (f"; resolves {coverage} current records" if coverage > 1 else ""),
            }
        )
        if len(result) >= limit:
            break
    return result


def suggest_json(
    spec: FieldSpec, baseline: FieldStats, data: Any, limit: int = 3
) -> List[Dict[str, Any]]:
    leaves = flatten_json_leaves(data)
    if not leaves:
        return []
    target_path = spec.path or ""
    target_leaf = _leaf_name(target_path)
    target_norm = _norm_identifier(target_leaf)
    by_path: Dict[str, List[Tuple[str, str]]] = {}
    for path, value, typ in leaves:
        by_path.setdefault(path, []).append((value, typ))
    ranked: List[Tuple[float, str, str]] = []
    for path, samples in by_path.items():
        if path == target_path or "[]" in path.split(".")[-1] and target_path.endswith("[]"):
            if path == target_path:
                continue
        leaf = _leaf_name(path)
        norm = _norm_identifier(leaf)
        if not norm or not target_norm:
            continue
        similarity = SequenceMatcher(None, target_norm, norm).ratio()
        if target_norm in norm or norm in target_norm:
            similarity = max(similarity, 0.82)
        score = similarity * 0.62
        reasons: List[str] = []
        if norm == target_norm:
            score += 0.18
            reasons.append(f"same normalized key name '{norm}'")
        elif similarity >= 0.5:
            reasons.append(f"similar key name ({round(similarity, 2)})")
        elif spec.value_type == "number":
            # A renamed numeric field may have a weak name signal. Require
            # strong value compatibility before showing it.
            pass
        values = [v for v, _ in samples if v != ""]
        types = {infer_type(v, spec.value_type) for v in values}
        if values and _type_compatible(baseline, values, spec):
            score += 0.28
            reasons.append("value shape matches baseline field")
        if values and baseline.numeric_count:
            nums = [parse_number(v) for v in values]
            nums = [n for n in nums if n is not None]
            if nums and baseline.numeric_min is not None and baseline.numeric_max is not None:
                span = max(baseline.numeric_max - baseline.numeric_min, 1.0)
                margin = span * 0.5 + max(1.0, abs(baseline.numeric_max) * 0.1)
                in_range = sum(
                    baseline.numeric_min - margin <= n <= baseline.numeric_max + margin
                    for n in nums
                ) / len(nums)
                score += 0.12 * in_range
                if in_range >= 0.8:
                    reasons.append("numeric range overlaps baseline")
        # Similar suffix depth is common when an API wraps a response.
        if len(path.split(".")) == len(target_path.split(".")):
            score += 0.04
        if score >= 0.48:
            ranked.append((min(0.97, score), path, "; ".join(reasons)))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    result = []
    seen = set()
    for score, path, reason in ranked:
        if path in seen:
            continue
        seen.add(path)
        sample_values = [v for v, _ in by_path[path] if v != ""][:3]
        result.append(
            {
                "kind": "jsonpath",
                "path": path,
                "confidence": round(score, 3),
                "sample_values": sample_values,
                "reason": reason or "similar field path",
            }
        )
        if len(result) >= limit:
            break
    return result


def _score_node(
    node: Tag,
    spec: FieldSpec,
    baseline: FieldStats,
    fps: List[Fingerprint],
) -> Tuple[float, List[str]]:
    fp = _node_fingerprint(node)
    best = 0.0
    best_reason: List[str] = []
    for ref in fps:
        if not ref.tag:
            continue
        score = 0.0
        reasons: List[str] = []
        if fp.tag == ref.tag:
            score += 0.28
            reasons.append(f"same tag <{ref.tag}>")
        elif {fp.tag, ref.tag} & {"span", "div", "p", "a"}:
            score += 0.06

        # Stable attributes are high-signal anchors.
        ref_attrs = ref.attrs or {}
        if ref_attrs:
            matches = sum(
                1
                for key, value in ref_attrs.items()
                if fp.attrs.get(key) == value
            )
            if matches:
                score += 0.35 * min(1.0, matches / max(1, len(ref_attrs)))
                reasons.append(f"matches {matches} stable attribute(s)")

        ref_classes = _stable_classes(ref.classes)
        cand_classes = _stable_classes(fp.classes)
        if ref_classes and cand_classes:
            inter = len(ref_classes & cand_classes)
            union = len(ref_classes | cand_classes)
            jaccard = inter / max(1, union)
            if jaccard:
                score += 0.27 * jaccard
                reasons.append(f"{inter}/{len(ref_classes)} baseline class token(s) preserved")
            elif cand_classes and not any(_looks_dynamic(c) for c in cand_classes):
                score -= 0.04
        elif not ref_classes and not ref_attrs:
            # Structural selectors still carry depth information.
            score += 0.05

        depth_gap = abs(fp.depth - ref.depth)
        score += max(0.0, 0.12 - depth_gap * 0.025)
        if depth_gap <= 1 and (ref_classes or ref_attrs):
            reasons.append("similar DOM depth")

        raw = _html_value(node, spec, None)
        if raw.strip() and raw.lower() not in EMPTY_VALUES:
            inferred = infer_type(raw, spec.value_type)
            if spec.value_type not in {"auto", "string"} and inferred != "string":
                score += 0.20
            if spec.value_type == "auto":
                dom_types = {
                    k for k, v in baseline.types.items() if v > 0 and k not in {"missing", "null"}
                }
                if inferred in dom_types:
                    score += 0.12
            if baseline.numeric_count and inferred == "number":
                number = parse_number(raw)
                if number is not None and baseline.numeric_min is not None and baseline.numeric_max is not None:
                    margin = max(
                        1.0,
                        (baseline.numeric_max - baseline.numeric_min) * 0.5,
                        abs(baseline.numeric_max) * 0.2,
                    )
                    if baseline.numeric_min - margin <= number <= baseline.numeric_max + margin:
                        score += 0.10
                        reasons.append("value fits baseline numeric range")
            if len(raw) > 500:
                score -= 0.15
        semantic = _semantic_tokens(spec.name) | _semantic_tokens(spec.selector or "")
        cand_tokens = (
            _semantic_tokens(" ".join(fp.attrs.values()))
            | _semantic_tokens(" ".join(fp.classes))
        )
        overlap = semantic & cand_tokens
        if overlap:
            score += min(0.16, 0.08 * len(overlap))
            reasons.append("semantic token match: " + ", ".join(sorted(overlap)[:3]))
        if score > best:
            best = score
            best_reason = reasons
    return best, best_reason


def _type_compatible(baseline: FieldStats, values: List[str], spec: FieldSpec) -> bool:
    dominant = _dominant_type(baseline.types)
    if dominant in {"missing", "null", None}:
        return bool(values)
    inferred = {infer_type(v, spec.value_type) for v in values[:20]}
    return dominant in inferred


def _dominant_type(types: Dict[str, int]) -> Optional[str]:
    if not types:
        return None
    return max(types.items(), key=lambda pair: pair[1])[0]


def _stable_classes(classes: List[str]) -> set:
    result = set()
    for item in classes or []:
        for token in re.split(r"[\s]+", item):
            if (
                token
                and 2 <= len(token) <= 40
                and not _looks_dynamic(token)
                and re.search(r"[A-Za-z]", token)
            ):
                result.add(token.lower())
    return result


def _looks_dynamic(token: str) -> bool:
    # CSS modules and utility hashes commonly contain 5+ digits or a long
    # mixed alphanumeric suffix. Keep readable semantic tokens.
    digits = sum(ch.isdigit() for ch in token)
    if digits >= 4:
        return True
    if len(token) > 18 and re.search(r"[a-f0-9]{8,}", token.lower()):
        return True
    return False


def _semantic_tokens(text: str) -> set:
    split = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    tokens = re.findall(r"[A-Za-z]{3,}", split.lower())
    stop = {"div", "span", "text", "item", "card", "class", "href", "content"}
    return {t for t in tokens if t not in stop}


def _unique_css_path(soup: BeautifulSoup, node: Tag) -> Optional[str]:
    node_id = node.get("id")
    if isinstance(node_id, str) and re.match(r"^[A-Za-z][A-Za-z0-9_-]*$", node_id):
        selector = f"#{node_id}"
        try:
            if len(soup.select(selector)) == 1:
                return selector
        except Exception:
            pass
    parts: List[str] = []
    current: Optional[Tag] = node
    while isinstance(current, Tag) and current.name not in {"html", "[document]"}:
        part = current.name or ""
        stable = sorted(_stable_classes(current.get("class") or []))[:2]
        if stable:
            part += "." + ".".join(stable)
        for attr in ("itemprop", "name", "data-testid"):
            value = current.get(attr)
            if isinstance(value, str) and re.match(r"^[A-Za-z0-9_-]+$", value):
                part += f'[{attr}="{value}"]'
                break
        parent = current.parent
        if isinstance(parent, Tag):
            siblings = [
                child
                for child in parent.find_all(current.name, recursive=False)
                if isinstance(child, Tag)
            ]
            if len(siblings) > 1:
                try:
                    part += f":nth-of-type({siblings.index(current) + 1})"
                except ValueError:
                    pass
        parts.append(part)
        candidate = " > ".join(reversed(parts))
        try:
            matches = soup.select(candidate)
            if len(matches) == 1 and matches[0] is current:
                return candidate
        except Exception:
            continue
        current = parent if isinstance(parent, Tag) else None
    candidate = " > ".join(reversed(parts))
    try:
        return candidate if soup.select(candidate) else None
    except Exception:
        return None


def _relative_css_path(root: Tag, node: Tag) -> Optional[str]:
    """Build a selector relative to one repeating item root."""
    parts: List[str] = []
    current: Optional[Tag] = node
    while isinstance(current, Tag) and current is not root:
        part = current.name or ""
        stable = sorted(_stable_classes(current.get("class") or []))[:2]
        if stable:
            part += "." + ".".join(stable)
        for attr in ("itemprop", "name", "data-testid"):
            value = current.get(attr)
            if isinstance(value, str) and re.match(r"^[A-Za-z0-9_-]+$", value):
                part += f'[{attr}="{value}"]'
                break
        parent = current.parent
        if isinstance(parent, Tag) and current is not node:
            siblings = [
                child
                for child in parent.find_all(current.name, recursive=False)
                if isinstance(child, Tag)
            ]
            if len(siblings) > 1:
                try:
                    part += f":nth-of-type({siblings.index(current) + 1})"
                except ValueError:
                    pass
        parts.append(part)
        if parent is root:
            break
        current = parent if isinstance(parent, Tag) else None
    if not parts:
        return None
    return " > ".join(reversed(parts))


def _leaf_name(path: str) -> str:
    return re.sub(r"\[\]$", "", path.split(".")[-1]) if path else ""


def _norm_identifier(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())
