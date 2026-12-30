from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

import yaml

from .models import FieldSpec, MonitorConfig, Thresholds


class ConfigError(ValueError):
    pass


def load_config(path: str) -> MonitorConfig:
    config_path = Path(path)
    if not config_path.exists():
        raise ConfigError(f"Config file not found: {config_path}")
    try:
        raw: Dict[str, Any] = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"Invalid YAML: {exc}") from exc

    monitor = raw.get("monitor", raw)
    name = str(monitor.get("name") or "").strip()
    if not name:
        raise ConfigError("monitor.name is required")

    source = monitor.get("source") or {}
    if not isinstance(source, dict):
        raise ConfigError("monitor.source must be an object")
    command = source.get("command")
    if isinstance(command, str):
        import shlex

        command = shlex.split(command)
    if command is not None and not isinstance(command, list):
        raise ConfigError("source.command must be a string or list")
    inferred_source_type = source.get("type")
    if not inferred_source_type:
        if command:
            inferred_source_type = "command"
        elif source.get("url"):
            inferred_source_type = "url"
        elif source.get("path"):
            inferred_source_type = "file"
        else:
            raise ConfigError("source requires one of: url, path, command")
    if inferred_source_type not in {"url", "file", "command"}:
        raise ConfigError("source.type must be url, file, or command")
    if inferred_source_type == "url" and not source.get("url"):
        raise ConfigError("source.url is required for url sources")
    if inferred_source_type == "file" and not source.get("path"):
        raise ConfigError("source.path is required for file sources")
    if inferred_source_type == "command" and not command:
        raise ConfigError("source.command is required for command sources")

    extraction = monitor.get("extraction") or {}
    extraction_format = str(extraction.get("format") or "html").lower()
    if extraction_format not in {"html", "json"}:
        raise ConfigError("extraction.format must be html or json")
    fields: list[FieldSpec] = []
    for index, item in enumerate(extraction.get("fields") or []):
        if not isinstance(item, dict) or not item.get("name"):
            raise ConfigError(f"extraction.fields[{index}] requires a name")
        fields.append(
            FieldSpec(
                name=str(item["name"]),
                selector=item.get("selector"),
                attr=str(item.get("attr") or "text"),
                path=item.get("path"),
                value_type=str(item.get("type") or "auto").lower(),
                required=bool(item.get("required", True)),
            )
        )
    if not fields:
        raise ConfigError("At least one extraction field is required")
    for f in fields:
        if extraction_format == "html" and not f.selector:
            raise ConfigError(f"HTML field '{f.name}' requires selector")
        if extraction_format == "json" and not f.path:
            raise ConfigError(f"JSON field '{f.name}' requires path")

    drift = monitor.get("drift") or {}
    threshold_values = {
        key: float(value)
        for key, value in drift.items()
        if key in Thresholds.__dataclass_fields__
    }
    store_dir = str(monitor.get("store_dir") or raw.get("store_dir") or ".sentinel")
    if not Path(store_dir).is_absolute():
        store_dir = str((config_path.parent / store_dir).resolve())

    base_url = source.get("base_url")
    if not base_url and source.get("url"):
        from urllib.parse import urlsplit

        parts = urlsplit(str(source["url"]))
        base_url = f"{parts.scheme}://{parts.netloc}"

    source_path = source.get("path")
    if source_path and not Path(source_path).is_absolute():
        source_path = str((config_path.parent / source_path).resolve())

    return MonitorConfig(
        name=name,
        source_type=str(inferred_source_type),
        extraction_format=extraction_format,
        fields=fields,
        thresholds=Thresholds(**threshold_values),
        item_selector=extraction.get("item_selector"),
        url=source.get("url"),
        path=source_path,
        command=command,
        headers={str(k): str(v) for k, v in (source.get("headers") or {}).items()},
        timeout=float(source.get("timeout") or 20),
        store_dir=store_dir,
        base_url=base_url,
    )


HTML_TEMPLATE = """version: 1
monitor:
  name: my-product-pages
  source:
    type: url
    url: https://example.com/products
    headers:
      User-Agent: ScraperSentinel/0.1
  extraction:
    format: html
    item_selector: ".product-card"
    fields:
      - name: title
        selector: "h2"
        attr: text
        type: string
      - name: price
        selector: ".price"
        attr: text
        type: number
      - name: url
        selector: "a.product-link"
        attr: href
        type: url
  drift:
    missing_rate_increase: 0.10
    median_shift_pct: 0.25
    unique_drop_pct: 0.40
  store_dir: .sentinel
"""

JSON_TEMPLATE = """version: 1
monitor:
  name: my-json-api
  source:
    type: url
    url: https://api.example.com/v1/products
  extraction:
    format: json
    fields:
      - name: id
        path: "data.items[].id"
        type: string
      - name: price
        path: "data.items[].price"
        type: number
      - name: inventory
        path: "data.items[].stock.available"
        type: number
  drift:
    missing_rate_increase: 0.10
    median_shift_pct: 0.25
    unique_drop_pct: 0.40
  store_dir: .sentinel
"""
