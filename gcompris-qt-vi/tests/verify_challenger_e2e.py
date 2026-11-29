"""
Empirical Verification & Benchmark Harness for Challenger 2 (E2E Testing Track)
GCompris Vietnamese Localization (Qt 6 Android)

This script empirically validates:
1. Benchmark test execution speed across all 93 tests (multiple runs).
2. Verification against performance threshold (< 30 seconds total).
3. JSON serialization and schema validation (all keys, data types, stdout purity).
4. Standard exit codes: 0 on success, non-zero on failure or invalid arguments.
5. Memory usage and peak memory safety during execution.
6. Cross-platform path and subprocess safety.
"""

import json
import os
import subprocess
import sys
import time
from typing import Any, Dict, List, Tuple

PYTHON_EXE = sys.executable
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER_SCRIPT = os.path.join(PROJECT_ROOT, "tests", "run_e2e_tests.py")
REPORT_JSON_PATH = os.path.join(PROJECT_ROOT, "build", "challenger_test_report.json")


def run_cmd(args: List[str], timeout: int = 60) -> Tuple[int, str, str, float]:
    cmd = [PYTHON_EXE, RUNNER_SCRIPT] + args
    t0 = time.perf_counter()
    p = subprocess.Popen(
        cmd,
        cwd=PROJECT_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace"
    )
    stdout, stderr = p.communicate(timeout=timeout)
    duration = time.perf_counter() - t0
    return p.returncode, stdout, stderr, duration


def benchmark_execution_speed(num_runs: int = 3) -> Dict[str, Any]:
    print(f"\n[1/5] Benchmarking execution speed across {num_runs} consecutive runs...", flush=True)
    run_times = []
    exit_codes = []
    
    for i in range(1, num_runs + 1):
        print(f"  -> Run {i}/{num_runs} starting...", flush=True)
        code, stdout, stderr, dur = run_cmd([])
        print(f"  -> Run {i} completed in {dur:.3f}s with exit code {code}", flush=True)
        run_times.append(dur)
        exit_codes.append(code)

    min_time = min(run_times)
    max_time = max(run_times)
    avg_time = sum(run_times) / len(run_times)
    threshold = 30.0
    passed_threshold = max_time < threshold

    print(f"  Execution times: {[round(t, 3) for t in run_times]}", flush=True)
    print(f"  Min: {min_time:.3f}s | Max: {max_time:.3f}s | Mean: {avg_time:.3f}s", flush=True)
    print(f"  Threshold check (< {threshold}s): {'PASS' if passed_threshold else 'FAIL'}", flush=True)

    return {
        "num_runs": num_runs,
        "run_times": run_times,
        "min_time": min_time,
        "max_time": max_time,
        "avg_time": avg_time,
        "threshold": threshold,
        "passed_threshold": passed_threshold,
        "exit_codes": exit_codes,
    }


