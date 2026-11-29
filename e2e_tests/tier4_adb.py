"""
Tier 4 E2E Checks: Sequential ADB device smoke verification
(install -r -d -> pm path -> logcat -c -> am start -W -> pidof -> logcat -d crash check -> force-stop)
with --no-device clean skip and --require-device strict fail modes.
"""

from __future__ import annotations

import gc
import os
import re
import time
from typing import List, Optional

from e2e_tests import APK_FILENAMES, PREFERRED_ADB_SERIAL
from e2e_tests.common import (
    CheckResult,
    ToolPaths,
    parse_aapt2_badging,
    resolve_apk_keys,
    run_cmd,
)

_CRASH_PATTERNS = (
    "FATAL EXCEPTION",
    "SIGSEGV",
    "UnsatisfiedLinkError",
    "AndroidRuntime: FATAL",
)


def list_online_adb_devices(tools: ToolPaths) -> List[str]:
    rc, stdout, _stderr = run_cmd([tools.adb_exe, "devices", "-l"], timeout=15)
    if rc != 0:
        return []
    serials: List[str] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices"):
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            serials.append(parts[0])
    return serials


def select_adb_serial(
    online_serials: List[str], requested_serial: Optional[str] = None
) -> Optional[str]:
    if not online_serials:
        return None
    if requested_serial:
        return requested_serial if requested_serial in online_serials else None
    if PREFERRED_ADB_SERIAL in online_serials:
        return PREFERRED_ADB_SERIAL
    return online_serials[0]


def _scan_logcat_crashes(logcat_text: str, package: str, pids: List[str]) -> List[str]:
    """Scan logcat lines/windows for crash markers referencing package or PID."""
    lines = logcat_text.splitlines()
    hits: List[str] = []
    for idx, line in enumerate(lines):
        if any(pat in line for pat in _CRASH_PATTERNS):
            window = "\n".join(lines[max(0, idx - 2) : min(len(lines), idx + 6)])
            pid_match = any(re.search(rf"\b{re.escape(pid)}\b", window) for pid in pids)
            if package in window or pid_match:
                hits.append(line.strip())
    return hits


