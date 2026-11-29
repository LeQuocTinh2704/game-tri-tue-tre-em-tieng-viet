#!/usr/bin/env python3
"""
CLI entrypoint for the kids_games_vi opaque-box E2E verification suite (Tiers 1-4).
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import sys
from typing import Any, Dict, List, Optional

# Ensure repo root (parent of e2e_tests/) is importable when invoked as script
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_PARENT_DIR = os.path.dirname(_THIS_DIR)
if _PARENT_DIR not in sys.path:
    sys.path.insert(0, _PARENT_DIR)

from e2e_tests import DEFAULT_BASELINE_SNAPSHOT, DEFAULT_KIDS_DIR
from e2e_tests.common import CheckResult, ToolPaths, discover_tools
from e2e_tests.tier1_deliverables import run_tier1
from e2e_tests.tier2_assets import run_tier2
from e2e_tests.tier3_behavior import run_tier3
from e2e_tests.tier4_adb import run_tier4


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_e2e.py",
        description="Opaque-box E2E verification runner for kids_games_vi (Tiers 1-4).",
    )
    parser.add_argument(
        "--apk",
        choices=("ftm", "tux", "candy", "gcompris", "all"),
        default="all",
        help="Target APK suite to run (default: all)",
    )
    parser.add_argument(
        "--tier",
        choices=("1", "2", "3", "4", "all"),
        default="all",
        help="Verification tier to execute (default: all)",
    )
    dev_grp = parser.add_mutually_exclusive_group()
    dev_grp.add_argument(
        "--no-device",
        action="store_true",
        help="Skip Tier 4 ADB smoke checks cleanly (status=SKIP)",
    )
    dev_grp.add_argument(
        "--require-device",
        action="store_true",
        help="Fail Tier 4 if no online ADB device is available",
    )
    parser.add_argument(
        "--adb-serial",
        default=None,
        help="Explicit ADB device serial (or set ANDROID_SERIAL)",
    )
    parser.add_argument(
        "--kids-dir",
        default=DEFAULT_KIDS_DIR,
        help=f"Deliverables directory (default: {DEFAULT_KIDS_DIR})",
    )
    parser.add_argument(
        "--gcompris-apk",
        default=None,
        help="Optional explicit path to GCompris-TiengViet-FullVoice.apk",
    )
    parser.add_argument(
        "--baseline-snapshot",
        default=DEFAULT_BASELINE_SNAPSHOT,
        help=f"Path to Edge-TTS/FTM baseline SHA-256 JSON (default: {DEFAULT_BASELINE_SNAPSHOT})",
    )
    parser.add_argument(
        "--provenance-dir",
        default=None,
        help="Optional directory containing synthesis provenance manifests",
    )
    parser.add_argument(
        "--json-out",
        default=None,
        help="Optional path to write machine-readable JSON summary",
    )
    return parser


def summarize_results(results: List[CheckResult]) -> Dict[str, Any]:
    counts = {"PASS": 0, "FAIL": 0, "SKIP": 0}
    per_apk: Dict[str, Dict[str, int]] = {}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
        bucket = per_apk.setdefault(r.apk_key, {"PASS": 0, "FAIL": 0, "SKIP": 0})
        bucket[r.status] = bucket.get(r.status, 0) + 1
    return {
        "total": len(results),
        "passed": counts["PASS"],
        "failed": counts["FAIL"],
        "skipped": counts["SKIP"],
        "per_apk": per_apk,
        "results": [r.to_dict() for r in results],
    }


def run_suite(
    kids_dir: str,
    apk: str = "all",
    tier: str = "all",
    no_device: bool = False,
    require_device: bool = False,
    adb_serial: Optional[str] = None,
    tools: Optional[ToolPaths] = None,
    gcompris_apk: Optional[str] = None,
    baseline_snapshot: Optional[str] = None,
    provenance_dir: Optional[str] = None,
) -> Dict[str, Any]:
    active_tools = tools or discover_tools()
    tiers = [1, 2, 3, 4] if tier == "all" else [int(tier)]
    all_results: List[CheckResult] = []

    for t in tiers:
        if t == 1:
            all_results.extend(
                run_tier1(
                    kids_dir,
                    apk,
                    active_tools,
                    gcompris_apk=gcompris_apk,
                    baseline_snapshot=baseline_snapshot,
                )
            )
        elif t == 2:
            all_results.extend(
                run_tier2(
                    kids_dir,
                    apk,
                    active_tools,
                    gcompris_apk=gcompris_apk,
                    baseline_snapshot=baseline_snapshot,
                    provenance_dir=provenance_dir,
                )
            )
        elif t == 3:
            all_results.extend(
                run_tier3(
                    kids_dir,
                    apk,
                    active_tools,
                    gcompris_apk=gcompris_apk,
                )
            )
        elif t == 4:
            all_results.extend(
                run_tier4(
                    kids_dir,
                    apk,
                    active_tools,
                    no_device=no_device,
                    require_device=require_device,
                    adb_serial=adb_serial,
                    gcompris_apk=gcompris_apk,
                )
            )
        gc.collect()

    summary = summarize_results(all_results)
    summary["kids_dir"] = os.path.abspath(kids_dir)
    summary["apk"] = apk
    summary["tier"] = tier
    return summary


def print_summary(summary: Dict[str, Any]) -> None:
    print(f"=== kids_games_vi E2E Summary (apk={summary['apk']}, tier={summary['tier']}) ===")
    print(f"Deliverables dir: {summary['kids_dir']}")
    for r in summary["results"]:
        print(f"  [{r['status']:4s}] T{r['tier']} {r['check_id']:14s} ({r['apk_key']:6s}): {r['message']}")
    print("-" * 72)
    print(
        f"Totals: {summary['total']} checks | "
        f"PASS={summary['passed']} | FAIL={summary['failed']} | SKIP={summary['skipped']}"
    )
    for k, b in sorted(summary["per_apk"].items()):
        print(f"  {k:8s}: PASS={b['PASS']} FAIL={b['FAIL']} SKIP={b['SKIP']}")


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    summary = run_suite(
        kids_dir=args.kids_dir,
        apk=args.apk,
        tier=args.tier,
        no_device=args.no_device,
        require_device=args.require_device,
        adb_serial=args.adb_serial,
        gcompris_apk=args.gcompris_apk,
        baseline_snapshot=args.baseline_snapshot,
        provenance_dir=args.provenance_dir,
    )
    print_summary(summary)
    if args.json_out:
        out_dir = os.path.dirname(os.path.abspath(args.json_out))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2, ensure_ascii=False)
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
