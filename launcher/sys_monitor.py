"""Lightweight system-resource & crash-cause diagnostic monitor for FF7FS PC emulator.

Runs alongside the Android emulator (emulator-5558 / FF7FS_API35), sampling host RAM,
host commit/pagefile, host GPU VRAM (dedicated + shared + 3D utilization via Windows PDH),
QEMU process memory, Android guest RAM/swap, and game process RSS every 5 seconds with
minimal overhead (<0.2% CPU).

When the game crashes inside Android or the emulator exits, automatically inspects:
  - QEMU / emulator exit code
  - Windows Event Log (Display TDR 4101, Resource-Exhaustion 2004, App Error 1000, WER 1001)
  - New crash dumps in Windows LiveKernelReports/WATCHDOG and AndroidEmulator crash DB
  - Emulator stdout/stderr logs (VK_ERROR_DEVICE_LOST, VK_ERROR_OUT_OF_DEVICE_MEMORY, VK_TIMEOUT, etc.)
  - Android logcat / lmkd / tombstones / ff7fs_lua.log (when Android app crashes while emulator stays up)

Writes:
  - <logs>/diagnostics.log        (rolling timeline + session peak summary + cause verdict)
  - <logs>/last_crash_report.txt  (detailed report whenever an abnormal exit or crash is detected)
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import datetime as dt
import glob
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# ---------------------------------------------------------------------------
# Win32 / PDH helpers (zero third-party dependencies)
# ---------------------------------------------------------------------------

kernel32 = ctypes.windll.kernel32
psapi = ctypes.windll.psapi
pdh = ctypes.windll.pdh

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
STILL_ACTIVE = 259
PDH_FMT_DOUBLE = 0x00000200
PDH_MORE_DATA = 0x800007D2
CREATE_NO_WINDOW = 0x08000000


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wt.DWORD),
        ("dwMemoryLoad", wt.DWORD),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD),
        ("PageFaultCount", wt.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


class PDH_FMT_COUNTERVALUE(ctypes.Structure):
    _fields_ = [
        ("CStatus", wt.DWORD),
        ("_pad", wt.DWORD),
        ("doubleValue", ctypes.c_double),
    ]


class PDH_FMT_COUNTERVALUE_ITEM_W(ctypes.Structure):
    _fields_ = [
        ("szName", wt.LPWSTR),
        ("FmtValue", PDH_FMT_COUNTERVALUE),
    ]


def host_memory_mb() -> dict[str, int]:
    ms = MEMORYSTATUSEX(dwLength=ctypes.sizeof(MEMORYSTATUSEX))
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
        return {}
    mb = 1024 * 1024
    return {
        "ram_total_mb": int(ms.ullTotalPhys // mb),
        "ram_avail_mb": int(ms.ullAvailPhys // mb),
        "ram_load_pct": int(ms.dwMemoryLoad),
        "commit_total_mb": int(ms.ullTotalPageFile // mb),
        "commit_avail_mb": int(ms.ullAvailPageFile // mb),
    }


def open_process_handle(pid: int) -> int:
    if not pid:
        return 0
    return int(kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid)) or 0)


def close_handle(handle: int) -> None:
    if handle:
        kernel32.CloseHandle(handle)


def handle_status(handle: int) -> tuple[bool, int | None]:
    """Return (is_running, exit_code_or_None) using a held process handle so exit codes survive process death."""
    if not handle:
        return False, None
    code = wt.DWORD(0)
    if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
        return False, None
    if code.value == STILL_ACTIVE:
        return True, None
    return False, int(code.value)


def handle_memory_mb(handle: int) -> tuple[int, int]:
    """Return (working_set_mb, private_mb) for a held handle, or (0, 0) on failure."""
    if not handle:
        return 0, 0
    pmc = PROCESS_MEMORY_COUNTERS_EX(cb=ctypes.sizeof(PROCESS_MEMORY_COUNTERS_EX))
    if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
        return 0, 0
    mb = 1024 * 1024
    return int(pmc.WorkingSetSize // mb), int(pmc.PrivateUsage // mb)


class GpuPdhSampler:
    def __init__(self) -> None:
        self.q = ctypes.c_void_p()
        self.ok = False
        self.counters: dict[str, ctypes.c_void_p] = {}
        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.q)) != 0:
            return
        specs = {
            "ded": r"\GPU Adapter Memory(*)\Dedicated Usage",
            "shr": r"\GPU Adapter Memory(*)\Shared Usage",
            "com": r"\GPU Adapter Memory(*)\Total Committed",
            "u3d": r"\GPU Engine(*engtype_3D)\Utilization Percentage",
            "pded": r"\GPU Process Memory(*)\Dedicated Usage",
            "pshr": r"\GPU Process Memory(*)\Shared Usage",
        }
        for key, path in specs.items():
            c = ctypes.c_void_p()
            if pdh.PdhAddEnglishCounterW(self.q, path, 0, ctypes.byref(c)) == 0:
                self.counters[key] = c
        if self.counters:
            pdh.PdhCollectQueryData(self.q)
            self.ok = True

    def _read_array(self, key: str) -> list[tuple[str, float]]:
        c = self.counters.get(key)
        if not c:
            return []
        buf_size = wt.DWORD(0)
        item_count = wt.DWORD(0)
        rc = pdh.PdhGetFormattedCounterArrayW(
            c, PDH_FMT_DOUBLE, ctypes.byref(buf_size), ctypes.byref(item_count), None
        )
        if (rc & 0xFFFFFFFF) != PDH_MORE_DATA or buf_size.value == 0:
            return []
        buf = ctypes.create_string_buffer(buf_size.value)
        rc = pdh.PdhGetFormattedCounterArrayW(
            c, PDH_FMT_DOUBLE, ctypes.byref(buf_size), ctypes.byref(item_count), buf
        )
        if rc != 0:
            return []
        arr = ctypes.cast(buf, ctypes.POINTER(PDH_FMT_COUNTERVALUE_ITEM_W))
        out = []
        for i in range(item_count.value):
            if arr[i].FmtValue.CStatus == 0:
                out.append((arr[i].szName or "", float(arr[i].FmtValue.doubleValue)))
        return out

    def sample(self, qemu_pid: int | None) -> dict[str, float]:
        if not self.ok:
            return {}
        if pdh.PdhCollectQueryData(self.q) != 0:
            return {}
        mb = 1024.0 * 1024.0
        ded = sum(v for _, v in self._read_array("ded")) / mb
        shr = sum(v for _, v in self._read_array("shr")) / mb
        com = sum(v for _, v in self._read_array("com")) / mb
        u3d = min(100.0, sum(v for _, v in self._read_array("u3d")))
        q_ded = 0.0
        q_shr = 0.0
        if qemu_pid:
            tag = f"pid_{qemu_pid}_"
            q_ded = sum(v for n, v in self._read_array("pded") if tag in n) / mb
            q_shr = sum(v for n, v in self._read_array("pshr") if tag in n) / mb
        return {
            "gpu_ded_mb": round(ded, 1),
            "gpu_shr_mb": round(shr, 1),
            "gpu_com_mb": round(com, 1),
            "gpu_3d_pct": round(u3d, 1),
            "qemu_gpu_ded_mb": round(q_ded, 1),
            "qemu_gpu_shr_mb": round(q_shr, 1),
        }

    def close(self) -> None:
        if self.q:
            pdh.PdhCloseQuery(self.q)
            self.q = ctypes.c_void_p()


# ---------------------------------------------------------------------------
# Process & ADB helpers
# ---------------------------------------------------------------------------

def run_hidden(cmd: list[str], timeout: float = 4.0) -> str:
    try:
        r = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        return r.stdout or ""
    except Exception:
        return ""


def find_qemu_pid(avd_name: str, serial_port: str) -> int | None:
    """Locate the qemu-system-x86_64 process belonging ONLY to our AVD/port."""
    ps_cmd = (
        "Get-CimInstance Win32_Process -Filter \"Name like 'qemu%'\" | "
        "ForEach-Object { \"$($_.ProcessId)|$($_.CommandLine)\" }"
    )
    out = run_hidden(["powershell", "-NoProfile", "-Command", ps_cmd], timeout=5.0)
    for line in out.splitlines():
        if "|" not in line:
            continue
        pid_s, cmdline = line.split("|", 1)
        if avd_name in cmdline or f"-port {serial_port}" in cmdline or f"port={serial_port}" in cmdline:
            try:
                return int(pid_s.strip())
            except ValueError:
                pass
    return None


def sample_android_guest(adb: str, serial: str, pkg: str) -> dict[str, object]:
    """Single lightweight adb shell call returning guest RAM, game PID/RSS, and last Lua perf line."""
    shell_cmd = (
        "awk '/MemAvailable:|SwapFree:|MemTotal:/{printf \"%s%s \", $1, $2}' /proc/meminfo; "
        "echo ''; "
        f"p=$(pidof {pkg} 2>/dev/null | awk '{{print $1}}'); "
        "echo \"GPID=$p\"; "
        "if [ -n \"$p\" ]; then awk '/VmRSS:|VmSwap:/{printf \"%s%s \", $1, $2}' /proc/$p/status 2>/dev/null; fi; "
        "echo ''; "
        f"tail -n 1 /data/user/0/{pkg}/files/ff7fs_lua.log 2>/dev/null || true"
    )
    out = run_hidden([adb, "-s", serial, "shell", shell_cmd], timeout=2.5)
    if not out.strip():
        return {"online": False}
    lines = out.splitlines()
    res: dict[str, object] = {"online": True}
    if lines:
        for key, field in (("MemAvailable:", "guest_avail_mb"), ("SwapFree:", "guest_swap_free_mb"), ("MemTotal:", "guest_total_mb")):
            m = re.search(rf"{key}(\d+)", lines[0])
            if m:
                res[field] = int(m.group(1)) // 1024
    if len(lines) >= 2 and lines[1].startswith("GPID="):
        gpid = lines[1].split("=", 1)[1].strip()
        res["game_pid"] = int(gpid) if gpid.isdigit() else 0
    if len(lines) >= 3:
        m = re.search(r"VmRSS:(\d+)", lines[2])
        if m:
            res["game_rss_mb"] = int(m.group(1)) // 1024
        m2 = re.search(r"VmSwap:(\d+)", lines[2])
        if m2:
            res["game_swap_mb"] = int(m2.group(1)) // 1024
    if len(lines) >= 4 and lines[3].strip():
        res["last_lua"] = lines[3].strip()[:140]
    return res


def collect_android_crash_details(adb: str, serial: str, pkg: str) -> str:
    """Collect logcat fatal/oom lines, lmkd kills, latest tombstone header, and ff7fs_lua.log tail."""
    parts: list[str] = []
    logcat = run_hidden(
        [
            adb, "-s", serial, "shell",
            f"logcat -d -t 250 | grep -iE 'FATAL|SIGSEGV|SIGABRT|SIGBUS|lowmemorykiller|lmkd|OutOfMemory|ANR in|WIN DEATH|Process {pkg}|died|Force finishing' | tail -n 40",
        ],
        timeout=5.0,
    )
    if logcat.strip():
        parts.append("--- Android logcat (fatal / lmkd / crash) ---\n" + logcat.strip())

    tomb = run_hidden(
        [
            adb, "-s", serial, "shell",
            "t=$(ls -t /data/tombstones/tombstone_* 2>/dev/null | head -n 1); "
            "if [ -n \"$t\" ]; then echo \"FILE=$t\"; stat -c '%y' \"$t\" 2>/dev/null; head -n 35 \"$t\" 2>/dev/null; fi",
        ],
        timeout=4.0,
    )
    if tomb.strip():
        parts.append("--- Latest Android tombstone ---\n" + tomb.strip())

    lua_tail = run_hidden(
        [adb, "-s", serial, "shell", f"tail -n 20 /data/user/0/{pkg}/files/ff7fs_lua.log 2>/dev/null || true"],
        timeout=3.0,
    )
    if lua_tail.strip():
        parts.append("--- Last ff7fs_lua.log lines ---\n" + lua_tail.strip())

    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Post-mortem Windows & Emulator Log Analysis
# ---------------------------------------------------------------------------

def collect_windows_events(since_ts: float) -> list[dict[str, str]]:
    """Query Windows Event Log for GPU TDR, RAM exhaustion, and App Crash events since session start."""
    since_iso = dt.datetime.fromtimestamp(max(0, since_ts - 15)).strftime("%Y-%m-%dT%H:%M:%S")
    ps_script = f"""
