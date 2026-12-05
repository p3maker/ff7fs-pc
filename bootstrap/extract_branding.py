"""Extract icon and widescreen title splash locally from the user's v1.0.28 XAPK into build/launcher/.

Zero copyrighted art is stored in Git:
  - `build/launcher/ff7fs.ico`: wrapped from `icon.png` inside the user's XAPK.
  - `build/launcher/splash.png` (960x372): decoded directly from the user's pakchunk0
    (`T_TitleBackground` + `T_Logo` cropped from `T_Other` at BakedSourceUV (1,1) 639x431)
    using ASTC 4x4 decoding, matching the official FF7FS title splash.
"""
from __future__ import annotations

import struct
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bootstrap.extract_keys import find_xapk, get_keys  # noqa: E402

OUT_DIR = ROOT / "build" / "launcher"

TITLE_BG_UEXP = "Game/Content/2dAsset/UI/Atlas/Title/Background/Textures/T_TitleBackground.uexp"
TITLE_LOGO_UEXP = "Game/Content/2dAsset/UI/Atlas/Common/Other/Textures/T_Other.uexp"
LOGO_CROP = (1, 1, 640, 432)  # T_Logo BakedSourceUV=(1,1), BakedSourceDimension=(639,431)
SPLASH_SIZE = (960, 372)


def _png_dimensions(png_bytes: bytes) -> tuple[int, int]:
    if png_bytes[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Not a valid PNG image")
    w, h = struct.unpack_from(">II", png_bytes, 16)
    return w, h


def png_to_ico(png_bytes: bytes) -> bytes:
    """Wrap a PNG image in a standard Windows Vista+ ICO container (pure Python)."""
    w, h = _png_dimensions(png_bytes)
    bw = 0 if w >= 256 else w
    bh = 0 if h >= 256 else h
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", bw, bh, 0, 0, 1, 32, len(png_bytes), 6 + 16)
    return header + entry + png_bytes


def _decode_ue4_astc(uexp: bytes):
    """Decode first mip of a cooked UE 4.25 Texture2D (.uexp) to a Pillow RGBA Image."""
    from PIL import Image  # type: ignore
    import astc_decomp_faster  # type: ignore

    i = uexp.index(b"PF_") - 4
    (name_len,) = struct.unpack_from("<i", uexp, i)
    fmt = uexp[i + 4 : i + 4 + name_len].rstrip(b"\x00").decode("ascii")
    p = i + 4 + name_len
    _first_mip, _mips, _cooked, flags, count, _size, _offset = struct.unpack_from("<iiiIiiq", uexp, p)
    if flags & 0x1:
        raise ValueError(f"{fmt}: mip payload stored outside .uexp")
    data = uexp[p + 32 : p + 32 + count]
    w, h = struct.unpack_from("<ii", uexp, p + 32 + count)
    if fmt.startswith("PF_ASTC_"):
        bw, bh = (int(v) for v in fmt[len("PF_ASTC_") :].split("x"))
        raw = astc_decomp_faster.decompress_astc(data, w, h, bw, bh)
        return Image.frombytes("RGBA", (w, h), raw, "raw", "RGBA")
    if fmt == "PF_B8G8R8A8":
        return Image.frombytes("RGBA", (w, h), data, "raw", "BGRA")
    raise ValueError(f"Unsupported pixel format: {fmt}")


def _build_widescreen_splash(xapk: Path, out_path: Path) -> bool:
    """Compose the official 960x372 FF7FS logo splash from pakchunk0 textures."""
    try:
        from PIL import Image  # type: ignore
        import astc_decomp_faster  # noqa: F401
        from mods.paks.nested_pak import open_obb_pak
    except Exception:
        return False

    try:
        key = get_keys(xapk).pak_key
        with open_obb_pak(xapk, key=key) as pak:
            bg = _decode_ue4_astc(pak.read(TITLE_BG_UEXP))
            other = _decode_ue4_astc(pak.read(TITLE_LOGO_UEXP))
    except Exception as exc:
        print(f"[extract_branding] Widescreen splash decode fallback ({exc})", flush=True)
        return False

    # Crop/resize dark Mako background cleanly to 960x372 (trimming right black edge of 1600x856)
    bg_clean = bg.crop((0, 0, min(1536, bg.width), bg.height))
    sw, sh = SPLASH_SIZE
    scale = max(sw / bg_clean.width, sh / bg_clean.height)
    bg_resized = bg_clean.resize((int(bg_clean.width * scale), int(bg_clean.height * scale)), Image.Resampling.LANCZOS)
    left = (bg_resized.width - sw) // 2
    top = (bg_resized.height - sh) // 2
    canvas = bg_resized.crop((left, top, left + sw, top + sh)).convert("RGBA")

    # Crop T_Logo from T_Other and center cleanly over the background
    logo = other.crop(LOGO_CROP)
    bbox = logo.getbbox()
    if bbox:
        logo = logo.crop(bbox)
    target_h = int(sh * 0.84)
    ratio = target_h / logo.height
    logo_resized = logo.resize((int(logo.width * ratio), target_h), Image.Resampling.LANCZOS)
    lx = (sw - logo_resized.width) // 2
    ly = (sh - logo_resized.height) // 2
    canvas.alpha_composite(logo_resized, (lx, ly))

    tmp_out = out_path.with_suffix(".png.part")
    canvas.convert("RGB").save(tmp_out, format="PNG", optimize=True)
    tmp_out.replace(out_path)
    return True


def extract_branding(xapk_path: Path | None = None, out_dir: Path = OUT_DIR) -> tuple[Path, Path]:
    xapk = xapk_path or find_xapk()
    out_dir.mkdir(parents=True, exist_ok=True)
    ico_path = out_dir / "ff7fs.ico"
    splash_path = out_dir / "splash.png"

    png_bytes = None
    with zipfile.ZipFile(xapk, "r") as z:
        for cand in ("icon.png", "Icon.png"):
            if cand in z.namelist():
                png_bytes = z.read(cand)
                break
        if png_bytes is None and "com.square_enix.android_googleplay.ff7fsww.apk" in z.namelist():
            with z.open("com.square_enix.android_googleplay.ff7fsww.apk") as base_stream:
                with zipfile.ZipFile(base_stream, "r") as base_apk:
                    for cand in (
                        # Same bytes as the XAPK's own icon.png (XAPKs rebuilt from an install lack it)
                        "res/drawable-xhdpi-v4/icon.png",
                        "res/mipmap-xxxhdpi-v4/ic_launcher_foreground.png",
                        "res/mipmap-xxxhdpi-v4/ic_launcher.png",
                        "res/drawable-xxxhdpi-v4/icon.png",
                    ):
                        if cand in base_apk.namelist():
                            png_bytes = base_apk.read(cand)
                            break

    if png_bytes is None:
        raise FileNotFoundError(f"Could not find icon.png inside {xapk.name}")

    ico_path.write_bytes(png_to_ico(png_bytes))

    if not _build_widescreen_splash(xapk, splash_path):
        splash_path.write_bytes(png_bytes)

    print(
        f"[extract_branding] Wrote {ico_path.name} ({ico_path.stat().st_size:,} B) "
        f"and {splash_path.name} ({splash_path.stat().st_size:,} B)"
    )
    return ico_path, splash_path


def main() -> int:
    extract_branding()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
