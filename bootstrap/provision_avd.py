#!/usr/bin/env python3
"""Provision the dedicated FF7FS_API35 AVD (port 5558) with signed APKs and 35 DLC paks.

Idempotent: checks `build/.provisioned.json` (`avd_apks_sig` and `avd_dlc_sig`)
and skips booting if the AVD is already provisioned with the current build.
Streams DLC paks directly from `game/ff7fs-1.0.28-dlc.zip` onto the AVD via ADB.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bootstrap.build_all import SPLIT_NAMES, load_stamp, save_stamp  # noqa: E402
from bootstrap.create_avd import AVD_NAME, ensure_avd  # noqa: E402
from bootstrap.extract_keys import find_dlc_zip  # noqa: E402

SDK = ROOT / "runtime" / "sdk"
ADB = SDK / "platform-tools" / "adb.exe"
EMU = SDK / "emulator" / "emulator.exe"
PORT = 5558
SERIAL = f"emulator-{PORT}"
PKG = "com.square_enix.android_googleplay.ff7fsww"
PKG_DIR = f"/data/data/{PKG}"
DEVICE_DLC_ROOT = f"{PKG_DIR}/files/UE4Game/Game/Game/Saved"


def _adb(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    env = dict(os.environ, MSYS_NO_PATHCONV="1", ANDROID_HOME=str(SDK), ANDROID_SDK_ROOT=str(SDK))
    return subprocess.run(
        [str(ADB), "-s", SERIAL, *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=check,
    )


def _is_emulator_online() -> bool:
    env = dict(os.environ, ANDROID_HOME=str(SDK), ANDROID_SDK_ROOT=str(SDK))
    res = subprocess.run([str(ADB), "devices"], env=env, capture_output=True, text=True, check=False)
    return f"{SERIAL}\tdevice" in res.stdout


def _boot_headless_avd() -> subprocess.Popen | None:
    if _is_emulator_online():
        return None
    ensure_avd()
    env = dict(
        os.environ,
        ANDROID_HOME=str(SDK),
        ANDROID_SDK_ROOT=str(SDK),
        ANDROID_AVD_HOME=str(SDK / "avd"),
        ANDROID_EMU_ENABLE_CRASH_REPORTING="no",
    )
    print(f"[provision_avd] Booting {AVD_NAME} (headless) on port {PORT} for first-time installation...", flush=True)
    log_path = ROOT / "userdata" / "logs" / "provision_emu.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = log_path.open("w", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(
        [
            str(EMU),
            "-avd", AVD_NAME,
            "-port", str(PORT),
            "-memory", "4096",
            "-gpu", "swiftshader_indirect",
            "-no-window",
            "-no-audio",
            "-no-boot-anim",
            "-no-snapshot-load",
            "-no-snapshot-save",
            "-no-metrics",
        ],
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    deadline = time.time() + 300
    while time.time() < deadline:
        if proc.poll() is not None:
            log_file.close()
            tail = ""
            try:
                lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                fatal = [ln for ln in lines if "FATAL" in ln or "ERROR" in ln]
                tail = "\n" + "\n".join((fatal or lines)[-5:])
            except Exception:
                pass
            raise RuntimeError(f"Headless AVD exited prematurely with code {proc.returncode}.{tail}")
        if _is_emulator_online():
            boot = _adb("shell", "getprop", "sys.boot_completed", check=False).stdout.strip()
            if boot == "1":
                time.sleep(2)
                log_file.close()
                return proc
        time.sleep(2)
    log_file.close()
    proc.terminate()
    raise TimeoutError("Timed out waiting for FF7FS_API35 AVD to finish booting.")


def _install_apks(reinstall: bool = False) -> None:
    apk_paths = [ROOT / "build" / "apks" / s for s in SPLIT_NAMES]
    for p in apk_paths:
        if not p.is_file():
            raise FileNotFoundError(f"Missing built APK split: {p}. Run bootstrap/build_all.py first.")

    if reinstall:
        # /data is 8 GB and cannot hold two full copies simultaneously; keep user data with -k
        _adb("shell", "pm", "uninstall", "-k", PKG, check=False)

    print("[provision_avd] Installing offline v1.0.28 split APKs...", flush=True)
    res = _adb("install-multiple", "-r", "-g", *[str(p) for p in apk_paths], check=False)
    if res.returncode != 0 or "Success" not in (res.stdout or ""):
        # Retry cleanly after uninstall -k if signature changed or space was tight
        _adb("shell", "pm", "uninstall", "-k", PKG, check=False)
        res = _adb("install-multiple", "-g", *[str(p) for p in apk_paths], check=False)
    if res.returncode != 0 or "Success" not in (res.stdout or ""):
        raise RuntimeError(f"APK install failed:\n{res.stdout}\n{res.stderr}")
    pm_check = _adb("shell", "pm", "path", PKG, check=False).stdout.strip()
    if not pm_check:
        raise RuntimeError("APK install reported success but `pm path` is empty.")
    _adb("shell", "sync", check=False)
    print("[provision_avd] APKs installed and synced successfully.", flush=True)


def _install_dlc(dlc_zip: Path) -> None:
    """Install all 35 DLC .pak files flat into Saved/Paks/ so UE 4.25 mounts them at startup."""
    print(f"[provision_avd] Installing DLC paks from {dlc_zip.name} into Saved/Paks/...", flush=True)
    _adb("root", check=False)
    time.sleep(1.5)
    _adb("wait-for-device", check=False)
    device_paks = f"{DEVICE_DLC_ROOT}/Paks"
    _adb("shell", f"mkdir -p {device_paks}", check=True)
    # Remove any legacy nested PersistentDownloadDir copies so /data never duplicates 3 GB
    _adb("shell", f"rm -rf {DEVICE_DLC_ROOT}/PersistentDownloadDir", check=False)

    with zipfile.ZipFile(dlc_zip, "r") as z, tempfile.TemporaryDirectory(prefix="ff7fs_dlc_") as tmp_str:
        tmp = Path(tmp_str)
        pak_infos = [info for info in z.infolist() if info.filename.lower().endswith(".pak")]
        total = len(pak_infos)
        for idx, info in enumerate(pak_infos, start=1):
            pak_name = Path(info.filename).name
            expected_size = info.file_size
            local_tmp = tmp / pak_name
            with z.open(info, "r") as src, local_tmp.open("wb") as dst:
                while True:
                    buf = src.read(4 * 1024 * 1024)
                    if not buf:
                        break
                    dst.write(buf)
            remote_path = f"{device_paks}/{pak_name}"
            _adb("push", str(local_tmp), remote_path, check=True)
            got_str = _adb("shell", f"stat -c %s '{remote_path}' 2>/dev/null || echo 0", check=False).stdout.strip()
            if got_str != str(expected_size):
                _adb("push", str(local_tmp), remote_path, check=True)
                got_str = _adb("shell", f"stat -c %s '{remote_path}' 2>/dev/null || echo 0", check=False).stdout.strip()
                if got_str != str(expected_size):
                    raise RuntimeError(f"DLC pak {pak_name} size mismatch: expected {expected_size}, got {got_str}")
            local_tmp.unlink(missing_ok=True)
            if idx % 5 == 0 or idx == total:
                _adb("shell", "sync", check=False)
                print(f"  DLC progress: {idx}/{total} paks installed", flush=True)

    _adb(
        "shell",
        f"owner=$(stat -c %u:%g {PKG_DIR}); chown -R $owner {PKG_DIR}/files; chmod 666 {device_paks}/*.pak; sync",
        check=True,
    )
    print("[provision_avd] All 35 DLC paks installed, verified, and synced in Saved/Paks/.", flush=True)


def provision_avd(reinstall_apk: bool = False, reinstall_dlc: bool = False) -> None:
    stamp = load_stamp()
    hashes = stamp.get("hashes", {})
    need_apks = reinstall_apk or (stamp.get("avd_apks_sig") != hashes.get("apks"))
    need_dlc = reinstall_dlc or (stamp.get("avd_dlc_sig") != stamp.get("dlc_sig"))

    if not need_apks and not need_dlc:
        print("[provision_avd] AVD FF7FS_API35 is already provisioned.", flush=True)
        return

    emu_proc = _boot_headless_avd()
    try:
        if need_apks:
            _install_apks(reinstall=reinstall_apk)
            stamp["avd_apks_sig"] = hashes.get("apks")
            save_stamp(stamp)
        if need_dlc:
            _install_dlc(find_dlc_zip())
            stamp["avd_dlc_sig"] = stamp.get("dlc_sig")
            save_stamp(stamp)
    finally:
        if emu_proc is not None:
            print("[provision_avd] Flushing disk and shutting down headless provisioning AVD...", flush=True)
            _adb("shell", "sync", check=False)
            time.sleep(2)
            _adb("shell", "reboot", "-p", check=False)
            try:
                emu_proc.wait(timeout=25)
            except subprocess.TimeoutExpired:
                _adb("emu", "kill", check=False)
                try:
                    emu_proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    emu_proc.terminate()


def main() -> int:
    parser = argparse.ArgumentParser(description="Provision FF7FS_API35 AVD with APKs and DLC.")
    parser.add_argument("--reinstall-apk", action="store_true")
    parser.add_argument("--reinstall-dlc", action="store_true")
    args = parser.parse_args()
    provision_avd(reinstall_apk=args.reinstall_apk, reinstall_dlc=args.reinstall_dlc)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
