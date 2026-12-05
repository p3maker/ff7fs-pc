#!/usr/bin/env python3
"""Zero-setup idempotent orchestrator for emulador-pc-git.

Called automatically on every launch by `launcher/iniciar.ps1` before booting
the game. On the first launch (or after a `git pull` that updates patches), it:
  1. Validates that the user placed the v1.0.28 archive (`ff7fs-1.0.28-dlc.zip`) in `game/`.
  2. Provisions portable third-party runtimes in `runtime/`.
  3. Builds/updates derived artifacts in `build/` (APKs, catalog, paks, certs, .exe).
  4. Creates & provisions the dedicated `FF7FS_API35` Android 15 AVD (port 5558).

On subsequent launches with no changes, exits cleanly in < 1 second.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bootstrap.extract_keys import find_dlc_zip, find_xapk  # noqa: E402


def verify_game_archives() -> tuple[Path, Path]:
    xapk = find_xapk()
    dlc = find_dlc_zip()
    return xapk, dlc


def main() -> int:
    parser = argparse.ArgumentParser(description="Zero-setup bootstrapper for FF7FS PC Preservation Emulator.")
    parser.add_argument("--force-build", action="store_true", help="Force rebuild of all build/ artifacts")
    parser.add_argument("--skip-runtime", action="store_true", help="Skip downloading runtime/ components")
    parser.add_argument("--skip-avd", action="store_true", help="Skip AVD creation & APK/DLC installation")
    parser.add_argument("--check-only", action="store_true", help="Only verify game/ archives are present")
    args = parser.parse_args()

    try:
        xapk, dlc = verify_game_archives()
        print(f"[setup] Found game archive: {dlc.name} (XAPK: {xapk.name})", flush=True)
    except FileNotFoundError as exc:
        print(f"[MISSING_GAME_FILES] {exc}", file=sys.stderr, flush=True)
        return 2

    if args.check_only:
        return 0

    if not args.skip_runtime:
        from bootstrap.fetch_runtime import provision_runtime
        # Provision Python deps + Oodle first so official splash.png renders while Android SDK downloads
        provision_runtime(skip_sdk=True)
        try:
            from bootstrap.extract_branding import extract_branding
            if not (ROOT / "build" / "launcher" / "splash.png").is_file():
                extract_branding(xapk)
        except Exception:
            pass
        if not args.skip_avd:
            provision_runtime(skip_sdk=False)

    from bootstrap.build_all import run_build
    run_build(force=args.force_build, skip_apks=args.skip_avd)

    if not args.skip_avd:
        from bootstrap.create_avd import ensure_avd
        from bootstrap.provision_avd import provision_avd
        ensure_avd()
        provision_avd()

    print("[setup] Ready to launch FF7: The First Soldier!", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
