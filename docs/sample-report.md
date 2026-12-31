# ScraperSentinel Sample Incident Report

This is a sanitized, reproducible example of a scraper that still receives HTTP 200 but has lost a price field after a markup change.

## Result

- Status: `CRITICAL`
- Field: `price`
- Baseline present: `4 / 4`
- Current present: `0 / 4`
- Request status: `HTTP 200`

## Finding

The configured selector no longer resolves:

```
.price.current-price
```

The extractor kept running and returned empty values, so an uptime monitor would stay green while the downstream price data became invalid.

## Repair candidate

```
div.price-box > span.price-value
```

Confidence: `86%`

Evidence:

- same HTML tag
- similar DOM depth
- numeric value fits the approved baseline range
- resolves all four current records

Repair candidates are advisory. Review the candidate against the source and fixtures before changing production code.

Run the live example on Apify:

https://apify.com/yuanqi2026/scraper-sentinel-drift-monitor/examples/scrapersentinel-example-html-drift-check-2026