def verify_json_serialization_and_schema() -> Dict[str, Any]:
    print("\n[2/5] Testing JSON serialization and schema validation...", flush=True)
    
    # Test --json-file export
    if os.path.exists(REPORT_JSON_PATH):
        try:
            os.remove(REPORT_JSON_PATH)
        except OSError:
            pass

    code, stdout, stderr, dur = run_cmd(["--json-file", REPORT_JSON_PATH])
    if code != 0:
        raise RuntimeError(f"Runner failed with code {code} during JSON-file test: {stderr}")

    if not os.path.isfile(REPORT_JSON_PATH):
        raise AssertionError(f"Report file {REPORT_JSON_PATH} was not created!")

    with open(REPORT_JSON_PATH, "r", encoding="utf-8") as f:
        file_json_raw = f.read()
    
    data = json.loads(file_json_raw)

    # Test --json stdout purity
    code2, stdout2, stderr2, dur2 = run_cmd(["--json"])
    if code2 != 0:
        raise RuntimeError(f"Runner failed with code {code2} during stdout --json test: {stderr2}")

    # Verify stdout2 parses cleanly as JSON
    try:
        stdout_data = json.loads(stdout2.strip())
        stdout_pure = True
    except Exception as e:
        stdout_pure = False
        print(f"  ERROR parsing stdout JSON: {e}", flush=True)
        print(f"  Raw stdout snippet: {stdout2[:200]}", flush=True)

    # Schema Validation
    required_top_keys = {"timestamp", "environment", "summary", "tests"}
    missing_top_keys = required_top_keys - set(data.keys())
    
    required_env_keys = {"python", "apk", "device", "package_name", "strict_mode"}
    env_keys_present = required_env_keys.issubset(set(data.get("environment", {}).keys()))

    required_summary_keys = {"total", "passed", "failed", "skipped", "pass_rate", "total_duration"}
    summary_keys_present = required_summary_keys.issubset(set(data.get("summary", {}).keys()))

    summary = data.get("summary", {})
    total_tests = summary.get("total")
    passed_tests = summary.get("passed")
    failed_tests = summary.get("failed")
    skipped_tests = summary.get("skipped")
    pass_rate = summary.get("pass_rate")

    tests_list = data.get("tests", [])
    test_count = len(tests_list)

    required_test_keys = {"test_id", "name", "tier", "feature", "status", "duration", "message", "error"}
    all_tests_valid = True
    test_id_set = set()
    invalid_test_ids = []

    for t in tests_list:
        tid = t.get("test_id")
        if not tid or not required_test_keys.issubset(set(t.keys())):
            all_tests_valid = False
            invalid_test_ids.append(tid)
        if tid in test_id_set:
            all_tests_valid = False
            invalid_test_ids.append(f"DUPLICATE:{tid}")
        test_id_set.add(tid)

    # Slowest tests profile
    sorted_by_duration = sorted(tests_list, key=lambda x: x.get("duration", 0), reverse=True)
    top_5_slowest = [(t["test_id"], t["name"], round(t["duration"], 4)) for t in sorted_by_duration[:5]]

    print(f"  JSON file parsed successfully ({len(file_json_raw)} bytes)", flush=True)
    print(f"  Stdout JSON pure valid: {stdout_pure}", flush=True)
    print(f"  Missing top keys: {missing_top_keys}", flush=True)
    print(f"  Environment keys complete: {env_keys_present}", flush=True)
    print(f"  Summary keys complete: {summary_keys_present}", flush=True)
    print(f"  Summary: total={total_tests}, passed={passed_tests}, failed={failed_tests}, skipped={skipped_tests}, rate={pass_rate}%", flush=True)
    print(f"  Total tests registered in JSON: {test_count} (Expected: 93)", flush=True)
    print(f"  All test objects valid schema: {all_tests_valid}", flush=True)
    print(f"  Top 5 slowest tests: {top_5_slowest}", flush=True)

    return {
        "file_created": True,
        "stdout_pure": stdout_pure,
        "top_keys_valid": len(missing_top_keys) == 0,
        "env_keys_valid": env_keys_present,
        "summary_keys_valid": summary_keys_present,
        "total_tests": total_tests,
        "passed_tests": passed_tests,
        "failed_tests": failed_tests,
        "pass_rate": pass_rate,
        "all_tests_valid": all_tests_valid,
        "top_5_slowest": top_5_slowest,
    }


