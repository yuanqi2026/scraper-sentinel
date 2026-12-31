# ScraperSentinel


**Catch silent scraper drift before wrong data reaches production.**

**Paid founding offers**
- [¥199 public-source drift audit](https://afdian.com/item/22c9bdaa050811f28a9352540083324c): one URL, HTML/JSON risk report within 48 hours.
- [¥699 seven-day pilot](https://afdian.com/item/444735dc051411f2891552540083324c): monitor three public sources and receive an anomaly report plus repair suggestions.



[Product site](https://yuanqi2026.github.io/scraper-sentinel/) · [Run on Apify](https://apify.com/yuanqi2026/scraper-sentinel-drift-monitor) · [Founding pilot](mailto:yuanqi47003@gmail.com?subject=ScraperSentinel%20Founding%20Pilot) · [Source](https://github.com/yuanqi2026/scraper-sentinel)


[Download a sample incident report](docs/sample-report.md) · [Request a free public-source review](mailto:yuanqi47003@gmail.com?subject=ScraperSentinel%20free%20drift%20review)


Scrapers often fail quietly. A site refactor changes a price from `$129.99` to
`129.99 USD`, renames an API field from `price` to `salePrice`, or starts
returning the same node for every record. HTTP status is still `200`, so normal
uptime checks stay green while dashboards, alerts and ML features consume bad
data.


ScraperSentinel is a local-first CLI and GitHub Action that captures a golden
snapshot, rechecks the source on a schedule, explains what drifted, and suggests
concrete selector or JSON path repairs. Candidate repairs are advisory: a human
or CI job can validate them before changing production code.


> Status: **v0.1 developer preview**. Core capture, drift detection, diagnostics
> and repair candidates work on HTML and JSON sources. The MIT core remains
> local-first and free. A pay-as-you-go managed runner is available on
> [Apify](https://apify.com/yuanqi2026/scraper-sentinel-drift-monitor) for
> **$0.05 per successful pipeline check**. Hosted fleet dashboards and
> LLM-generated pull requests remain on the roadmap.


## What it catches


- Entire selector or JSON path no longer resolves
- Partial field disappearance or empty-value spikes
- Dominant value type changes (`number` → formatted string)
- Record-count drops and empty result sets
- Median price / numeric distribution shifts
- Values outside the baseline range with tolerance
- Uniqueness collapse, where every record points at the same node


When a field disappears, the healer scores current DOM nodes or JSON leaves