def _smoke_one_apk(
    apk_key: str,
    apk_path: str,
    serial: str,
    tools: ToolPaths,
    wait_seconds: float,
) -> CheckResult:
    if not os.path.isfile(apk_path):
        return CheckResult(
            f"T4.{apk_key.upper()}.SMOKE",
            apk_key,
            4,
            "FAIL",
            f"Missing APK for ADB smoke: {apk_path}",
        )

    try:
        badging = parse_aapt2_badging(apk_path, tools)
        package = badging["package"]
        activities = badging["launchable_activities"]
        if not package or not activities:
            return CheckResult(
                f"T4.{apk_key.upper()}.SMOKE",
                apk_key,
                4,
                "FAIL",
                f"Invalid badging metadata: package={package!r}, activities={activities}",
            )
        activity = activities[0]
    except Exception as exc:
        return CheckResult(
            f"T4.{apk_key.upper()}.SMOKE",
            apk_key,
            4,
            "FAIL",
            f"aapt2 badging error: {exc}",
        )

    try:
        # 1. Install
        rc_i, out_i, err_i = run_cmd(
            [tools.adb_exe, "-s", serial, "install", "-r", "-d", apk_path],
            timeout=90,
        )
        if rc_i != 0 or "Success" not in (out_i + err_i):
            return CheckResult(
                f"T4.{apk_key.upper()}.SMOKE",
                apk_key,
                4,
                "FAIL",
                f"adb install failed (rc={rc_i}): {(out_i + ' ' + err_i).strip()[:250]}",
            )

        # 2. Verify installed package path
        rc_p, out_p, err_p = run_cmd(
            [tools.adb_exe, "-s", serial, "shell", "pm", "path", package],
            timeout=20,
        )
        if rc_p != 0 or "package:" not in out_p:
            return CheckResult(
                f"T4.{apk_key.upper()}.SMOKE",
                apk_key,
                4,
                "FAIL",
                f"pm path failed for {package}: {(out_p + err_p).strip()[:200]}",
            )

        # 3. Clear logcat & cold launch
        run_cmd([tools.adb_exe, "-s", serial, "logcat", "-c"], timeout=15)
        component = f"{package}/{activity}"
        rc_s, out_s, err_s = run_cmd(
            [tools.adb_exe, "-s", serial, "shell", "am", "start", "-W", "-n", component],
            timeout=30,
        )
        combined_s = out_s + "\n" + err_s
        if rc_s != 0 or "Error:" in combined_s:
            return CheckResult(
                f"T4.{apk_key.upper()}.SMOKE",
                apk_key,
                4,
                "FAIL",
                f"am start failed for {component}: {combined_s.strip()[:250]}",
            )

        # 4. Wait & check pidof
        if wait_seconds > 0:
            time.sleep(wait_seconds)
        rc_pid, out_pid, _err_pid = run_cmd(
            [tools.adb_exe, "-s", serial, "shell", "pidof", package],
            timeout=15,
        )
        pids = [tok for tok in out_pid.strip().split() if tok.isdigit()]
        if rc_pid != 0 or not pids:
            return CheckResult(
                f"T4.{apk_key.upper()}.SMOKE",
                apk_key,
                4,
                "FAIL",
                f"Process not running after launch (pidof {package!r} -> {out_pid.strip()!r})",
            )

        # 5. Scan logcat for crashes
        rc_l, out_l, _err_l = run_cmd(
            [tools.adb_exe, "-s", serial, "logcat", "-d", "-t", "400"],
            timeout=20,
        )
        if rc_l == 0:
            crashes = _scan_logcat_crashes(out_l, package, pids)
            if crashes:
                return CheckResult(
                    f"T4.{apk_key.upper()}.SMOKE",
                    apk_key,
                    4,
                    "FAIL",
                    f"Crash in logcat for {package} (pid={pids}): {crashes[0][:200]}",
                )

        return CheckResult(
            f"T4.{apk_key.upper()}.SMOKE",
            apk_key,
            4,
            "PASS",
            f"Device {serial}: installed, launched {component}, alive pid={pids[0]}, 0 logcat crashes",
        )
    finally:
        run_cmd(
            [tools.adb_exe, "-s", serial, "shell", "am", "force-stop", package],
            timeout=15,
        )


def run_tier4(
    kids_dir: str,
    apk_filter: str,
    tools: ToolPaths,
    no_device: bool = False,
    require_device: bool = False,
    adb_serial: Optional[str] = None,
    wait_seconds: float = 3.5,
) -> List[CheckResult]:
    """Execute Tier 4 ADB smoke checks sequentially."""
    apk_keys = resolve_apk_keys(apk_filter)

    if no_device:
        return [
            CheckResult(
                f"T4.{k.upper()}.SMOKE",
                k,
                4,
                "SKIP",
                "Skipped: --no-device",
            )
            for k in apk_keys
        ]

    online = list_online_adb_devices(tools)
    chosen = select_adb_serial(online, adb_serial)

    if chosen is None:
        if adb_serial:
            return [
                CheckResult(
                    "T4.ADB.DEVICE",
                    "shared",
                    4,
                    "FAIL",
                    f"Requested ADB device {adb_serial!r} not online (found: {online})",
                )
            ]
        if require_device:
            return [
                CheckResult(
                    "T4.ADB.DEVICE",
                    "shared",
                    4,
                    "FAIL",
                    "No online ADB device found (--require-device)",
                )
            ]
        return [
            CheckResult(
                f"T4.{k.upper()}.SMOKE",
                k,
                4,
                "SKIP",
                "Skipped: no online ADB device",
            )
            for k in apk_keys
        ]

    results: List[CheckResult] = []
    for k in apk_keys:
        apk_path = os.path.join(kids_dir, APK_FILENAMES[k])
        results.append(_smoke_one_apk(k, apk_path, chosen, tools, wait_seconds))
        gc.collect()
    return results
