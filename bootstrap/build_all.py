#!/usr/bin/env python3
"""Full incremental build pipeline for emulador-pc-git.

Generates all derived local artifacts under `build/` purely from:
  - `game/ff7fs-1.0.28-dlc.zip` (35 DLC paks + `ff7fs-1.0.28.xapk`)
  - Repository patches & authorial source files (`patches/`, `mods/`, `launcher/src/`)

Stages (hash-tracked in `build/.provisioned.json` for fast incremental rebuilds):
  1. `apks`      : Local keystore + AppGuard-free base APK + patched libUE4.so split + obbassets split
  2. `catalog`   : DataTable dump + asset index + `build/data/catalog.json`
  3. `lua_pak`   : 43 unified patches + authorial `LayaDirector.lua` -> `pakchunk9976_luamod`
  4. `aux_paks`  : `pakchunk9978_nativebots`, `pakchunk9979_navbounds`, `pakchunk9981_ptbr`, `Engine.ini`
  5. `certs`     : Local Root CA + Android CA (`*.0`) + TLS server cert in `build/certs/`
  6. `launcher`  : Local branding (`ff7fs.ico`, `splash.png`) + `build/Play FF7FS.exe` + `FF7FSMouse.exe`
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bootstrap.extract_branding import extract_branding  # noqa: E402
from bootstrap.extract_keys import dlc_paks_sig, find_dlc_zip, find_xapk, read_libue4_from_xapk  # noqa: E402

BUILD = ROOT / "build"
RUNTIME = ROOT / "runtime"
STAMP_PATH = BUILD / ".provisioned.json"

SPLIT_NAMES = (
    "com.square_enix.android_googleplay.ff7fsww.apk",
    "config.arm64_v8a.apk",
    "obbassets.apk",
)
PACKAGE_APK = SPLIT_NAMES[0]
LIBUE4_MEMBER = "lib/arm64-v8a/libUE4.so"
CSC_EXE = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")


def load_stamp() -> dict:
    if STAMP_PATH.is_file():
        try:
            return json.loads(STAMP_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_stamp(stamp: dict) -> None:
    BUILD.mkdir(parents=True, exist_ok=True)
    STAMP_PATH.write_text(json.dumps(stamp, indent=2, sort_keys=True), encoding="utf-8")


def hash_paths(paths: list[Path]) -> str:
    h = hashlib.sha256()
    for p in sorted(paths):
        if p.is_file():
            rel = p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else p.name
            h.update(rel.encode("utf-8"))
            h.update(b"\x00")
            h.update(p.read_bytes())
            h.update(b"\x00")
    return h.hexdigest()[:24]


def file_quick_sig(path: Path) -> str:
    """Fast deterministic signature for multi-GB game archives (size + head/tail SHA-256)."""
    st = path.stat()
    h = hashlib.sha256()
    h.update(f"{st.st_size}:".encode("ascii"))
    with path.open("rb") as f:
        h.update(f.read(1024 * 1024))
        if st.st_size > 1024 * 1024:
            f.seek(max(0, st.st_size - 1024 * 1024))
            h.update(f.read(1024 * 1024))
    return h.hexdigest()[:24]


def _find_jdk_bin() -> Path:
    env_java = os.environ.get("FF7FS_JDK_BIN")
    if env_java and Path(env_java).is_dir():
        return Path(env_java)
    jdk_root = RUNTIME / "jdk21"
    if jdk_root.is_dir():
        java = next(jdk_root.rglob("bin/java.exe"), None)
        if java:
            return java.parent
    found = shutil.which("java")
    if found:
        return Path(found).parent
    raise FileNotFoundError("JDK 21 not found. Run `python bootstrap/fetch_runtime.py`.")


def _find_build_tools() -> Path:
    env_bt = os.environ.get("FF7FS_BUILD_TOOLS")
    if env_bt and Path(env_bt).is_dir():
        return Path(env_bt)
    bt_root = RUNTIME / "sdk" / "build-tools"
    if bt_root.is_dir():
        versions = sorted([d for d in bt_root.iterdir() if d.is_dir()], reverse=True)
        for v in versions:
            if (v / "zipalign.exe").is_file() and (v / "lib" / "apksigner.jar").is_file():
                return v
    raise FileNotFoundError("Android build-tools not found under runtime/sdk/build-tools/.")


def _find_apktool() -> Path:
    env_at = os.environ.get("FF7FS_APKTOOL_JAR")
    if env_at and Path(env_at).is_file():
        return Path(env_at)
    p = RUNTIME / "tools" / "apktool.jar"
    if p.is_file():
        return p
    raise FileNotFoundError("apktool.jar not found under runtime/tools/.")


def _ensure_keystore(jdk_bin: Path) -> Path:
    ks = BUILD / "keystore" / "local-preservation.jks"
    if ks.is_file():
        return ks
    ks.parent.mkdir(parents=True, exist_ok=True)
    # Run in ASCII-safe temp dir in case repo path contains non-ASCII characters
    with tempfile.TemporaryDirectory(prefix="ff7fs_ks_") as tmp:
        tmp_ks = Path(tmp) / "local-preservation.jks"
        subprocess.run(
            [
                str(jdk_bin / "keytool.exe"),
                "-genkeypair", "-v",
                "-keystore", str(tmp_ks),
                "-alias", "ff7fs-local",
                "-keyalg", "RSA", "-keysize", "2048",
                "-validity", "10000",
                "-storepass", "android",
                "-keypass", "android",
                "-dname", "CN=FF7FS Local Preservation, O=Community, C=US",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        shutil.copy2(tmp_ks, ks)
    print(f"[build_all] Generated local signing keystore: {ks}")
    return ks


def _rewrite_zip(source: Path, target: Path, excluded: set[str], replaced: dict[str, bytes]) -> None:
    with zipfile.ZipFile(source, "r") as src, zipfile.ZipFile(target, "w") as dst:
        for info in src.infolist():
            if info.filename in excluded or info.filename.startswith("META-INF/"):
                continue
            if info.filename in replaced:
                dst.writestr(info, replaced[info.filename])
                continue
            with src.open(info, "r") as r, dst.open(info, "w") as w:
                shutil.copyfileobj(r, w, length=1024 * 1024)


def build_offline_apks(xapk: Path) -> Path:
    """Build AppGuard-free, libUE4-patched, locally signed split APKs in %TEMP% -> build/apks/."""
    jdk_bin = _find_jdk_bin()
    build_tools = _find_build_tools()
    apktool_jar = _find_apktool()
    keystore = _ensure_keystore(jdk_bin)

    sys.path.insert(0, str(ROOT / "patches" / "binary"))
    from patch_libue4 import patch_bytes  # noqa: E402

    out_dir = BUILD / "apks"
    out_dir.mkdir(parents=True, exist_ok=True)

    print("[build_all] Patching libUE4.so and removing AppGuard from v1.0.28 APK splits...", flush=True)
    patched_libue4 = bytes(patch_bytes(bytearray(read_libue4_from_xapk(xapk))))

    with tempfile.TemporaryDirectory(prefix="ff7fs_apk_") as tmp_str:
        tmp = Path(tmp_str)
        ks_tmp = tmp / "signing.jks"
        shutil.copy2(keystore, ks_tmp)

        with zipfile.ZipFile(xapk, "r") as outer:
            for split in SPLIT_NAMES:
                outer.extract(split, tmp)

        # 1. Decode base APK via apktool, apply patches/apk/patch_base.py, rebuild
        decoded = tmp / "base_decoded"
        rebuilt_base = tmp / "base_rebuilt.apk"
        subprocess.run(
            [str(jdk_bin / "java.exe"), "-Xmx2g", "-jar", str(apktool_jar), "d", "-f",
             str(tmp / PACKAGE_APK), "-o", str(decoded)],
            check=True,
        )
        subprocess.run(
            [sys.executable, str(ROOT / "patches" / "apk" / "patch_base.py"), str(decoded)],
            check=True,
        )
        subprocess.run(
            [str(jdk_bin / "java.exe"), "-Xmx2g", "-jar", str(apktool_jar), "b",
             str(decoded), "-o", str(rebuilt_base)],
            check=True,
        )

        # Strip AppGuard payload assets from rebuilt base
        base_clean = tmp / "base_clean.apk"
        _rewrite_zip(
            rebuilt_base,
            base_clean,
            {"assets/agconfig", "assets/agmetainfo", "assets/m8a"},
            {},
        )

        # 2. Rewrite config.arm64_v8a.apk (drop AppGuard native libs + inject patched libUE4.so)
        arm_clean = tmp / "arm_clean.apk"
        _rewrite_zip(
            tmp / "config.arm64_v8a.apk",
            arm_clean,
            {"lib/arm64-v8a/libloader.so", "lib/arm64-v8a/libdiresu.so"},
            {LIBUE4_MEMBER: patched_libue4},
        )

        # 3. Strip old META-INF from obbassets.apk so all splits share the local signature
        obb_clean = tmp / "obb_clean.apk"
        _rewrite_zip(tmp / "obbassets.apk", obb_clean, set(), {})

        # 4. Zipalign + apksigner on all 3 splits
        split_inputs = {
            PACKAGE_APK: base_clean,
            "config.arm64_v8a.apk": arm_clean,
            "obbassets.apk": obb_clean,
        }
        apksigner_jar = build_tools / "lib" / "apksigner.jar"
        zipalign_exe = build_tools / "zipalign.exe"

        for split_name, unsigned in split_inputs.items():
            aligned = tmp / f"aligned_{split_name}"
            signed = tmp / f"signed_{split_name}"
            subprocess.run([str(zipalign_exe), "-f", "-p", "4", str(unsigned), str(aligned)], check=True)
            subprocess.run(
                [
                    str(jdk_bin / "java.exe"), "-Xmx2g", "-jar", str(apksigner_jar), "sign",
                    "--ks", str(ks_tmp),
                    "--ks-key-alias", "ff7fs-local",
                    "--ks-pass", "pass:android",
                    "--key-pass", "pass:android",
                    "--min-sdk-version", "25",
                    "--v1-signing-enabled", "true",
                    "--v2-signing-enabled", "true",
                    "--v3-signing-enabled", "true",
                    "--v4-signing-enabled", "false",
                    "--out", str(signed),
                    str(aligned),
                ],
                check=True,
            )
            subprocess.run(
                [str(jdk_bin / "java.exe"), "-jar", str(apksigner_jar), "verify", "--min-sdk-version", "25", str(signed)],
                check=True,
            )
            shutil.copy2(signed, out_dir / split_name)
            print(f"  [APK OK] {split_name} ({(out_dir / split_name).stat().st_size:,} B)", flush=True)

    return out_dir


def build_launcher_exes(xapk: Path) -> None:
    ico_path, _splash = extract_branding(xapk)
    if not CSC_EXE.is_file():
        print("[build_all] Windows csc.exe not found; skipping native .exe compilation (Play FF7FS.bat still works).")
        return
    src_dir = ROOT / "launcher" / "src"
    out_launcher = BUILD / "Play FF7FS.exe"
    out_mouse = BUILD / "launcher" / "FF7FSMouse.exe"
    out_mouse.parent.mkdir(parents=True, exist_ok=True)

    subprocess.run(
        [
            str(CSC_EXE), "/nologo", "/target:winexe", "/optimize+",
            f"/win32icon:{ico_path}",
            "/reference:System.Windows.Forms.dll",
            f"/out:{out_launcher}",
            str(src_dir / "JogarFF7FS.cs"),
        ],
        check=True,
    )
    subprocess.run(
        [
            str(CSC_EXE), "/nologo", "/target:winexe", "/optimize+",
            "/reference:System.Windows.Forms.dll",
            f"/out:{out_mouse}",
            str(src_dir / "FF7FSMouse.cs"),
        ],
        check=True,
    )
    print(f"[build_all] Compiled {out_launcher.name} and {out_mouse.name}", flush=True)


def run_build(force: bool = False, skip_apks: bool = False) -> dict:
    xapk = find_xapk()
    dlc = find_dlc_zip()
    stamp = load_stamp()
    hashes = stamp.setdefault("hashes", {})

    xapk_sig = file_quick_sig(xapk)
    dlc_sig = dlc_paks_sig(dlc)  # the XAPK inside the same zip is covered by xapk_sig

    # 1. Offline APKs
    apk_sig = hashlib.sha256(
        (xapk_sig + hash_paths(list((ROOT / "patches" / "binary").rglob("*")) + list((ROOT / "patches" / "apk").rglob("*")))).encode()
    ).hexdigest()[:24]
    apks_present = all((BUILD / "apks" / s).is_file() for s in SPLIT_NAMES)
    if not skip_apks and (force or not apks_present or hashes.get("apks") != apk_sig):
        build_offline_apks(xapk)
        hashes["apks"] = apk_sig
        # APK changed -> AVD needs reinstall on next provision check
        stamp.pop("avd_apks_sig", None)
        save_stamp(stamp)

    # 2. Catalog (dump_masters -> build_asset_index -> build_catalog)
    cat_sig = hashlib.sha256(
        (xapk_sig + dlc_sig + hash_paths([
            ROOT / "mods" / "paks" / "dump_masters.py",
            ROOT / "mods" / "paks" / "build_asset_index.py",
            ROOT / "mods" / "paks" / "build_catalog.py",
        ])).encode()
    ).hexdigest()[:24]
    if force or not (BUILD / "data" / "catalog.json").is_file() or hashes.get("catalog") != cat_sig:
        print("[build_all] Building DataTables & item catalog (catalog.json)...", flush=True)
        from mods.paks.dump_masters import dump_all_masters
        from mods.paks.build_asset_index import build_asset_index
        dump_all_masters(xapk_path=xapk, dlc_path=dlc, verbose=False)
        build_asset_index(xapk_path=xapk, dlc_path=dlc)
        subprocess.run([sys.executable, str(ROOT / "mods" / "paks" / "build_catalog.py")], check=True)
        hashes["catalog"] = cat_sig
        save_stamp(stamp)

    # 3. Lua mod pak (pakchunk9976_luamod)
    lua_inputs = (
        list((ROOT / "patches" / "lua").rglob("*.patch"))
        + list((ROOT / "mods" / "lua").rglob("*.lua"))
        + [ROOT / "mods" / "paks" / "build_lua_pak.py", ROOT / "tools" / "laya_logo_uasset.py"]
    )
    lua_sig = hashlib.sha256((xapk_sig + hash_paths(lua_inputs)).encode()).hexdigest()[:24]
    lua_pak = BUILD / "mods" / "pakchunk9976_luamod-Android_ASTC_P.pak"
    if force or not lua_pak.is_file() or hashes.get("lua_pak") != lua_sig:
        print("[build_all] Building Lua mod pak (pakchunk9976_luamod)...", flush=True)
        from mods.paks.build_lua_pak import build_lua_pak
        build_lua_pak(out_pak=lua_pak, xapk_path=xapk, verbose=False)
        hashes["lua_pak"] = lua_sig
        save_stamp(stamp)

    # 4. Auxiliary paks (9977, 9978, 9979, 9981) + Engine.ini
    aux_inputs = [
        ROOT / "mods" / "paks" / "build_season_art_pak.py",
        ROOT / "mods" / "paks" / "build_native_bots_pak.py",
        ROOT / "mods" / "paks" / "build_navmesh_pak.py",
        ROOT / "mods" / "paks" / "build_ptbr_pak.py",
        ROOT / "patches" / "config" / "Engine.ini",
    ]
    ptbr_ov = ROOT / "patches" / "ptbr_overrides.json"
    if ptbr_ov.is_file():
        aux_inputs.append(ptbr_ov)
    # Retired: pakchunk9980_events overrode official DataTables for the removed Lua event director.
    (BUILD / "mods" / "pakchunk9980_events-Android_ASTC_P.pak").unlink(missing_ok=True)
    aux_sig = hashlib.sha256((xapk_sig + dlc_sig + hash_paths(aux_inputs)).encode()).hexdigest()[:24]
    aux_outputs = [
        BUILD / "mods" / "pakchunk9977_seasonart-Android_ASTC_P.pak",
        BUILD / "mods" / "pakchunk9978_nativebots-Android_ASTC_P.pak",
        BUILD / "mods" / "pakchunk9979_navbounds-Android_ASTC_P.pak",
        BUILD / "mods" / "pakchunk9981_ptbr-Android_ASTC_P.pak",
        BUILD / "mods" / "Engine.ini",
    ]
    if force or not all(p.is_file() for p in aux_outputs) or hashes.get("aux_paks") != aux_sig:
        print("[build_all] Building auxiliary paks (seasonart, nativebots, navbounds, ptbr) & Engine.ini...", flush=True)
        from mods.paks.build_season_art_pak import build_season_art_pak
        from mods.paks.build_native_bots_pak import build_native_bots_pak
        from mods.paks.build_navmesh_pak import build_navmesh_pak
        from mods.paks.build_ptbr_pak import build_ptbr_pak
        build_season_art_pak(xapk_path=xapk)
        build_native_bots_pak(xapk_path=xapk)
        build_navmesh_pak(xapk_path=xapk, dlc_path=dlc)
        build_ptbr_pak(xapk_path=xapk, dlc_path=dlc)
        (BUILD / "mods").mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "patches" / "config" / "Engine.ini", BUILD / "mods" / "Engine.ini")
        hashes["aux_paks"] = aux_sig
        save_stamp(stamp)

    # 5. Local CA & TLS certs
    certs_dir = BUILD / "certs"
    if force or not (certs_dir / "server.crt").is_file() or not list(certs_dir.glob("*.0")):
        print("[build_all] Generating local Root CA and TLS certificates...", flush=True)
        subprocess.run([sys.executable, str(ROOT / "server" / "gen_certs.py")], check=True)

    # 6. Branding + Launcher C# executables
    launch_sig = hashlib.sha256(
        (xapk_sig + hash_paths(list((ROOT / "launcher" / "src").rglob("*.cs")) + [ROOT / "bootstrap" / "extract_branding.py"])).encode()
    ).hexdigest()[:24]
    if (
        force
        or not (BUILD / "launcher" / "splash.png").is_file()
        or not (BUILD / "launcher" / "FF7FSMouse.exe").is_file()
        or (CSC_EXE.is_file() and not (BUILD / "Play FF7FS.exe").is_file())
        or hashes.get("launcher") != launch_sig
    ):
        print("[build_all] Extracting branding & compiling native launcher/mouse executables...", flush=True)
        build_launcher_exes(xapk)
        hashes["launcher"] = launch_sig
        save_stamp(stamp)

    stamp["xapk_sig"] = xapk_sig
    stamp["dlc_sig"] = dlc_sig
    save_stamp(stamp)
    print("[build_all] All derived artifacts in build/ are up to date.", flush=True)
    return stamp


def main() -> int:
    parser = argparse.ArgumentParser(description="Build all derived artifacts into build/ from game/*.zip.")
    parser.add_argument("--force", action="store_true", help="Force rebuild of every stage")
    parser.add_argument("--skip-apks", action="store_true", help="Skip APK decode/patch/sign stage")
    args = parser.parse_args()
    run_build(force=args.force, skip_apks=args.skip_apks)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
