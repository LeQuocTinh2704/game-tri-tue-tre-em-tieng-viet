"""
Tier 4 E2E Checks: Sequential ADB device scenarios
(T4.TUX.LAUNCHER, T4.TUX.COLDSTART, T4.TUX.PANELS, T4.TUX.VOICE.TOOLS,
T4.TUX.VOICE.STAMPS, T4.GC.SMOKE, T4.CANDY.SMOKE, T4.FTM.SMOKE,
T4.SHARED.OFFLINE_LAUNCH) with --no-device clean skip and --require-device strict fail.
"""

from __future__ import annotations

import gc
import io
import re
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from e2e_tests import (
    PREFERRED_ADB_SERIAL,
    TUX_BASELINE_BTN_2400,
    TUX_BASELINE_PANEL_W_2400,
)
from e2e_tests.common import (
    CheckResult,
    ToolPaths,
    parse_aapt2_badging,
    resolve_apk_keys,
    resolve_apk_path,
    run_cmd,
)

_CRASH_PATTERNS = (
    "FATAL EXCEPTION",
    "SIGSEGV",
    "UnsatisfiedLinkError",
    "AndroidRuntime: FATAL",
)

_AUDIO_ACTIVE_RE = re.compile(
    r"(?:"
    r"\bstate:\s*(?:ACTIVE|started)\b"
    r"|\bPLAYER_STATE_STARTED\b"
    r"|AudioFlinger[^\n]*\bACTIVE\b"
    r"|\bactive\s*=\s*true\b"
    r"|\bACTIVE\s+AudioTrack\b"
    r"|\bAudioTrack[^\n]*\bACTIVE\b"
    r"|\b[1-9]\d*\s+active\s+tracks?\b"
    r"|\bActive\s+tracks:\s*[1-9]\d*"
    r")"
)


def is_audio_active_output(combined: str) -> bool:
    """Return True iff dumpsys media.audio_flinger / audio shows an active playback state."""
    return bool(_AUDIO_ACTIVE_RE.search(combined or ""))


def run_cmd_bytes(cmd: List[str], timeout: int = 30) -> Tuple[int, bytes, str]:
    """Run a single subprocess sequentially and return raw stdout bytes."""
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return (
            proc.returncode,
            proc.stdout or b"",
            (proc.stderr or b"").decode("utf-8", errors="replace"),
        )
    except subprocess.TimeoutExpired as exc:
        return 124, b"", f"Command timed out after {timeout}s: {' '.join(cmd)} ({exc})"
    except FileNotFoundError as exc:
        return 127, b"", f"Executable not found: {exc}"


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


def parse_tux_launcher_components(output: str) -> List[str]:
    """Extract normalized component names for org.tuxpaint from query-activities or dumpsys."""
    found: List[str] = []
    for m in re.finditer(r"org\.tuxpaint/([A-Za-z0-9_.$]+)", output):
        comp = m.group(1)
        if comp.startswith("."):
            full = "org.tuxpaint" + comp
        elif "." not in comp:
            full = "org.tuxpaint." + comp
        else:
            full = comp
        if full not in found:
            found.append(full)
    return found