def verify_exit_codes() -> Dict[str, Any]:
    print("\n[3/5] Testing standard exit codes...", flush=True)
    results = {}

    # 1. Normal run -> code 0
    c1, _, _, _ = run_cmd([])
    results["normal_run"] = {"code": c1, "expected": 0, "pass": c1 == 0}
    print(f"  Case 1 (Normal run): exit {c1} (expected 0) -> {'PASS' if c1 == 0 else 'FAIL'}", flush=True)

    # 2. Invalid tier argument -> code 2 (argparse)
    c2, _, stderr2, _ = run_cmd(["--tier", "99"])
    results["invalid_tier"] = {"code": c2, "expected": 2, "pass": c2 == 2}
    print(f"  Case 2 (Invalid tier 99): exit {c2} (expected 2) -> {'PASS' if c2 == 2 else 'FAIL'}", flush=True)

    # 3. Invalid argument -> code 2
    c3, _, stderr3, _ = run_cmd(["--completely-bogus-option"])
    results["invalid_arg"] = {"code": c3, "expected": 2, "pass": c3 == 2}
    print(f"  Case 3 (Bogus option): exit {c3} (expected 2) -> {'PASS' if c3 == 2 else 'FAIL'}", flush=True)

    # 4. Strict mode with non-existent APK -> code 1 or non-zero (fails test)
    c4, _, stderr4, _ = run_cmd(["--strict", "--apk", "non_existent_dummy_file.apk"])
    results["strict_missing_apk"] = {"code": c4, "expected_nonzero": True, "pass": c4 != 0}
    print(f"  Case 4 (Strict mode missing APK): exit {c4} (expected non-zero) -> {'PASS' if c4 != 0 else 'FAIL'}", flush=True)

    # 5. Strict mode with offline ADB device -> code 1 (fails device tests)
    c5, stdout5, stderr5, _ = run_cmd(["--strict"])
    results["strict_offline_device"] = {"code": c5, "expected": 1, "pass": c5 == 1}
    print(f"  Case 5 (Strict mode with offline ADB device): exit {c5} (expected 1) -> {'PASS' if c5 == 1 else 'FAIL'}", flush=True)

    all_passed = all(r["pass"] for r in results.values())
    return {"cases": results, "all_passed": all_passed}


