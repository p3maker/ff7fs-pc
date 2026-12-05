#!/usr/bin/env python3
"""Optional 1-click installer for Laya Neural AI (`convaiinnovations/laya-multilingual`).

Not required for normal play: `server/laya_brain.py` runs a zero-dependency
heuristic tactical engine by default. Run `Setup Laya.bat` (or this script) if you
want to enable the optional CPU-only neural model for Laya (0% GPU):

    Setup Laya.bat
    # or:
    runtime\\python\\python.exe bootstrap\\fetch_laya_model.py
"""
from __future__ import annotations

import argparse
import importlib.util
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "models" / "laya-multilingual"
REPO_ID = "convaiinnovations/laya-multilingual"
TORCH_CPU_INDEX = "https://download.pytorch.org/whl/cpu"


def _has_module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _pip_install(*args: str) -> None:
    cmd = [sys.executable, "-m", "pip", "install", "--no-warn-script-location", *args]
    subprocess.run(cmd, check=True)


def ensure_python_packages() -> None:
    print("[1/3] Checking isolated Python packages (CPU-only, 0% GPU)...", flush=True)
    if not _has_module("torch"):
        print("      Installing PyTorch (CPU-only wheel)...", flush=True)
        _pip_install("torch", "--index-url", TORCH_CPU_INDEX)
    else:
        print("      PyTorch already installed.", flush=True)

    missing = [pkg for pkg in ("laya", "huggingface_hub") if not _has_module(pkg)]
    if missing:
        print(f"      Installing {', '.join(missing)}...", flush=True)
        _pip_install(*missing)
    else:
        print("      laya & huggingface_hub already installed.", flush=True)


def download_model() -> None:
    print(f"[2/3] Downloading/verifying open-weights model ({REPO_ID})...", flush=True)
    from huggingface_hub import snapshot_download  # type: ignore

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    snapshot_download(repo_id=REPO_ID, local_dir=str(MODEL_DIR))
    print(f"      Model ready at: {MODEL_DIR}", flush=True)


def verify_neural_load() -> None:
    print("[3/3] Verifying Laya neural engine on CPU (0% GPU)...", flush=True)
    t0 = time.time()
    import laya  # type: ignore

    agent = laya.load(str(MODEL_DIR), device="cpu")
    if agent is None:
        raise RuntimeError("laya.load() returned None")
    print(f"      Neural engine loaded cleanly in {time.time() - t0:.2f}s!", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Install optional Laya CPU neural engine and weights into this portable folder."
    )
    parser.add_argument("--no-verify", action="store_true", help="Skip test-loading the model after download")
    args = parser.parse_args()

    ensure_python_packages()
    download_model()
    if not args.no_verify:
        verify_neural_load()

    print("", flush=True)
    print("[fetch_laya_model] Laya neural AI is installed and ready!", flush=True)
    print("                   Start the game via Play FF7FS.bat and switch 'Laya' ON in the Lobby.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