def analyze_tux_panels_png(png_bytes: bytes) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Analyze a Tux Paint screencap PNG to measure left/right side panel widths,
    button cell dimensions, and occupied tool slot count (9 slots in 5 rows;
    allows cold-start grayscale btn_off.png strictly in row 3 Undo/Redo slots 6 & 7).
    """
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    try:
        arr = np.asarray(img)
    finally:
        img.close()

    H, W, _ = arr.shape
    if W < 200 or H < 150:
        return False, f"Screenshot too small: {W}x{H}", {"width": W, "height": H}

    # Locate white central canvas span [canvas_x0, canvas_x1] in the upper tool band
    # (0.14*H .. 0.42*H stays above empty white tool-panel tail rows on tall screens).
    spans: List[Tuple[int, int]] = []
    y_samples = np.linspace(int(0.14 * H), int(0.42 * H), num=16, dtype=int)
    for y in y_samples:
        row = arr[int(y)]
        white = (row[:, 0] > 245) & (row[:, 1] > 245) & (row[:, 2] > 245)
        best_len = 0
        best_span: Optional[Tuple[int, int]] = None
        cur_start: Optional[int] = None
        for x in range(W):
            if white[x]:
                if cur_start is None:
                    cur_start = x
            else:
                if cur_start is not None:
                    if x - cur_start > best_len:
                        best_len = x - cur_start
                        best_span = (cur_start, x)
                    cur_start = None
        if cur_start is not None and W - cur_start > best_len:
            best_len = W - cur_start
            best_span = (cur_start, W)
        if best_span is not None and best_len >= W // 4:
            spans.append(best_span)

    if not spans:
        return False, "Could not locate white drawing canvas in screenshot", {"width": W, "height": H}

    canvas_x0 = int(np.median([s[0] for s in spans]))
    canvas_x1 = int(np.median([s[1] for s in spans]))
    left_w = canvas_x0
    right_w = W - canvas_x1
    btn_w = left_w / 2.0

    scale = min(W / 2400.0, H / 1080.0)
    min_panel_w = TUX_BASELINE_PANEL_W_2400 * (W / 2400.0) + 16.0
    min_btn_w = TUX_BASELINE_BTN_2400 * scale + 8.0
    min_btn_h = TUX_BASELINE_BTN_2400 * scale + 8.0

    if left_w < 16 or right_w < 16:
        return (
            False,
            f"Side panel width too small: left_w={left_w}, right_w={right_w}",
            {
                "width": W,
                "height": H,
                "canvas_x0": canvas_x0,
                "canvas_x1": canvas_x1,
                "left_w": left_w,
                "right_w": right_w,
                "btn_w": round(btn_w, 1),
                "btn_h": 0.0,
                "min_panel_w": round(min_panel_w, 1),
                "min_btn_w": round(min_btn_w, 1),
                "min_btn_h": round(min_btn_h, 1),
                "rows": 0,
                "row_bounds": [],
                "occupied_slots": 0,
                "coldstart_undo_redo_slots": 0,
                "occupied_or_undo_redo": 0,
                "gray_slots": 0,
                "extra_row_slots": 0,
            },
        )

    # Analyze left panel tool rows between r_ttools title bar and bottom status/palette area
    panel = arr[:, :left_w, :]
    half = max(1, int(btn_w))
    c0_x0, c0_x1 = min(4, half - 1), max(min(4, half - 1) + 1, half - 4)
    c1_x0, c1_x1 = min(half + 4, left_w - 1), max(min(half + 4, left_w - 1) + 1, left_w - 4)

    r_ttools_h = int(round((40.0 / 48.0) * btn_w))
    y_hdr0 = max(1, int(0.01 * H))
    y_hdr1 = max(y_hdr0 + 2, min(int(0.06 * H), max(y_hdr0 + 2, int(0.65 * r_ttools_h))))
    hdr_active = False
    for y in range(y_hdr0, min(y_hdr1, H)):
        strip = panel[y, c0_x0:c1_x1, :]
        if strip.size == 0:
            continue
        mr = float(np.mean(strip[:, 0]))
        mg = float(np.mean(strip[:, 1]))
        mb = float(np.mean(strip[:, 2]))
        c_std = float(np.mean(np.std(strip, axis=0)))
        c_sat = float(np.mean(np.max(strip, axis=1) - np.min(strip, axis=1)))
        if (mg > mb + 5.0 and mg > mr + 5.0) or (c_sat <= 12.0 and c_std > 10.0):
            hdr_active = True
            break

    if hdr_active:
        # Real Tux Paint draws green r_ttools banner (40/48 * btn_w) immediately above Row 0
        y_top = r_ttools_h
        for y in range(y_hdr0, min(H, int(1.35 * r_ttools_h))):
            strip = panel[y, c0_x0:c1_x1, :]
            if strip.size == 0:
                continue
            mg = float(np.mean(strip[:, 1]))
            mb = float(np.mean(strip[:, 2]))
            mr = float(np.mean(strip[:, 0]))
            if mg > mb + 5.0 and mg > mr + 5.0:
                y_top = y + 1
    else:
        y_top = 0

    # Stop before r_tcolors (drawn at x=0..left_w, y=r_canvas.h where r_colors begins)
    y_bot = int(0.86 * H)
    cx_a = min(canvas_x0 + 16, canvas_x1 - 1)
    cx_b = max(cx_a + 1, canvas_x1 - 16)
    y_scan_start = max(y_top, int(0.42 * H))
    y_canvas_end: Optional[int] = None
    for y in range(y_scan_start, H):
        strip = arr[y, cx_a:cx_b, :]
        if strip.size == 0:
            break
        white_frac = float(
            np.mean((strip[:, 0] > 245) & (strip[:, 1] > 245) & (strip[:, 2] > 245))
        )
        if white_frac < 0.50:
            y_canvas_end = y
            break
    if y_canvas_end is not None and y_canvas_end > y_top + int(btn_w):
        y_bot = min(y_bot, y_canvas_end)
    active_ys: List[int] = []
    for y in range(y_top, y_bot):
        s0 = float(np.mean(np.std(panel[y, c0_x0:c0_x1, :], axis=0)))
        s1 = float(np.mean(np.std(panel[y, c1_x0:c1_x1, :], axis=0)))
        if max(s0, s1) > 10.0:
            active_ys.append(y)

    # Group contiguous active y rows (tolerating up to 3px horizontal gaps inside icons)
    raw_rows: List[Tuple[int, int]] = []
    min_row_h = max(16, int(0.03 * H))
    if active_ys:
        start_y = active_ys[0]
        prev_y = active_ys[0]
        for y in active_ys[1:]:
            if y - prev_y <= 3:
                prev_y = y
            else:
                if prev_y - start_y + 1 >= min_row_h:
                    raw_rows.append((start_y, prev_y + 1))
                start_y = y
                prev_y = y
        if prev_y - start_y + 1 >= min_row_h:
            raw_rows.append((start_y, prev_y + 1))

    # Subdivide merged 0-gap tiled spans (> 1.45 * btn_w) into square btn_w-tall rows
    rows: List[Tuple[int, int]] = []
    step_h = max(1, int(round(btn_w)))
    for sy0, sy1 in raw_rows:
        span_h = sy1 - sy0
        if span_h > 1.45 * btn_w:
            y_cur = sy0
            while y_cur < sy1:
                y_nxt = min(sy1, y_cur + step_h)
                if y_nxt - y_cur >= min_row_h:
                    rows.append((y_cur, y_nxt))
                y_cur += step_h
        else:
            rows.append((sy0, sy1))

    if len(rows) >= 2:
        strides = [rows[i + 1][0] - rows[i][0] for i in range(len(rows) - 1)]
        row_hs = [y1 - y0 for y0, y1 in rows]
        btn_h = float(max(np.median(row_hs), np.median(strides)))
    elif len(rows) == 1:
        btn_h = float(rows[0][1] - rows[0][0])
    else:
        btn_h = 0.0

    # Evaluate cell interiors (15%..85% inset) so button border bevels don't distort stats
    occupied_slots = 0
    coldstart_undo_redo_slots = 0
    gray_slots = 0
    extra_row_slots = 0
    for r_idx, (y0, y1) in enumerate(rows):
        rh = y1 - y0
        iy0 = y0 + max(1, int(0.15 * rh))
        iy1 = max(iy0 + 1, y1 - max(1, int(0.15 * rh)))
        for c_idx, (cx0, cx1) in enumerate(((c0_x0, c0_x1), (c1_x0, c1_x1))):
            cw = cx1 - cx0
            ix0 = cx0 + max(1, int(0.15 * cw))
            ix1 = max(ix0 + 1, cx1 - max(1, int(0.15 * cw)))
            cell = panel[iy0:iy1, ix0:ix1, :]
            c_std = float(np.mean(np.std(cell, axis=(0, 1))))
            c_sat = float(np.mean(np.max(cell, axis=2) - np.min(cell, axis=2)))
            is_occupied = c_std > 10.0 and c_sat > 8.0
            is_gray_btn = (not is_occupied) and c_std > 4.0
            if is_occupied:
                occupied_slots += 1
                if r_idx >= 5 or (r_idx == 4 and c_idx == 1):
                    extra_row_slots += 1
            elif is_gray_btn:
                # At cold start, Tux Paint renders Undo & Redo (row 3, slots 6 & 7) on grayscale btn_off.png
                if r_idx == 3 and c_std > 10.0 and c_sat <= 8.0:
                    coldstart_undo_redo_slots += 1
                else:
                    gray_slots += 1
                    if r_idx >= 5 or (r_idx == 4 and c_idx == 1):
                        extra_row_slots += 1

    occupied_or_undo_redo = occupied_slots + coldstart_undo_redo_slots

    metrics: Dict[str, Any] = {
        "width": W,
        "height": H,
        "canvas_x0": canvas_x0,
        "canvas_x1": canvas_x1,
        "left_w": left_w,
        "right_w": right_w,
        "y_canvas_end": int(y_canvas_end),
        "btn_w": round(btn_w, 1),
        "btn_h": round(btn_h, 1),
        "min_panel_w": round(min_panel_w, 1),
        "min_btn_w": round(min_btn_w, 1),
        "min_btn_h": round(min_btn_h, 1),
        "rows": len(rows),
        "row_bounds": rows,
        "occupied_slots": occupied_slots,
        "coldstart_undo_redo_slots": coldstart_undo_redo_slots,
        "occupied_or_undo_redo": occupied_or_undo_redo,
        "gray_slots": gray_slots,
        "extra_row_slots": extra_row_slots,
    }

    probs: List[str] = []
    if left_w <= min_panel_w:
        probs.append(f"left_w={left_w} <= {min_panel_w:.1f}")
    if right_w <= min_panel_w:
        probs.append(f"right_w={right_w} <= {min_panel_w:.1f}")
    if btn_w <= min_btn_w:
        probs.append(f"btn_w={btn_w:.1f} <= {min_btn_w:.1f}")
    if btn_h <= min_btn_h:
        probs.append(f"btn_h={btn_h:.1f} <= {min_btn_h:.1f}")
    if len(rows) != 5:
        probs.append(f"tool rows={len(rows)} != 5")
    if occupied_or_undo_redo != 9:
        probs.append(f"occupied_or_undo_redo={occupied_or_undo_redo} != 9 (active={occupied_slots}, coldstart_ur={coldstart_undo_redo_slots})")
    if gray_slots > 0 or extra_row_slots > 0:
        probs.append(f"gray_slots={gray_slots}, extra_row_slots={extra_row_slots}")

    if probs:
        return False, "; ".join(probs), metrics
    return (
        True,
        f"left_w={left_w}, right_w={right_w}, btn={btn_w:.0f}x{btn_h:.0f}, 9 tool slots ({occupied_slots} active + {coldstart_undo_redo_slots} coldstart Undo/Redo) in 5 rows, 0 invalid gray slots",
        metrics,
    )


def _smoke_basic_apk(
    check_id: str,
    apk_key: str,
    apk_path: str,
    serial: str,
    tools: ToolPaths,
    wait_seconds: float,
) -> CheckResult:
    if not apk_path or not __import__("os").path.isfile(apk_path):
        return CheckResult(check_id, apk_key, 4, "FAIL", f"Missing APK for ADB smoke: {apk_path}")

    try:
        badging = parse_aapt2_badging(apk_path, tools)
        package = badging["package"]
        activities = badging["launchable_activities"]
        if not package or not activities:
            return CheckResult(
                check_id,
                apk_key,
                4,
                "FAIL",
                f"Invalid badging metadata: package={package!r}, activities={activities}",
            )
        activity = activities[0]
    except Exception as exc:
        return CheckResult(check_id, apk_key, 4, "FAIL", f"aapt2 badging error: {exc}")

    try:
        rc_i, out_i, err_i = run_cmd(
            [tools.adb_exe, "-s", serial, "install", "-r", "-d", apk_path],
            timeout=90,
        )
        if rc_i != 0 or "Success" not in (out_i + err_i):
            return CheckResult(
                check_id,
                apk_key,
                4,
                "FAIL",
                f"adb install failed (rc={rc_i}): {(out_i + ' ' + err_i).strip()[:250]}",
            )

        rc_p, out_p, err_p = run_cmd(
            [tools.adb_exe, "-s", serial, "shell", "pm", "path", package],
            timeout=20,
        )
        if rc_p != 0 or "package:" not in out_p:
            return CheckResult(
                check_id,
                apk_key,
                4,
                "FAIL",
                f"pm path failed for {package}: {(out_p + err_p).strip()[:200]}",
            )

        run_cmd([tools.adb_exe, "-s", serial, "logcat", "-c"], timeout=15)
        component = f"{package}/{activity}"
        rc_s, out_s, err_s = run_cmd(
            [tools.adb_exe, "-s", serial, "shell", "am", "start", "-W", "-n", component],
            timeout=30,
        )
        combined_s = out_s + "\n" + err_s
        if rc_s != 0 or "Error:" in combined_s:
            return CheckResult(
                check_id,
                apk_key,
                4,
                "FAIL",
                f"am start failed for {component}: {combined_s.strip()[:250]}",
            )

        if wait_seconds > 0:
            time.sleep(wait_seconds)
        rc_pid, out_pid, _err_pid = run_cmd(
            [tools.adb_exe, "-s", serial, "shell", "pidof", package],
            timeout=15,
        )
        pids = [tok for tok in out_pid.strip().split() if tok.isdigit()]
        if rc_pid != 0 or not pids:
            return CheckResult(
                check_id,
                apk_key,
                4,
                "FAIL",
                f"Process not running after launch (pidof {package!r} -> {out_pid.strip()!r})",
            )

        rc_l, out_l, _err_l = run_cmd(
            [tools.adb_exe, "-s", serial, "logcat", "-d", "-t", "400"],
            timeout=20,
        )
        if rc_l == 0:
            crashes = _scan_logcat_crashes(out_l, package, pids)
            if crashes:
                return CheckResult(
                    check_id,
                    apk_key,
                    4,
                    "FAIL",
                    f"Crash in logcat for {package} (pid={pids}): {crashes[0][:200]}",
                )

        return CheckResult(
            check_id,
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


def compute_tux_color_y(height: int, panel_metrics: Dict[str, Any]) -> int:
    """Compute tap Y inside Tux Paint's bottom color palette (above r_tuxarea)."""
    tux_y = int(0.93 * height)
    y_canvas_end = panel_metrics.get("y_canvas_end")
    btn_h_est = int(round(float(panel_metrics.get("btn_h") or panel_metrics.get("btn_w") or 120)))
    if isinstance(y_canvas_end, int) and y_canvas_end > 0:
        return min(y_canvas_end + max(20, btn_h_est // 2), tux_y - 30)
    return max(int(0.75 * height), tux_y - max(60, btn_h_est // 2))


def _check_tux_adb_scenarios(
    apk_path: str,
    serial: str,
    tools: ToolPaths,
    wait_seconds: float,
) -> List[CheckResult]:
    import os

    results: List[CheckResult] = []
    if not os.path.isfile(apk_path):
        for cid in (
            "T4.TUX.LAUNCHER",
            "T4.TUX.COLDSTART",
            "T4.TUX.PANELS",
            "T4.TUX.VOICE.TOOLS",
            "T4.TUX.VOICE.STAMPS",
        ):
            results.append(CheckResult(cid, "tux", 4, "FAIL", f"Missing APK: {apk_path}"))
        return results

    package = "org.tuxpaint"
    activity = "org.tuxpaint.tuxpaintActivity"
    try:
        badging = parse_aapt2_badging(apk_path, tools)
        package = badging.get("package") or package
        acts = badging.get("launchable_activities") or []
        if acts:
            activity = acts[0]
    except Exception:
        pass

    # Install once
    rc_i, out_i, err_i = run_cmd(
        [tools.adb_exe, "-s", serial, "install", "-r", "-d", apk_path],
        timeout=90,
    )
    if rc_i != 0 or "Success" not in (out_i + err_i):
        msg_i = f"adb install failed (rc={rc_i}): {(out_i + ' ' + err_i).strip()[:200]}"
        for cid in (
            "T4.TUX.LAUNCHER",
            "T4.TUX.COLDSTART",
            "T4.TUX.PANELS",
            "T4.TUX.VOICE.TOOLS",
            "T4.TUX.VOICE.STAMPS",
        ):
            results.append(CheckResult(cid, "tux", 4, "FAIL", msg_i))
        return results

    # 1. T4.TUX.LAUNCHER
    rc_q, out_q, err_q = run_cmd(
        [
            tools.adb_exe,
            "-s",
            serial,
            "shell",
            "cmd",
            "package",
            "query-activities",
            "--brief",
            "-a",
            "android.intent.action.MAIN",
            "-c",
            "android.intent.category.LAUNCHER",
        ],
        timeout=20,
    )
    if rc_q != 0 or "Unknown command" in (out_q + err_q):
        rc_q, out_q, err_q = run_cmd(
            [tools.adb_exe, "-s", serial, "shell", "dumpsys", "package", package],
            timeout=20,
        )
    comps = parse_tux_launcher_components(out_q)
    if comps == ["org.tuxpaint.tuxpaintActivity"]:
        results.append(
            CheckResult(
                "T4.TUX.LAUNCHER",
                "tux",
                4,
                "PASS",
                f"Device {serial} launcher resolves exclusively to {comps[0]} (ConfigActivity absent)",
            )
        )
    else:
        results.append(
            CheckResult(
                "T4.TUX.LAUNCHER",
                "tux",
                4,
                "FAIL",
                f"Expected sole launcher ['org.tuxpaint.tuxpaintActivity'], got {comps}",
            )
        )

    # 2. T4.TUX.COLDSTART + 3. T4.TUX.PANELS + 4/5. T4.TUX.VOICE.*
    pids: List[str] = []
    panel_metrics: Dict[str, Any] = {}
    try:
        run_cmd([tools.adb_exe, "-s", serial, "logcat", "-c"], timeout=15)
        component = f"{package}/{activity}"
        rc_s, out_s, err_s = run_cmd(
            [tools.adb_exe, "-s", serial, "shell", "am", "start", "-W", "-n", component],
            timeout=30,
        )
        if rc_s != 0 or "Error:" in (out_s + err_s):
            results.append(
                CheckResult("T4.TUX.COLDSTART", "tux", 4, "FAIL", f"am start failed: {(out_s + err_s)[:200]}")
            )
            for cid in ("T4.TUX.PANELS", "T4.TUX.VOICE.TOOLS", "T4.TUX.VOICE.STAMPS"):
                results.append(CheckResult(cid, "tux", 4, "FAIL", "Skipped after coldstart failure"))
            return results

        if wait_seconds > 0:
            time.sleep(max(wait_seconds, 4.0))

        rc_pid, out_pid, _ = run_cmd(
            [tools.adb_exe, "-s", serial, "shell", "pidof", package],
            timeout=15,
        )
        pids = [tok for tok in out_pid.strip().split() if tok.isdigit()]
        rc_l, out_l, _ = run_cmd(
            [tools.adb_exe, "-s", serial, "logcat", "-d", "-t", "400"],
            timeout=20,
        )
        crashes = _scan_logcat_crashes(out_l, package, pids) if rc_l == 0 else []
        if not pids or crashes:
            results.append(
                CheckResult(
                    "T4.TUX.COLDSTART",
                    "tux",
                    4,
                    "FAIL",
                    f"pid={pids}, crashes={crashes[:2]}",
                )
            )
        else:
            results.append(
                CheckResult(
                    "T4.TUX.COLDSTART",
                    "tux",
                    4,
                    "PASS",
                    f"Cold launch {component} alive pid={pids[0]}, 0 logcat crashes",
                )
            )

        # T4.TUX.PANELS
        rc_sc, png_bytes, err_sc = run_cmd_bytes(
            [tools.adb_exe, "-s", serial, "exec-out", "screencap", "-p"],
            timeout=20,
        )
        if rc_sc != 0 or not png_bytes.startswith(b"\x89PNG"):
            results.append(
                CheckResult("T4.TUX.PANELS", "tux", 4, "FAIL", f"screencap failed (rc={rc_sc}): {err_sc[:150]}")
            )
        else:
            ok_pan, msg_pan, panel_metrics = analyze_tux_panels_png(png_bytes)
            results.append(
                CheckResult("T4.TUX.PANELS", "tux", 4, "PASS" if ok_pan else "FAIL", msg_pan, panel_metrics)
            )

        # Derive tap coordinates from measured panel geometry or fallback 2400x1080
        W = int(panel_metrics.get("width", 2400))
        H = int(panel_metrics.get("height", 1080))
        left_w = int(panel_metrics.get("left_w", 240))
        right_w = int(panel_metrics.get("right_w", 240))
        rows = panel_metrics.get("row_bounds") or [(int(0.1 * H), int(0.2 * H)), (int(0.22 * H), int(0.32 * H))]
        r0_y = (rows[0][0] + rows[0][1]) // 2
        r0_c0_x = max(10, left_w // 4)
        r0_c1_x = max(20, (3 * left_w) // 4)
        color_x = max(left_w + 20, W // 3)
        tux_y = int(0.93 * H)
        color_y = compute_tux_color_y(H, panel_metrics)
        opt_x = max(W - right_w // 2, W - 80)
        opt_y = r0_y
        tux_x = max(20, left_w // 2)

        def _check_audio_active() -> Tuple[bool, str]:
            rc_af, out_af, _ = run_cmd(
                [tools.adb_exe, "-s", serial, "shell", "dumpsys", "media.audio_flinger"],
                timeout=15,
            )
            rc_au, out_au, _ = run_cmd(
                [tools.adb_exe, "-s", serial, "shell", "dumpsys", "audio"],
                timeout=15,
            )
            combined = (out_af or "") + "\n" + (out_au or "")
            active = is_audio_active_output(combined)
            return active, combined[:200]

        # T4.TUX.VOICE.TOOLS — tap and check _check_audio_active() independently per target
        voice_targets = [
            ("tool", r0_c0_x, r0_y),
            ("option", opt_x, opt_y),
            ("color", color_x, color_y),
        ]
        target_audio: Dict[str, bool] = {}
        for tname, tx, ty in voice_targets:
            run_cmd([tools.adb_exe, "-s", serial, "shell", "input", "tap", str(tx), str(ty)], timeout=10)
            if wait_seconds > 0:
                time.sleep(0.35)
            ok_t, _ = _check_audio_active()
            target_audio[tname] = ok_t
            if wait_seconds > 0:
                time.sleep(0.9)
        ok_aud_t = all(target_audio.values())
        rc_lt, out_lt, _ = run_cmd([tools.adb_exe, "-s", serial, "logcat", "-d", "-t", "200"], timeout=15)
        crash_t = _scan_logcat_crashes(out_lt, package, pids) if rc_lt == 0 else []
        if ok_aud_t and not crash_t:
            results.append(
                CheckResult("T4.TUX.VOICE.TOOLS", "tux", 4, "PASS", f"Tool/option/color taps each triggered active audio playback ({target_audio}) with 0 crashes")
            )
        else:
            results.append(
                CheckResult("T4.TUX.VOICE.TOOLS", "tux", 4, "FAIL", f"audio_targets={target_audio}, crashes={crash_t[:2]}")
            )

        # T4.TUX.VOICE.STAMPS
        for tx, ty in ((r0_c1_x, r0_y), (opt_x, opt_y), (tux_x, tux_y)):
            run_cmd([tools.adb_exe, "-s", serial, "shell", "input", "tap", str(tx), str(ty)], timeout=10)
        if wait_seconds > 0:
            time.sleep(0.5)
        ok_aud_s, _ = _check_audio_active()
        rc_ls, out_ls, _ = run_cmd([tools.adb_exe, "-s", serial, "logcat", "-d", "-t", "200"], timeout=15)
        crash_s = _scan_logcat_crashes(out_ls, package, pids) if rc_ls == 0 else []
        if ok_aud_s and not crash_s:
            results.append(
                CheckResult("T4.TUX.VOICE.STAMPS", "tux", 4, "PASS", "Stamp + r_tuxarea taps triggered active voice playback with 0 crashes")
            )
        else:
            results.append(
                CheckResult("T4.TUX.VOICE.STAMPS", "tux", 4, "FAIL", f"audio_active={ok_aud_s}, crashes={crash_s[:2]}")
            )
    finally:
        run_cmd([tools.adb_exe, "-s", serial, "shell", "am", "force-stop", package], timeout=15)

    return results


def _skipped_tier4_results(apk_keys: List[str], reason: str) -> List[CheckResult]:
    res: List[CheckResult] = []
    for k in apk_keys:
        if k == "tux":
            for cid in (
                "T4.TUX.LAUNCHER",
                "T4.TUX.COLDSTART",
                "T4.TUX.PANELS",
                "T4.TUX.VOICE.TOOLS",
                "T4.TUX.VOICE.STAMPS",
            ):
                res.append(CheckResult(cid, "tux", 4, "SKIP", reason))
        elif k == "gcompris":
            res.append(CheckResult("T4.GC.SMOKE", "gcompris", 4, "SKIP", reason))
        elif k == "candy":
            res.append(CheckResult("T4.CANDY.SMOKE", "candy", 4, "SKIP", reason))
        elif k == "ftm":
            res.append(CheckResult("T4.FTM.SMOKE", "ftm", 4, "SKIP", reason))
    if len(apk_keys) > 1:
        res.append(CheckResult("T4.SHARED.OFFLINE_LAUNCH", "shared", 4, "SKIP", reason))
    return res


def run_tier4(
    kids_dir: str,
    apk_filter: str,
    tools: ToolPaths,
    no_device: bool = False,
    require_device: bool = False,
    adb_serial: Optional[str] = None,
    wait_seconds: float = 3.5,
    gcompris_apk: Optional[str] = None,
) -> List[CheckResult]:
    """Execute Tier 4 ADB scenarios sequentially."""
    apk_keys = resolve_apk_keys(apk_filter)

    if no_device:
        return _skipped_tier4_results(apk_keys, "Skipped: --no-device")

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
        return _skipped_tier4_results(apk_keys, "Skipped: no online ADB device")

    results: List[CheckResult] = []
    smoke_passes: List[str] = []
    smoke_fails: List[str] = []

    for k in apk_keys:
        apk_path = resolve_apk_path(kids_dir, k, gcompris_apk=gcompris_apk)
        if k == "tux":
            tux_res = _check_tux_adb_scenarios(apk_path, chosen, tools, wait_seconds)
            results.extend(tux_res)
            cold = next((r for r in tux_res if r.check_id == "T4.TUX.COLDSTART"), None)
            if cold and cold.status == "PASS":
                smoke_passes.append("tux")
            else:
                smoke_fails.append("tux")
        elif k == "gcompris":
            r = _smoke_basic_apk("T4.GC.SMOKE", "gcompris", apk_path, chosen, tools, wait_seconds)
            results.append(r)
            (smoke_passes if r.status == "PASS" else smoke_fails).append("gcompris")
        elif k == "candy":
            r = _smoke_basic_apk("T4.CANDY.SMOKE", "candy", apk_path, chosen, tools, wait_seconds)
            results.append(r)
            (smoke_passes if r.status == "PASS" else smoke_fails).append("candy")
        elif k == "ftm":
            r = _smoke_basic_apk("T4.FTM.SMOKE", "ftm", apk_path, chosen, tools, wait_seconds)
            results.append(r)
            (smoke_passes if r.status == "PASS" else smoke_fails).append("ftm")
        gc.collect()

    if len(apk_keys) > 1:
        if smoke_fails:
            results.append(
                CheckResult(
                    "T4.SHARED.OFFLINE_LAUNCH",
                    "shared",
                    4,
                    "FAIL",
                    f"Multi-app offline launch failures on {smoke_fails} (passed={smoke_passes})",
                )
            )
        else:
            results.append(
                CheckResult(
                    "T4.SHARED.OFFLINE_LAUNCH",
                    "shared",
                    4,
                    "PASS",
                    f"All {len(smoke_passes)} apps ({smoke_passes}) launched offline cleanly with 0 crashes",
                )
            )
    return results