def verify_memory_and_resource_safety() -> Dict[str, Any]:
    print("\n[4/5] Testing memory and resource footprint...", flush=True)
    
    import ctypes
    from ctypes import wintypes

    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    cmd = [PYTHON_EXE, RUNNER_SCRIPT, "--no-color"]
    t0 = time.perf_counter()
    p = subprocess.Popen(cmd, cwd=PROJECT_ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    
    peak_working_set = 0
    psapi = ctypes.windll.psapi
    kernel32 = ctypes.windll.kernel32
    
    while p.poll() is None:
        try:
            handle = kernel32.OpenProcess(0x0400 | 0x0010, False, p.pid)
            if handle:
                counters = PROCESS_MEMORY_COUNTERS()
                counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
                if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                    ws = counters.WorkingSetSize
                    if ws > peak_working_set:
                        peak_working_set = ws
                kernel32.CloseHandle(handle)
        except Exception:
            pass
        time.sleep(0.05)

    p.wait()
    dur = time.perf_counter() - t0
    peak_mb = peak_working_set / (1024 * 1024)

    # Acceptable memory ceiling: 512 MB for in-memory binary archive & multimedia parsing
    mem_pass = peak_mb < 512.0
    print(f"  Peak Working Set: {peak_mb:.2f} MB (Threshold: < 512 MB) -> {'PASS' if mem_pass else 'FAIL'}", flush=True)
    print(f"  Subprocess execution duration: {dur:.3f}s, exit code: {p.returncode}", flush=True)

    return {
        "peak_working_set_mb": peak_mb,
        "mem_pass": mem_pass,
        "duration": dur,
        "returncode": p.returncode,
    }


def verify_cross_platform_reliability() -> Dict[str, Any]:
    print("\n[5/5] Testing cross-platform reliability & path invariants...", flush=True)
    
    if PROJECT_ROOT not in sys.path:
        sys.path.insert(0, PROJECT_ROOT)
    from tests.binary_parsers import ApkZipInspector, RccV2Parser, QmParser
    import zipfile
    
    # 1. Inspect APK path separators: must only use forward slashes in ZIP entries
    fixture_apk = os.path.join(PROJECT_ROOT, "tests", "fixtures", "apk", "GCompris-TiengViet-FullVoice.apk")
    with zipfile.ZipFile(fixture_apk, 'r') as zf:
        infolist = zf.infolist()
    
    has_backslashes = any("\\" in entry.filename for entry in infolist)
    print(f"  ZIP internal entries contain backslashes: {has_backslashes} (Expected: False)", flush=True)

    # 1b. Verify 4-byte zip alignment using ApkZipInspector
    alignment_report = ApkZipInspector.verify_zip_alignment(fixture_apk, alignment=4)
    print(f"  ZIP alignment check passed: {alignment_report['is_aligned']} (Stored entries: {alignment_report['stored_entries']})", flush=True)

    # 1c. Verify signing blocks
    sig_block = ApkZipInspector.parse_signing_block(fixture_apk)
    has_sig = sig_block is not None and sig_block.get('has_v2_signature') and sig_block.get('has_v3_signature')
    print(f"  APK v2+v3 signing blocks valid: {has_sig}", flush=True)

    # 2. Inspect RCC path normalization
    fixture_rcc = os.path.join(PROJECT_ROOT, "tests", "fixtures", "rcc", "voices-vi.rcc")
    with open(fixture_rcc, "rb") as f:
        rcc = RccV2Parser(f.read())
    
    paths = rcc.list_paths()
    rcc_paths_all_posix = all("/" in p and "\\" not in p for p in paths)
    print(f"  RCC internal virtual paths all POSIX format (/ separated, no backslashes): {rcc_paths_all_posix} (Count: {len(paths)})", flush=True)

    # 3. Inspect Unicode normalization (NFC vs NFD)
    fixture_qm = os.path.join(PROJECT_ROOT, "tests", "fixtures", "translations", "gcompris_qt_vi.qm")
    with open(fixture_qm, "rb") as f:
        qm = QmParser(f.read())
    
    nfc_consistent = True
    import unicodedata
    for e in qm.entries:
        for t in e.get("translations", []):
            if t != unicodedata.normalize("NFC", t):
                nfc_consistent = False
                break
        if not nfc_consistent:
            break
            
    print(f"  QM catalog translations NFC normalized: {nfc_consistent}", flush=True)

    cross_platform_ok = (not has_backslashes) and rcc_paths_all_posix and nfc_consistent and alignment_report['is_aligned'] and has_sig
    return {
        "zip_no_backslashes": not has_backslashes,
        "zip_aligned": alignment_report['is_aligned'],
        "has_v2_v3_signature": has_sig,
        "rcc_paths_posix": rcc_paths_all_posix,
        "qm_nfc_normalized": nfc_consistent,
        "cross_platform_ok": cross_platform_ok,
    }


def main():
    print("=" * 80, flush=True)
    print("       CHALLENGER 2 - EMPIRICAL BENCHMARK & STRESS HARNESS", flush=True)
    print("=" * 80, flush=True)
    
    benchmarks = benchmark_execution_speed(num_runs=3)
    json_validation = verify_json_serialization_and_schema()
    exit_codes = verify_exit_codes()
    memory_metrics = verify_memory_and_resource_safety()
    cross_platform = verify_cross_platform_reliability()

    # Final verdict calculation
    all_ok = (
        benchmarks["passed_threshold"]
        and json_validation["stdout_pure"]
        and json_validation["all_tests_valid"]
        and json_validation["total_tests"] == 93
        and json_validation["passed_tests"] == 93
        and exit_codes["all_passed"]
        and memory_metrics["mem_pass"]
        and cross_platform["cross_platform_ok"]
    )

    verdict = "APPROVE" if all_ok else "REQUEST_CHANGES"

    summary_report = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "verdict": verdict,
        "benchmarks": benchmarks,
        "json_validation": json_validation,
        "exit_codes": exit_codes,
        "memory_metrics": memory_metrics,
        "cross_platform": cross_platform,
    }

    out_file = os.path.join(PROJECT_ROOT, "build", "challenger_2_summary.json")
    os.makedirs(os.path.dirname(out_file), exist_ok=True)
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(summary_report, f, indent=2)

    print("\n" + "=" * 80, flush=True)
    print(f"FINAL CHALLENGER VERDICT: [ {verdict} ]", flush=True)
    print(f"Summary written to: {out_file}", flush=True)
    print("=" * 80, flush=True)

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
