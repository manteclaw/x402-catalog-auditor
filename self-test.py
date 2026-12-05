#!/usr/bin/env python3
"""Offline self-test for the catalog auditor.

Builds a tiny fixture service (a server source with three paid endpoints
and a catalog page that agrees with it) in a temp dir, then verifies:

  1. catalog-price-check.py exits 0 on the agreeing fixture.
  2. catalog-price-check.py exits 1 after one catalog price is edited
     (drift is caught, not waved through).
  3. catalog-filter-check.py exits 0 on the fixture.
  4. catalog-filter-check.py exits 1 after one embedded priceNum is
     edited so a tier count no longer matches.

No network, no real service files touched. Exit 0 = all four hold.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

SERVER = '''
endpoint("/alpha", "$0.01")
endpoint("/beta", "$0.02")


@endpoint("/gamma", "$0.01")
def gamma():
    pass
'''

CATALOG = """<!DOCTYPE html>
<html><body>
<select id="priceFilter">
<option value="all">All prices</option>
<option value="free">Free only</option>
<option value="0.01">$0.01</option>
<option value="0.02">$0.02</option>
</select>
<script>
var ENDPOINTS = [
{"path": "/health", "price": "0", "priceNum": 0},
{"path": "/alpha", "price": "0.01", "priceNum": 0.01},
{"path": "/beta", "price": "0.02", "priceNum": 0.02},
{"path": "/gamma", "price": "0.01", "priceNum": 0.01}
];
function matches(e) {
  if (state.price === "free" && e.priceNum !== 0) return false;
  if (state.price !== "all") {
    var p = parseFloat(state.price);
    if (e.priceNum !== p) return false;
  }
  return true;
}
</script>
</body></html>
"""

CONFIG = {
    "service_dir": ".",
    "server_file": "server.py",
    "catalog_file": "catalog.html",
    "expected_paid_endpoints": 3,
    "expected_price_distribution": {"$0.01": 2, "$0.02": 1},
    "free_paths": ["/health"],
    "stale_price_tokens": ["$0.001", "$0.005", "0.001", "0.005"],
    "stale_line_whitelist": ["option value=\"0.00",
                             "state.price === \"0.005\""],
    "filter_options": [["all", "All prices"], ["free", "Free only"],
                       ["0.01", "$0.01"], ["0.02", "$0.02"]],
    "filter_expected_counts": {"all": 4, "free": 1, "0.01": 2, "0.02": 1},
}


def run(script, cwd):
    return subprocess.run(
        [sys.executable, str(HERE / script), "--config",
         str(cwd / "auditor-config.json"), "--service-dir", str(cwd)],
        capture_output=True, text=True)


def main():
    failures = []
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        (d / "server.py").write_text(SERVER)
        (d / "catalog.html").write_text(CATALOG)
        (d / "auditor-config.json").write_text(json.dumps(CONFIG))

        r = run("catalog-price-check.py", d)
        print(f"price-check on agreeing fixture: exit {r.returncode}")
        if r.returncode != 0:
            failures.append("price-check should PASS on the fixture")
            print(r.stdout, r.stderr)

        drifted = CATALOG.replace('"path": "/beta", "price": "0.02"',
                                  '"path": "/beta", "price": "0.03"')
        (d / "catalog.html").write_text(drifted)
        r = run("catalog-price-check.py", d)
        print(f"price-check on drifted fixture: exit {r.returncode}")
        if r.returncode != 1:
            failures.append("price-check should FAIL on drifted prices")

        (d / "catalog.html").write_text(CATALOG)
        r = run("catalog-filter-check.py", d)
        print(f"filter-check on agreeing fixture: exit {r.returncode}")
        if r.returncode != 0:
            failures.append("filter-check should PASS on the fixture")
            print(r.stdout, r.stderr)

        miscounted = CATALOG.replace(
            '"path": "/gamma", "price": "0.01", "priceNum": 0.01',
            '"path": "/gamma", "price": "0.01", "priceNum": 0.02')
        (d / "catalog.html").write_text(miscounted)
        r = run("catalog-filter-check.py", d)
        print(f"filter-check on miscounted fixture: exit {r.returncode}")
        if r.returncode != 1:
            failures.append("filter-check should FAIL on wrong tier counts")

    if failures:
        print("\nSELF-TEST FAIL")
        for f in failures:
            print(f" - {f}")
        return 1
    print("\nSELF-TEST PASS — both checks pass on agreement and fail on drift.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
