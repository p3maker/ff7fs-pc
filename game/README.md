# `game/` — your game backup

Put **one file** here, made from your own copy of *Final Fantasy VII: The First Soldier* (version **1.0.28**):

- `ff7fs-1.0.28-dlc.zip`, holding:
  - the `PersistentDownloadDir/` folder with the 35 DLC paks downloaded from the official server;
  - `ff7fs-1.0.28.xapk` at the root of the zip. It can be stored without compression (*store*), which makes
    the first build faster.

```
ff7fs-1.0.28-dlc.zip
├── PersistentDownloadDir/pakchunk…-Android_ASTC_P/…
└── ff7fs-1.0.28.xapk
```

Then go back to the repository folder and double-click **`Play FF7FS.bat`**. On the first run the XAPK is
extracted once into `build/cache/`.

## Alternative: NoxPlayer backup

If you played on NoxPlayer and kept a backup of your instance (`.npbk`), put the `.npbk` here instead of the
zip. On the first run, `bootstrap/nox_backup.py` builds `ff7fs-1.0.28-dlc.zip` from it:

- it copies only the installed game (the 3 APKs) and the `PersistentDownloadDir/` folder with the 35 paks.
  Nothing else in the backup is read (account data, other apps, Nox files);
- it checks that the APKs are the official 1.0.28 ones;
- it needs a **64-bit** instance (Android 9 on Nox) with the game installed as `arm64-v8a`, and about 6 GB
  of free space. After the conversion the `.npbk` can be deleted.

If 7-Zip shows that the `.npbk` is compressed, extract its `*-disk2.vmdk` file into this folder; the
converter also accepts the `.vmdk`. To convert by hand:
`.\runtime\python\python.exe bootstrap\nox_backup.py`.

> This folder is listed in `.gitignore`; its contents must never be uploaded.