$start = [datetime]::Parse('{since_iso}')
$out = @()
$queries = @(
    @{{LogName='System'; Id=@(4101, 2004, 1001); StartTime=$start}},
    @{{LogName='Application'; Id=@(1000, 1001); StartTime=$start}}
)
foreach ($q in $queries) {{
    try {{
        $evts = Get-WinEvent -FilterHashtable $q -MaxEvents 25 -ErrorAction SilentlyContinue
        foreach ($e in $evts) {{
            $msg = ($e.Message -replace "[\\r\\n]+", " ").Trim()
            if ($msg.Length -gt 320) {{ $msg = $msg.Substring(0, 320) }}
            if ($e.Id -in 4101, 2004 -or $msg -match 'qemu|emulator|vulkan|amdxn|amdwddmg|LiveKernelEvent|141|117|gfxstream|OpenGL') {{
                $out += "$($e.TimeCreated.ToString('HH:mm:ss'))|$($e.LogName)|$($e.ProviderName)|$($e.Id)|$msg"
            }}
        }}
    }} catch {{}}
}}
$out -join "`n"
"""
    raw = run_hidden(["powershell", "-NoProfile", "-Command", ps_script], timeout=8.0)
    events: list[dict[str, str]] = []
    for line in raw.splitlines():
        cols = line.split("|", 4)
        if len(cols) == 5:
            events.append({
                "time": cols[0], "log": cols[1], "provider": cols[2],
                "id": cols[3], "msg": cols[4],
            })
    return events


def find_new_dumps(since_ts: float) -> list[str]:
    """Find new GPU watchdog or Android emulator crash dumps written during this session."""
    patterns = [
        r"C:\Windows\LiveKernelReports\WATCHDOG\*.dmp",
        os.path.expandvars(r"%LOCALAPPDATA%\Temp\AndroidEmulator\emu-crash-*.db\reports\*.dmp"),
        os.path.expandvars(r"%LOCALAPPDATA%\Temp\AndroidEmulator\*.dmp"),
    ]
    found: list[str] = []
    for pat in patterns:
        for p in glob.glob(pat):
            try:
                st = os.stat(p)
                if st.st_mtime >= since_ts - 5:
                    ts = dt.datetime.fromtimestamp(st.st_mtime).strftime("%H:%M:%S")
                    found.append(f"{p} ({st.st_size // 1024} KB at {ts})")
            except OSError:
                pass
    return found


def scan_emulator_logs(log_dir: Path) -> tuple[list[str], list[str]]:
    """Return (error_signatures, last_lines) from emulator_out.log and emulator_err.log."""
    sig_re = re.compile(
        r"VK_ERROR_[A-Z_]+|VK_TIMEOUT|Qsri fence|Out of memory|OOM|failed to allocate|"
        r"device lost|fatal|crash|segfault|abort|ASSERT|ERROR\s*\|",
        re.IGNORECASE,
    )
    sigs: list[str] = []
    tails: list[str] = []
    for fname in ("emulator_err.log", "emulator_out.log"):
        p = log_dir / fname
        if not p.is_file():
            continue
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        tail = lines[-25:]
        if tail:
            tails.append(f"[{fname} tail]\n" + "\n".join(tail[-15:]))
        for ln in lines[-200:]:
            if sig_re.search(ln):
                sigs.append(f"[{fname}] {ln.strip()[:220]}")
    return sigs[-20:], tails


def diagnose_cause(
    emu_exit: int | None,
    qemu_exit: int | None,
    app_crashed_inside: bool,
    android_crash_text: str,
    win_events: list[dict[str, str]],
    new_dumps: list[str],
    emu_sigs: list[str],
    peaks: dict[str, float],
) -> tuple[str, list[str]]:
    reasons: list[str] = []
    joined_sigs = "\n".join(emu_sigs).lower()
    joined_evts = "\n".join(f"{e['provider']} {e['id']} {e['msg']}" for e in win_events).lower()
    joined_android = android_crash_text.lower()

    has_tdr = (
        any(e["id"] == "4101" for e in win_events)
        or "livekernelevent" in joined_evts
        or any("watchdog" in d.lower() for d in new_dumps)
        or "vk_error_device_lost" in joined_sigs
        or "vk_timeout" in joined_sigs
        or "qsri fence" in joined_sigs
    )
    has_vram_oom = (
        "vk_error_out_of_device_memory" in joined_sigs
        or "vk_error_out_of_host_memory" in joined_sigs
        or "failed to allocate" in joined_sigs
    )
    has_host_oom = (
        any(e["id"] == "2004" for e in win_events)
        or peaks.get("min_host_ram_avail_mb", 99999) < 512
        or peaks.get("min_host_commit_avail_mb", 99999) < 1024
    )
    has_android_oom = (
        "lmkd" in joined_android
        or "lowmemorykiller" in joined_android
        or "outofmemory" in joined_android
        or peaks.get("min_guest_avail_mb", 99999) < 120
    )

    if has_tdr:
        reasons.append("The graphics driver hung or restarted (GPU TDR / Vulkan DEVICE_LOST or fence timeout).")
    if has_vram_oom:
        reasons.append("The emulator ran out of graphics memory (VRAM / Vulkan allocation).")
    if has_host_oom:
        reasons.append(
            f"Windows RAM or page file reached its limit (min free RAM={peaks.get('min_host_ram_avail_mb', 0):.0f}MB, "
            f"min free commit={peaks.get('min_host_commit_avail_mb', 0):.0f}MB)."
        )
    if has_android_oom and app_crashed_inside:
        reasons.append(f"Android killed the game for lack of guest RAM (min MemAvailable={peaks.get('min_guest_avail_mb', 0):.0f}MB).")
    if app_crashed_inside and not has_android_oom:
        reasons.append("The game (FF7FS) closed inside Android (native SIGSEGV/SIGABRT crash or exception; see logcat/tombstone below).")

    abnormal_exit = (emu_exit not in (None, 0)) or (qemu_exit not in (None, 0))
    has_app_err = any(e["id"] == "1000" for e in win_events) or any("emu-crash" in d.lower() for d in new_dumps)
    if abnormal_exit or has_app_err:
        reasons.append(
            f"The emulator process exited abnormally (emulator_exit={emu_exit}, qemu_exit={qemu_exit})."
        )

    if has_tdr:
        verdict = "GPU_DRIVER_TDR"
    elif has_vram_oom:
        verdict = "GPU_VRAM_EXHAUSTED"
    elif has_host_oom:
        verdict = "HOST_RAM_EXHAUSTED"
    elif has_android_oom and app_crashed_inside:
        verdict = "ANDROID_OOM_KILL"
    elif app_crashed_inside:
        verdict = "ANDROID_APP_CRASH"
    elif abnormal_exit or has_app_err:
        verdict = "EMULATOR_NATIVE_CRASH"
    else:
        verdict = "NORMAL_EXIT"
        reasons.append("Normal exit: no signs of low RAM, low VRAM, GPU driver reset (TDR) or crash.")

    return verdict, reasons


# ---------------------------------------------------------------------------
# Main monitoring loop
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--emu-pid", type=int, required=True, help="PID of emulator.exe launched by iniciar.ps1")
    ap.add_argument("--adb", required=True, help="Path to adb.exe")
    ap.add_argument("--serial", default="emulator-5558")
    ap.add_argument("--avd", default="FF7FS_API35")
    ap.add_argument("--pkg", default="com.square_enix.android_googleplay.ff7fsww")
    ap.add_argument("--logs", required=True, help="Path to the userdata/logs directory")
    ap.add_argument("--interval", type=float, default=5.0)
    args = ap.parse_args()

    log_dir = Path(args.logs)
    log_dir.mkdir(parents=True, exist_ok=True)
    diag_path = log_dir / "diagnostics.log"
    crash_path = log_dir / "last_crash_report.txt"

    serial_port = args.serial.split("-")[-1] if "-" in args.serial else "5558"
    start_ts = time.time()
    start_str = dt.datetime.fromtimestamp(start_ts).strftime("%Y-%m-%d %H:%M:%S")

    gpu = GpuPdhSampler()
    emu_handle = open_process_handle(args.emu_pid)
    qemu_pid: int | None = None
    qemu_handle = 0
    qemu_exit: int | None = None
    emu_exit: int | None = None

    game_seen_pid = 0
    app_crashed_inside = False
    android_crash_text = ""

    peaks: dict[str, float] = {
        "min_host_ram_avail_mb": 999999.0,
        "min_host_commit_avail_mb": 999999.0,
        "max_gpu_ded_mb": 0.0,
        "max_gpu_shr_mb": 0.0,
        "max_gpu_com_mb": 0.0,
        "max_gpu_3d_pct": 0.0,
        "max_qemu_ws_mb": 0.0,
        "max_qemu_priv_mb": 0.0,
        "max_qemu_gpu_ded_mb": 0.0,
        "max_qemu_gpu_shr_mb": 0.0,
        "min_guest_avail_mb": 999999.0,
        "max_game_rss_mb": 0.0,
    }
    recent_samples: list[str] = []

    def write_diag(line: str) -> None:
        with diag_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    write_diag("")
    write_diag("=" * 96)
    write_diag(f"[{start_str}] FF7FS Session Diagnostics Started (emu_pid={args.emu_pid}, serial={args.serial})")
    write_diag("=" * 96)

    try:
        while True:
            emu_alive, emu_code = handle_status(emu_handle)
            if qemu_pid is None and emu_alive:
                qemu_pid = find_qemu_pid(args.avd, serial_port)
                if qemu_pid:
                    qemu_handle = open_process_handle(qemu_pid)
                    write_diag(f"[{dt.datetime.now().strftime('%H:%M:%S')}] Attached to qemu-system-x86_64 pid={qemu_pid}")

            q_alive, q_code = handle_status(qemu_handle) if qemu_handle else (False, None)
            if not emu_alive and emu_code is not None:
                emu_exit = emu_code
            if qemu_handle and not q_alive and q_code is not None:
                qemu_exit = q_code

            now_s = dt.datetime.now().strftime("%H:%M:%S")
            hm = host_memory_mb()
            gm = gpu.sample(qemu_pid)
            q_ws, q_priv = handle_memory_mb(qemu_handle) if (qemu_handle and q_alive) else (0, 0)
            guest = sample_android_guest(args.adb, args.serial, args.pkg) if (emu_alive or q_alive) else {"online": False}

            # Update session peaks
            if hm:
                peaks["min_host_ram_avail_mb"] = min(peaks["min_host_ram_avail_mb"], hm["ram_avail_mb"])
                peaks["min_host_commit_avail_mb"] = min(peaks["min_host_commit_avail_mb"], hm["commit_avail_mb"])
            if gm:
                peaks["max_gpu_ded_mb"] = max(peaks["max_gpu_ded_mb"], gm["gpu_ded_mb"])
                peaks["max_gpu_shr_mb"] = max(peaks["max_gpu_shr_mb"], gm["gpu_shr_mb"])
                peaks["max_gpu_com_mb"] = max(peaks["max_gpu_com_mb"], gm["gpu_com_mb"])
                peaks["max_gpu_3d_pct"] = max(peaks["max_gpu_3d_pct"], gm["gpu_3d_pct"])
                peaks["max_qemu_gpu_ded_mb"] = max(peaks["max_qemu_gpu_ded_mb"], gm["qemu_gpu_ded_mb"])
                peaks["max_qemu_gpu_shr_mb"] = max(peaks["max_qemu_gpu_shr_mb"], gm["qemu_gpu_shr_mb"])
            if q_ws:
                peaks["max_qemu_ws_mb"] = max(peaks["max_qemu_ws_mb"], q_ws)
                peaks["max_qemu_priv_mb"] = max(peaks["max_qemu_priv_mb"], q_priv)
            if guest.get("online"):
                if "guest_avail_mb" in guest:
                    peaks["min_guest_avail_mb"] = min(peaks["min_guest_avail_mb"], float(guest["guest_avail_mb"]))
                if "game_rss_mb" in guest:
                    peaks["max_game_rss_mb"] = max(peaks["max_game_rss_mb"], float(guest["game_rss_mb"]))

            # Format compact telemetry line
            parts = [
                f"[{now_s}]",
                f"HOST_RAM={hm.get('ram_avail_mb', '?')}/{hm.get('ram_total_mb', '?')}MB_free(load={hm.get('ram_load_pct', '?')}%)",
                f"COMMIT_FREE={hm.get('commit_avail_mb', '?')}MB",
            ]
            if gm:
                parts.append(
                    f"GPU_DED={gm['gpu_ded_mb']:.0f}MB GPU_SHR={gm['gpu_shr_mb']:.0f}MB "
                    f"GPU_3D={gm['gpu_3d_pct']:.0f}% QEMU_GPU={gm['qemu_gpu_ded_mb']:.0f}d/{gm['qemu_gpu_shr_mb']:.0f}sMB"
                )
            if q_ws:
                parts.append(f"QEMU_RAM={q_ws}ws/{q_priv}privMB")
            if guest.get("online"):
                gpid = int(guest.get("game_pid", 0))
                parts.append(
                    f"ANDROID_FREE={guest.get('guest_avail_mb', '?')}MB "
                    f"GAME_PID={gpid} GAME_RSS={guest.get('game_rss_mb', 0)}MB"
                )
                if "last_lua" in guest:
                    parts.append(f"LUA=({guest['last_lua']})")

                # Detect game crash inside still-running Android
                if gpid > 0:
                    game_seen_pid = gpid
                elif game_seen_pid > 0 and not app_crashed_inside:
                    app_crashed_inside = True
                    write_diag(f"[{now_s}] ALERT: Game process {args.pkg} (prev pid={game_seen_pid}) disappeared while emulator is still running! Capturing Android crash details...")
                    android_crash_text = collect_android_crash_details(args.adb, args.serial, args.pkg)

            line = " | ".join(parts)
            write_diag(line)
            recent_samples.append(line)
            if len(recent_samples) > 15:
                recent_samples.pop(0)

            if not emu_alive and not q_alive:
                break

            time.sleep(args.interval)

        # Post-mortem collection after emulator exits
        time.sleep(1.5)  # allow Event Log & emulator logs to flush
        win_events = collect_windows_events(start_ts)
        new_dumps = find_new_dumps(start_ts)
        emu_sigs, emu_tails = scan_emulator_logs(log_dir)

        verdict, reasons = diagnose_cause(
            emu_exit, qemu_exit, app_crashed_inside, android_crash_text,
            win_events, new_dumps, emu_sigs, peaks,
        )

        duration_s = int(time.time() - start_ts)
        end_str = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        fmt_min = lambda v: "N/A" if v >= 999998.0 else f"{v:.0f} MB"
        summary_lines = [
            "-" * 96,
            f"[{end_str}] SESSION ENDED (duration={duration_s}s) | VERDICT: {verdict}",
            f"Exit codes: emulator.exe={emu_exit} | qemu-system-x86_64={qemu_exit} | app_crashed_inside={app_crashed_inside}",
            "Session Peaks:",
            f"  Host RAM min free      : {fmt_min(peaks['min_host_ram_avail_mb'])} (Commit min free: {fmt_min(peaks['min_host_commit_avail_mb'])})",
            f"  Host GPU VRAM peak     : Dedicated={peaks['max_gpu_ded_mb']:.0f} MB | Shared={peaks['max_gpu_shr_mb']:.0f} MB | TotalCommitted={peaks['max_gpu_com_mb']:.0f} MB | 3D={peaks['max_gpu_3d_pct']:.0f}%",
            f"  QEMU process peak      : RAM={peaks['max_qemu_ws_mb']:.0f} MB WS / {peaks['max_qemu_priv_mb']:.0f} MB Private | GPU={peaks['max_qemu_gpu_ded_mb']:.0f} MB Ded / {peaks['max_qemu_gpu_shr_mb']:.0f} MB Shared",
            f"  Android Guest peak     : MemAvailable min={fmt_min(peaks['min_guest_avail_mb'])} | Game RSS peak={peaks['max_game_rss_mb']:.0f} MB",
            "Diagnosis:",
            *[f"  * {r}" for r in reasons],
        ]
        if new_dumps:
            summary_lines.append("New crash dumps detected:")
            summary_lines.extend(f"  - {d}" for d in new_dumps)
        if win_events:
            summary_lines.append("Relevant Windows Event Log entries:")
            summary_lines.extend(
                f"  - [{e['time']}] {e['log']}/{e['provider']} (ID {e['id']}): {e['msg']}"
                for e in win_events
            )
        if emu_sigs:
            summary_lines.append("Emulator error signatures:")
            summary_lines.extend(f"  - {s}" for s in emu_sigs)
        summary_lines.append("-" * 96)

        write_diag("\n".join(summary_lines))

        if verdict != "NORMAL_EXIT":
            report = list(summary_lines)
            report.append("\n=== Last 15 Resource Samples Before Exit ===")
            report.extend(recent_samples)
            if android_crash_text:
                report.append("\n=== Android Crash Capture ===")
                report.append(android_crash_text)
            if emu_tails:
                report.append("\n=== Emulator Log Tails ===")
                report.extend(emu_tails)
            crash_path.write_text("\n".join(report) + "\n", encoding="utf-8")

    finally:
        close_handle(qemu_handle)
        close_handle(emu_handle)
        gpu.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
