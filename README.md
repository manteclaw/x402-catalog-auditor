# x402-catalog-auditor

Consistency checks for an x402 pay-per-call service's public catalog page.

An x402 service has three copies of the truth: the server's endpoint
registry (path → price), the catalog page buyers browse, and the listings
on every venue. The server is the authority, but the catalog is what
buyers see — and the two drift apart exactly when it hurts most: a bulk
price change. These two scripts prove, before you publish, that the
catalog still matches the server, and that the catalog's own price
filter agrees with the data it filters. Both exit 1 on any drift, so
they can gate a deploy or run from cron.

## The two checks

**`catalog-price-check.py`** — extracts the authoritative endpoint →
price map from the server source (registrations of the form
`endpoint("/path", "$0.01")`, decorator or direct style), then diffs it
against the catalog page's embedded `ENDPOINTS` array:

- registry shape matches the config's expected endpoint count and price
  distribution (when declared);
- every embedded entry's `price` string and `priceNum` equal the
  registry price;
- config-declared free paths (e.g. `/health`) stay out of the registry
  and at `priceNum` 0;
- optional stale-price scan: retired price tokens from a previous sweep
  must not survive anywhere outside the embedded block, except on
  config-whitelisted UI lines (filter thresholds are functional values,
  not price assertions).

**`catalog-filter-check.py`** — simulates the page's price filter
against its own embedded data:

- the `#priceFilter` dropdown's options match the config's tier set;
- the shipped filter JS still implements exactly the logic being
  simulated (a free check, `parseFloat`, one strict `priceNum`
  comparison, no extra special cases);
- running every tier over the embedded array returns the config's
  expected count per tier.

## Quick start

```bash
cp auditor-config.example.json auditor-config.json   # then make it YOURS
python3 catalog-price-check.py     # exit 0 = catalog matches the registry
python3 catalog-filter-check.py    # exit 0 = filter agrees with the data
python3 self-test.py               # offline fixture test, both directions
```

Config resolution: `--config PATH`, else `$CATALOG_AUDITOR_CONFIG`,
else `auditor-config.json` next to the scripts. With no config at all,
the shape/stale assertions are skipped and only the registry-vs-catalog
diff runs. Service location: `--service-dir PATH`, else the config's
`service_dir`, else the current directory; `server_file` and
`catalog_file` name the files inside it.

## The example config is a worked example, not a default

`auditor-config.example.json` carries the author's own service at its
Nov 2026 price sweep — 199 paid endpoints, 193 × $0.01 + 6 × $0.02,
filter counts 200/1/193/6 — because that sweep (87 endpoints repriced in
one pass) is the moment this tooling was written for. Your numbers will
differ. The workflow is: change prices in the server, regenerate the
expectations from the new registry, update the config, run both checks,
then publish the catalog.

## Limits

- The registry extractor understands one registration shape
  (`endpoint("path", "$price")`). If your server registers endpoints
  differently, the extractor regex is the one thing to adapt — the diff,
  shape and filter machinery are shape-agnostic.
- The filter simulation mirrors one specific filter implementation (the
  needles in the config). If your page filters differently, override
  `js_needles` / `filter_special_values` and update the mirror function
  to match — the check's value is that the mirror and the page cannot
  silently diverge.
- This audits the catalog page against the server. Venue listings are a
  third copy of the truth and are out of scope.
- Stdlib-only Python 3.10+, no dependencies, no network calls.

## License

MIT — see `LICENSE`.
