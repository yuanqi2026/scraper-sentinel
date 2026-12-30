# ScraperSentinel report: northstar-product-catalog

**Status:** `CRITICAL` · **Issues:** 1 (critical 1, high 0, medium 0, low 0)

- Baseline captured: `2026-12-30T09:40:22+00:00`
- Checked at: `2026-12-30T09:40:53+00:00`
- Records: 4 → 4

## Incidents

| Severity | Field | Code | Finding |
|---|---|---|---|
| **CRITICAL** | `price` | `FIELD_MISSING` | Field 'price' disappeared from every record. The configured selector/path no longer resolves. |

### CRITICAL · `price` · FIELD_MISSING

Field 'price' disappeared from every record. The configured selector/path no longer resolves.

**Evidence**

```json
{
  "baseline_present": 4,
  "current_present": 0,
  "baseline_missing_rate": 0.0,
  "current_missing_rate": 1.0
}
```

**Suggested repair candidates** — review before applying.

1. `div.price-box > span.price-value` — confidence **86%**
   - Why: same tag <span>; similar DOM depth; value fits baseline numeric range; resolves 4 current records
2. `div.price-box` — confidence **70%**
   - Why: similar DOM depth; value fits baseline numeric range; semantic token match: box, price; resolves 4 current records

---

Repair candidates are advisory. Validate a patch against saved fixtures, then run `sentinel accept` to adopt an intentional change as the new baseline.
