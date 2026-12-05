#!/usr/bin/env python3
"""Simulate the catalog page's price filter against its embedded data.

A price filter that disagrees with the data it filters is worse than no
filter: buyers pick a tier, get the wrong count, and assume endpoints are
missing. This check proves the page's filter and its data agree:

 1. The filter dropdown's <option> values/labels match the tier set in
    the config exactly (when the config declares one).
 2. The page's filter JS still implements exactly the logic simulated
    below — the free check, parseFloat, and a single strict priceNum
    comparison; no other state.price special cases. (If your page's
    filter works differently, override "js_needles" and
    "filter_special_values" in the config — and update the simulation.)
 3. The embedded endpoint array is run through a mirror of that logic
    for every option value, and the counts must match the config's
    expected counts (asserted per tier when declared).

Configuration and service location work exactly as in
catalog-price-check.py: --config / $CATALOG_AUDITOR_CONFIG /
./auditor-config.json, --service-dir / "service_dir" / cwd, and
"catalog_file" (default catalog.html).

Exit 0 = PASS, 1 = FAIL.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

DEFAULT_JS_NEEDLES = [
    'if (state.price === "free" && e.priceNum !== 0) return false;',
    "var p = parseFloat(state.price);",
    "if (e.priceNum !== p) return false;",
]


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
    ap.add_argument("--service-dir", help="directory holding the catalog page")
    args = ap.parse_args()

    cfg, cfg_path = load_config(args.config)
    print(f"config: {cfg_path or '(none — simulate-only mode)'}")
    base = Path(args.service_dir or cfg.get("service_dir") or ".").resolve()
    cat = (base / cfg.get("catalog_file", "catalog.html")).read_text()
    failures = []

    # --- 1. dropdown options ---------------------------------------------
    sm = re.search(r'<select id="priceFilter".*?>(.*?)</select>', cat, re.S)
    if not sm:
        failures.append("priceFilter <select> not found")
        options = []
    else:
        options = re.findall(r'<option value="([^"]+)">([^<]+)</option>',
                             sm.group(1))
    print("priceFilter options:", options)
    want_options = cfg.get("filter_options")
    if want_options is not None:
        if options != [tuple(o) for o in want_options]:
            failures.append(
                f"option set mismatch: got {options}, want {want_options}")

    # --- 2. the shipped JS logic is the logic simulated below ------------
    for needle in cfg.get("js_needles", DEFAULT_JS_NEEDLES):
        if needle not in cat:
            failures.append(f"filter JS missing expected line: {needle}")
    specials = re.findall(r'state\.price === "([^"]+)"', cat)
    allowed_specials = set(cfg.get("filter_special_values", ["free"]))
    unexpected = [s for s in specials if s not in allowed_specials]
    if unexpected:
        failures.append(
            f"unexpected state.price special cases in JS: {unexpected}")
    print("filter JS price logic: needles present, "
          f"special cases found: {sorted(set(specials))}")

    # --- 3. simulate against the embedded data ---------------------------
    bm = re.search(r"var ENDPOINTS = (\[.*?\n\]);", cat, re.S)
    if not bm:
        print("\nFAIL\nembedded ENDPOINTS array not found in catalog page")
        return 1
    arr = json.loads(bm.group(1))
    print(f"ENDPOINTS: {len(arr)} entries")

    def js_filter(price_value):
        """Mirror of the price branch of the page's matches()."""
        out = []
        for e in arr:
            if price_value == "free" and e["priceNum"] != 0:
                continue
            if price_value not in ("all", "free"):
                if e["priceNum"] != float(price_value):
                    continue
            out.append(e)
        return out

    expected = cfg.get("filter_expected_counts", {})
    for value, _label in options:
        got = len(js_filter(value))
        want = expected.get(value)
        if want is None:
            print(f"  filter {value!r}: {got} endpoints (no expected count)")
        else:
            status = "OK" if got == want else "MISMATCH"
            print(f"  filter {value!r}: {got} endpoints "
                  f"(expected {want}) {status}")
            if got != want:
                failures.append(
                    f"filter {value!r} returned {got}, expected {want}")

    # --- verdict -----------------------------------------------------------
    if failures:
        print("\nFAIL")
        for f in failures:
            print(f)
        return 1
    print("\nPASS — price filter tiers and simulated counts agree with "
          "the embedded catalog data.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
