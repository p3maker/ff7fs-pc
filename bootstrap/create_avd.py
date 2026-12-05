"""Create and configure the dedicated FF7FS_API35 Android 15 AVD under runtime/sdk/avd/.

Matches the calibrated 2400x1080 widescreen, Vulkan host GPU, 8192M RAM / 8192M /data
profile used by the FF7FS Lua UI & controls, isolated strictly on port 5558.
"""
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SDK = ROOT / "runtime" / "sdk"
AVD_HOME = SDK / "avd"
AVD_NAME = "FF7FS_API35"

CONFIG_INI = """AvdId=FF7FS_API35
PlayStore.enabled=false
abi.type=x86_64
avd.ini.displayname=FF7FS_API35
avd.ini.encoding=UTF-8
disk.dataPartition.size=8192M
fastboot.forceColdBoot=yes
fastboot.forceFastBoot=no
hw.accelerometer=yes
hw.arc=false
hw.audioInput=yes
hw.audioOutput=yes
hw.battery=yes
hw.camera.back=emulated
hw.camera.front=emulated
hw.cpu.arch=x86_64
hw.cpu.ncore=4
hw.dPad=no
hw.device.manufacturer=Google
hw.device.name=pixel_6
hw.gps=yes
hw.gpu.enabled=yes
hw.gpu.mode=host
hw.gltransport=asg
hw.initialOrientation=landscape
hw.keyboard=yes
hw.lcd.density=420
hw.lcd.height=1080
hw.lcd.width=2400
hw.mainKeys=no
hw.ramSize=8192
hw.sdCard=yes
hw.sensors.orientation=yes
hw.sensors.proximity=yes
hw.trackBall=no
image.sysdir.1=system-images\\android-35\\google_apis\\x86_64\\
runtime.network.latency=none
runtime.network.speed=full
showDeviceFrame=no
skin.dynamic=yes
"""


def ensure_avd(sdk_dir: Path = SDK, avd_name: str = AVD_NAME, force_config: bool = False) -> Path:
    avd_home = sdk_dir / "avd"
    avd_dir = avd_home / f"{avd_name}.avd"
    avd_dir.mkdir(parents=True, exist_ok=True)

    ini_path = avd_home / f"{avd_name}.ini"
    ini_path.write_text(
        "\n".join([
            "avd.ini.encoding=UTF-8",
            f"path={avd_dir}",
            f"path.rel=avd\\{avd_name}.avd",
            "target=android-35",
        ]) + "\n",
        encoding="utf-8",
    )

    cfg_path = avd_dir / "config.ini"
    if force_config or not cfg_path.is_file():
        cfg_path.write_text(CONFIG_INI, encoding="utf-8")
        print(f"[create_avd] Configured AVD {avd_name} at {avd_dir}")
    else:
        print(f"[create_avd] AVD {avd_name} already exists at {avd_dir}")
    return avd_dir


def main() -> int:
    parser = argparse.ArgumentParser(description="Create or refresh FF7FS_API35 AVD config.")
    parser.add_argument("--force-config", action="store_true")
    args = parser.parse_args()
    ensure_avd(force_config=args.force_config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
