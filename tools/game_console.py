"""Run console commands in the running game (emulator-5558) through the Lua mod's perf tools.

The Lua mod (mods/lua_1028/Utility/ScalabilityUtility.lua) polls files/ff7fs_cmd.txt once per
second while files/ff7fs_fps_meter exists; each line runs as a console command and "?name" logs
a console variable. This writes the file, waits and prints the new "[Perf]" lines of ff7fs_lua.log.

Usage:
    python tools/game_console.py "stat unit" "?r.ScreenPercentage"
    python tools/game_console.py --log 12      # only print the last 12 [Perf] lines
"""
import argparse
import os
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADB = str(ROOT / "runtime" / "sdk" / "platform-tools" / "adb.exe")
PKG_DIR = "/data/data/com.square_enix.android_googleplay.ff7fsww"
LOG = f"{PKG_DIR}/files/ff7fs_lua.log"


def adb(serial: str, *args: str) -> str:
    env = dict(os.environ, MSYS_NO_PATHCONV="1")
    return subprocess.run([ADB, "-s", serial, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env).stdout


def perf_lines(serial: str) -> list[str]:
    return [line for line in adb(serial, "shell", f"cat {LOG}").splitlines() if "[Perf]" in line]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("commands", nargs="*")
    parser.add_argument("--serial", default="emulator-5558")
    parser.add_argument("--log", type=int, metavar="N", help="print the last N [Perf] lines")
    parser.add_argument("--wait", type=float, default=2.5, help="seconds to wait for the game")
    args = parser.parse_args()

    if not args.commands:
        for line in perf_lines(args.serial)[-(args.log or 10):]:
            print(line)
        return 0

    before = len(perf_lines(args.serial))
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, newline="\n") as tmp:
        tmp.write("\n".join(args.commands) + "\n")
    try:
        adb(args.serial, "push", tmp.name, "/data/local/tmp/ff7fs_cmd.txt")
    finally:
        os.unlink(tmp.name)
    adb(args.serial, "shell", f"cp /data/local/tmp/ff7fs_cmd.txt {PKG_DIR}/files/ff7fs_cmd.txt; "
        f"chown $(stat -c %u:%g {PKG_DIR}) {PKG_DIR}/files/ff7fs_cmd.txt")
    time.sleep(args.wait)
    for line in perf_lines(args.serial)[before:]:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
