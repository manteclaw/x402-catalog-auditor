#!/usr/bin/env python3
"""Verify a catalog page's prices against the server's endpoint registry.

The server source is the authority: every paid endpoint is registered with
an explicit price (here, `endpoint("/path", "$0.01")` calls — decorator or
direct-registration style, both match). The catalog page embeds its own
copy of the endpoint list, and the two drift apart exactly when prices
change in bulk. This check fails loudly (exit 1) on any drift:

 1. Registry extraction yields the endpoint -> price map. If the config
    declares an expected paid-endpoint count and/or price distribution,
    the extracted registry must match that shape exactly.
 2. Every embedded catalog entry shows exactly the registry price: the
    "price" string equals the registry price without the "$", and
    "priceNum" equals the same value. Paths the config declares free
    (e.g. /health) must sit outside the registry and stay at priceNum 0.
 3. Optional stale-price scan: no stale price tokens (retired prices from
    a previous sweep) survive outside the embedded endpoint block, except
    on lines the config whitelists (filter UI thresholds are functional
    values, not price assertions).

Configuration (JSON):
  --config PATH, else $CATALOG_AUDITOR_CONFIG, else ./auditor-config.json
  next to this script. See auditor-config.example.json. With no config,
  the shape and stale-price checks are skipped and only the registry vs
  catalog diff runs.

Service location:
  --service-dir PATH, else the config's "service_dir", else the current
  directory. "server_file" / "catalog_file" in the config name the files
  inside it (defaults: server.py / catalog.html).

Exit 0 = PASS (empty diff), 1 = FAIL.
"""
import argparse
import json
import os
import re
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_config(cli_path):
    path = cli_path or os.environ.get("CATALOG_AUDITOR_CONFIG")
    if not path and (HERE / "auditor-config.json").exists():
        path = HERE / "auditor-config.json"
    if not path:
        return {}, None
    return json.loads(Path(path).read_text()), path


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", help="path to auditor config JSON")
    ap.add_argument("--service-dir", help="directory holding the server "
                                          "source and catalog page")
    args = ap.parse_args()

    cfg, cfg_path = load_config(args.config)
    print(f"config: {cfg_path or '(none — diff-only mode)'}")
    base = Path(args.service_dir or cfg.get("service_dir") or ".").resolve()
    server_file = cfg.get("server_file", "server.py")
    catalog_file = cfg.get("catalog_file", "catalog.html")
    srv = (base / server_file).read_text()
    cat = (base / catalog_file).read_text()
    failures = []

    # --- 1. authoritative map ------------------------------------------
    reg = {}
    for m in re.finditer(r'endpoint\(\s*"([^"]+)"\s*,\s*"(\$[0-9.]+)"', srv):
        if m.group(1) in reg:
            failures.append(f"duplicate REGISTRY path: {m.group(1)}")
        reg[m.group(1)] = m.group(2)
    dist = Counter(reg.values())
    print(f"REGISTRY: {len(reg)} endpoints, distribution {dict(dist)}")

    want_count = cfg.get("expected_paid_endpoints")
    if want_count is not None and len(reg) != want_count:
        failures.append(
            f"REGISTRY size unexpected: {len(reg)} endpoints, "
            f"config expects {want_count}")
    want_dist = cfg.get("expected_price_distribution")
    if want_dist is not None and dist != Counter(want_dist):
        failures.append(
            f"REGISTRY distribution unexpected: {dict(dist)}, "
            f"config expects {want_dist}")

    # --- 2. embedded catalog diff ---------------------------------------
    bm = re.search(r"var ENDPOINTS = (\[.*?\n\]);", cat, re.S)
    if not bm:
        print("\nFAIL\nembedded ENDPOINTS array not found in catalog page")
        return 1
    arr = json.loads(bm.group(1))
    catmap = {e["path"]: e for e in arr}
    print(f"ENDPOINTS: {len(arr)} entries")

    free_paths = set(cfg.get("free_paths", ["/health"]))
    extra = set(catmap) - set(reg)
    if not extra <= free_paths:
        failures.append(f"catalog-only paths: {sorted(extra - free_paths)}")
    if set(reg) - set(catmap):
        failures.append(
            f"registry paths missing from catalog: "
            f"{sorted(set(reg) - set(catmap))}")

    diff = []
    for path, price in sorted(reg.items()):
        e = catmap.get(path)
        if e is None:
            continue
        want = price.lstrip("$")
        if e["price"] != want or Decimal(str(e["priceNum"])) != Decimal(want):
            diff.append(
                f"  {path}: catalog price={e['price']!r} "
                f"priceNum={e['priceNum']!r} != REGISTRY {price}")
    print(f"ENDPOINTS price diff vs REGISTRY: {len(diff)} mismatches")
    failures.extend(diff)

    for path in sorted(free_paths):
        e = catmap.get(path)
        if e is None:
            failures.append(f"free path {path} missing from catalog")
        elif e.get("priceNum") != 0:
            failures.append(
                f"{path} should be free, got priceNum={e.get('priceNum')!r}")
        else:
            print(f"{path}: free (priceNum 0) OK")

    # --- 3. stale price assertions outside the block --------------------
    tokens = cfg.get("stale_price_tokens")
    if tokens:
        whitelist = cfg.get("stale_line_whitelist", [])
        outside = cat[: bm.start()] + cat[bm.end():]
        stale = []
        for i, line in enumerate(outside.split("\n"), 1):
            for tok in tokens:
                if tok in line:
                    if any(w in line for w in whitelist):
                        continue
                    stale.append(f"  line {i}: {line.strip()[:120]}")
                    break
        print(f"Stale price tokens outside ENDPOINTS "
              f"(excluding whitelisted UI lines): {len(stale)}")
        failures.extend(stale)
    else:
        print("Stale price scan: skipped (no stale_price_tokens in config)")

    # --- verdict ---------------------------------------------------------
    if failures:
        print("\nFAIL")
        for f in failures:
            print(f)
        return 1
    print("\nPASS — catalog prices match the REGISTRY price map exactly; "
          "diff is empty.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
