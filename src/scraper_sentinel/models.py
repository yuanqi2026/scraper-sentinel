from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class FieldSpec:
    name: str
    selector: Optional[str] = None
    attr: str = "text"
    path: Optional[str] = None
    value_type: str = "auto"
    required: bool = True


@dataclass
class Thresholds:
    missing_rate_increase: float = 0.10
    empty_rate_increase: float = 0.15
    median_shift_pct: float = 0.25
    unique_drop_pct: float = 0.40
    out_of_range_ratio: float = 0.20
    count_drop_pct: float = 0.25


@dataclass
class MonitorConfig:
    name: str
    source_type: str
    extraction_format: str
    fields: List[FieldSpec]
    thresholds: Thresholds = field(default_factory=Thresholds)
    item_selector: Optional[str] = None
    url: Optional[str] = None
    path: Optional[str] = None
    command: Optional[List[str]] = None
    headers: Dict[str, str] = field(default_factory=dict)
    timeout: float = 20.0
    store_dir: str = ".sentinel"
    base_url: Optional[str] = None


@dataclass
class Fingerprint:
    tag: str
    attrs: Dict[str, str]
    classes: List[str]
    depth: int
    numeric_min: Optional[float] = None
    numeric_max: Optional[float] = None


@dataclass
class Issue:
    code: str
    severity: str
    field: str
    message: str
    metrics: Dict[str, Any] = field(default_factory=dict)
    suggestions: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "field": self.field,
            "message": self.message,
            "metrics": self.metrics,
            "suggestions": self.suggestions,
        }

