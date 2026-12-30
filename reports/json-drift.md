# ScraperSentinel report: vendor-inventory-api

**Status:** `CRITICAL` · **Issues:** 2 (critical 2, high 0, medium 0, low 0)

- Baseline captured: `2026-12-30T09:40:59+00:00`
- Checked at: `2026-12-30T09:40:59+00:00`
- Records: 5 → 5

## Incidents

| Severity | Field | Code | Finding |
|---|---|---|---|
| **CRITICAL** | `available` | `FIELD_MISSING` | Field 'available' disappeared from every record. The configured selector/path no longer resolves. |
| **CRITICAL** | `price` | `FIELD_MISSING` | Field 'price' disappeared from every record. The configured selector/path no longer resolves. |

### CRITICAL · `available` · FIELD_MISSING

Field 'available' disappeared from every record. The configured selector/path no longer resolves.

**Evidence**

```json
{
  "baseline_present": 5,
  "current_present": 0,
  "baseline_missing_rate": 0.0,
  "current_missing_rate": 1.0
}
```

**Suggested repair candidates** — review before applying.

1. `data.items[].inventory.available` — confidence **97%**
   - Why: same normalized key name 'available'; value shape matches baseline field; numeric range overlaps baseline
   - Current sample: `14`, `8`, `43`
2. `data.items[].salePrice` — confidence **56%**
   - Why: value shape matches baseline field
   - Current sample: `129.99 USD`, `49.50 USD`, `18.00 USD`

### CRITICAL · `price` · FIELD_MISSING

Field 'price' disappeared from every record. The configured selector/path no longer resolves.

**Evidence**

```json
{
  "baseline_present": 5,
  "current_present": 0,
  "baseline_missing_rate": 0.0,
  "current_missing_rate": 1.0
}
```

**Suggested repair candidates** — review before applying.

1. `data.items[].salePrice` — confidence **95%**
   - Why: similar key name (0.82); value shape matches baseline field; numeric range overlaps baseline
   - Current sample: `129.99 USD`, `49.50 USD`, `18.00 USD`
2. `data.items[].inventory.available` — confidence **58%**
   - Why: value shape matches baseline field; numeric range overlaps baseline
   - Current sample: `14`, `8`, `43`

---

Repair candidates are advisory. Validate a patch against saved fixtures, then run `sentinel accept` to adopt an intentional change as the new baseline.
