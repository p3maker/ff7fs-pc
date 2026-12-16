# FF7FS PC preservation launcher (strictly 7-bit ASCII for PowerShell 5.1)
# Zero-setup: verifies game/ archives, bootstraps runtime/ + build/ + AVD on first run,
# starts local preservation servers, boots FF7FS_API35 (port 5558) hidden, injects CA +
# iptables NAT + mods, opens the game, and reveals the emulator window cleanly.
$ErrorActionPreference = "Continue"

# Single-instance guard so accidental double-clicks never collide during first-run setup
$createdNew = $false
$script:launcherMutex = New-Object System.Threading.Mutex($true, "Local\FF7FS_Preservation_Launcher", [ref]$createdNew)
if (-not $createdNew) {
    exit 0
}

$root = Split-Path $PSScriptRoot -Parent
$gameDir = Join-Path $root "game"
$runtimeDir = Join-Path $root "runtime"
$buildDir = Join-Path $root "build"
$userdataDir = Join-Path $root "userdata"
$serverDir = Join-Path $root "server"
$sdk = Join-Path $runtimeDir "sdk"
$avdHome = Join-Path $sdk "avd"
$avdName = "FF7FS_API35"
$avdDir = Join-Path $avdHome "$avdName.avd"
$adb = Join-Path $sdk "platform-tools\adb.exe"
$emu = Join-Path $sdk "emulator\emulator.exe"
$python = Join-Path $runtimeDir "python\python.exe"
$logDir = Join-Path $userdataDir "logs"
$port = 5558
$dnsPort = 15354
$httpPort = 18080
$httpsPort = 18443
$layaPort = 18099
$serial = "emulator-$port"
$pkg = "com.square_enix.android_googleplay.ff7fsww"
$pkgDir = "/data/data/$pkg"
$emuWindowTitle = "Android Emulator - ${avdName}:$port"
$gameWindowTitle = "FF7 The First Soldier"

$env:ANDROID_HOME = $sdk
$env:ANDROID_SDK_ROOT = $sdk
$env:ANDROID_AVD_HOME = $avdHome
$env:ANDROID_EMU_ENABLE_CRASH_REPORTING = "no"

New-Item -ItemType Directory -Force $logDir | Out-Null
Start-Transcript -Path (Join-Path $logDir "launcher.log") -Force | Out-Null

# --- Splash window & Win32 emulator window helpers ----------------------------------------
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class FF7FSWindow {
    delegate bool EnumProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc callback, IntPtr lParam);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hWnd);
    public struct RECT { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int cmd);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr hWnd, IntPtr after, int x, int y, int cx, int cy, uint flags);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern bool SetWindowText(IntPtr hWnd, string text);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr hWnd, int nIndex);
    [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr hWnd, int nIndex, int dwNewLong);
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr hWnd, int attr, ref int val, int size);
    const uint SWP_NOSIZE = 0x1, SWP_NOMOVE = 0x2, SWP_NOZORDER = 0x4, SWP_NOACTIVATE = 0x10, SWP_FRAMECHANGED = 0x20;
    const uint WM_SETICON = 0x0080;
    const int GWL_STYLE = -16, WS_CAPTION = 0x00C00000, WS_SYSMENU = 0x00080000;
    const int WS_MAXIMIZEBOX = 0x00010000, WS_MINIMIZEBOX = 0x00020000, WS_THICKFRAME = 0x00040000;
    const int WS_POPUP = unchecked((int)0x80000000);
    public static void Park(IntPtr hWnd) { SetWindowPos(hWnd, IntPtr.Zero, -10000, -10000, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE); }
    public static void EnableMaximizeButton(IntPtr hWnd) {
        if (hWnd == IntPtr.Zero) return;
        int style = GetWindowLong(hWnd, GWL_STYLE);
        int desired = (style & ~WS_POPUP) | WS_CAPTION | WS_SYSMENU | WS_MAXIMIZEBOX | WS_MINIMIZEBOX | WS_THICKFRAME;
        if (style != desired) {
            SetWindowLong(hWnd, GWL_STYLE, desired);
            int dark = 1;
            try { DwmSetWindowAttribute(hWnd, 20, ref dark, 4); } catch {}
            SetWindowPos(hWnd, IntPtr.Zero, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED);
        }
    }
    public static void SetTitle(IntPtr hWnd, string title) {
        if (hWnd == IntPtr.Zero) return;
        var cur = new StringBuilder(256);
        GetWindowText(hWnd, cur, 256);
        if (cur.ToString() != title) SetWindowText(hWnd, title);
    }
    public static void SetIcon(IntPtr hWnd, IntPtr hIcon) {
        if (hWnd == IntPtr.Zero || hIcon == IntPtr.Zero) return;
        SendMessage(hWnd, WM_SETICON, (IntPtr)0, hIcon);
        SendMessage(hWnd, WM_SETICON, (IntPtr)1, hIcon);
    }
    public static void HideSiblingWindows(IntPtr mainHwnd) {
        if (mainHwnd == IntPtr.Zero) return;
        uint targetPid = 0;
        GetWindowThreadProcessId(mainHwnd, out targetPid);
        if (targetPid == 0) return;
        EnumWindows((h, l) => {
            if (h == mainHwnd) return true;
            uint pid = 0;
            GetWindowThreadProcessId(h, out pid);
            if (pid == targetPid && IsWindowVisible(h)) {
                ShowWindow(h, 0);
            }
            return true;
        }, IntPtr.Zero);
    }
    public static void Center(IntPtr hWnd, int areaLeft, int areaTop, int areaWidth, int areaHeight) {
        RECT r; GetWindowRect(hWnd, out r);
        int w = r.Right - r.Left, h = r.Bottom - r.Top;
        SetWindowPos(hWnd, IntPtr.Zero, areaLeft + Math.Max(0, (areaWidth - w) / 2), areaTop + Math.Max(0, (areaHeight - h) / 2), 0, 0, SWP_NOSIZE | SWP_NOZORDER);
    }
    public static IntPtr Find(string title) {
        IntPtr found = IntPtr.Zero;
        EnumWindows((h, l) => {
            var text = new StringBuilder(256);
            GetWindowText(h, text, 256);
            if (text.ToString() == title && IsWindowVisible(h)) { found = h; return false; }
            return true;
        }, IntPtr.Zero);
        return found;
    }
}
"@
$SW_HIDE = 0
$SW_RESTORE = 9

$splash = New-Object Windows.Forms.Form
$splash.Text = "Final Fantasy VII: The First Soldier"
$splash.FormBorderStyle = "None"
$splash.StartPosition = "CenterScreen"
$splash.ClientSize = New-Object Drawing.Size(960, 382)
$splash.BackColor = [Drawing.Color]::FromArgb(14, 22, 26)
$splash.TopMost = $true

$splashImage = Join-Path $buildDir "launcher\splash.png"
$picture = $null
$titleLbl = $null
# Splash overlay: project credit (white, top-right corner) and the current activity (green, smaller,
# centered just above the progress bar) so the user can see what is being downloaded or loaded.
$script:creditFont = New-Object Drawing.Font("Consolas", 9)
$script:activityFont = New-Object Drawing.Font("Consolas", 8)
$script:activityColor = [Drawing.Color]::FromArgb(46, 236, 170)
$script:activityText = ""
$script:creditPaint = {
    param($sender, $e)
    $w = $sender.ClientSize.Width; $h = $sender.ClientSize.Height
    $tf = [Windows.Forms.TextFormatFlags]
    $creditRect = New-Object Drawing.Rectangle(0, 8, ($w - 12), 20)
    [Windows.Forms.TextRenderer]::DrawText($e.Graphics, "by p3maker", $script:creditFont, $creditRect, [Drawing.Color]::White, ($tf::Right -bor $tf::Top -bor $tf::SingleLine))
    if ($script:activityText -ne "") {
        $actRect = New-Object Drawing.Rectangle(24, 0, ($w - 48), ($h - 8))
        [Windows.Forms.TextRenderer]::DrawText($e.Graphics, $script:activityText, $script:activityFont, $actRect, $script:activityColor, ($tf::HorizontalCenter -bor $tf::Bottom -bor $tf::SingleLine -bor $tf::EndEllipsis))
    }
}
function Show-SplashImage {
    if (-not (Test-Path $splashImage)) { return }
    if ($script:picture -ne $null) { return }
    if ($script:titleLbl -ne $null) {
        $splash.Controls.Remove($script:titleLbl)
        $script:titleLbl.Dispose()
        $script:titleLbl = $null
    }
    $bytes = [IO.File]::ReadAllBytes($splashImage)
    $ms = New-Object IO.MemoryStream(,$bytes)
    $script:picture = New-Object Windows.Forms.PictureBox
    $script:picture.Image = [Drawing.Image]::FromStream($ms)
    $script:picture.SizeMode = "Zoom"
    $script:picture.Dock = "Top"
    $script:picture.Height = 372
    $script:picture.Add_Paint($script:creditPaint)
    $splash.Controls.Add($script:picture)
    [Windows.Forms.Application]::DoEvents()
}
if (Test-Path $splashImage) {
    Show-SplashImage
} else {
    $titleLbl = New-Object Windows.Forms.Label
    $titleLbl.Text = "FINAL FANTASY VII: THE FIRST SOLDIER"
    $titleLbl.Dock = "Top"
    $titleLbl.Height = 372
    $titleLbl.TextAlign = "MiddleCenter"
    $titleLbl.ForeColor = [Drawing.Color]::FromArgb(220, 245, 250)
    $titleLbl.Font = New-Object Drawing.Font("Segoe UI", 22, [Drawing.FontStyle]::Bold)
    $titleLbl.Add_Paint($script:creditPaint)
    $splash.Controls.Add($titleLbl)
}

$progTrack = New-Object Windows.Forms.Panel
$progTrack.Dock = "Bottom"
$progTrack.Height = 10
$progTrack.BackColor = [Drawing.Color]::FromArgb(12, 24, 24)
$progFill = New-Object Windows.Forms.Panel
$progFill.Location = New-Object Drawing.Point(0, 0)
$progFill.Size = New-Object Drawing.Size(0, 10)
$progFill.BackColor = [Drawing.Color]::FromArgb(32, 214, 152)
$progFill.Add_Paint({
    param($sender, $e)
    if ($sender.Width -le 0 -or $sender.Height -le 0) { return }
    $r = New-Object Drawing.Rectangle(0, 0, $sender.Width, $sender.Height)
    $br = New-Object Drawing.Drawing2D.LinearGradientBrush($r, [Drawing.Color]::FromArgb(16, 148, 110), [Drawing.Color]::FromArgb(46, 236, 170), 0.0)
    $e.Graphics.FillRectangle($br, $r)
    $br.Dispose()
    $glowW = [math]::Min(28, $sender.Width)
    $gr = New-Object Drawing.Rectangle(($sender.Width - $glowW), 0, $glowW, $sender.Height)
    $gbr = New-Object Drawing.Drawing2D.LinearGradientBrush($gr, [Drawing.Color]::FromArgb(0, 160, 255, 220), [Drawing.Color]::FromArgb(220, 160, 255, 220), 0.0)
    $e.Graphics.FillRectangle($gbr, $gr)
    $gbr.Dispose()
})
$progTrack.Controls.Add($progFill)
$splash.Controls.Add($progTrack)
$splash.Show()

$script:progressPct = 0.0
$script:isFirstRun = (-not (Test-Path $python)) -or (-not (Test-Path (Join-Path $buildDir ".provisioned.json"))) -or (-not (Test-Path $avdDir))
function Set-Progress([double]$pct) {
    if ($pct -lt $script:progressPct) { return }
    if ($pct -gt 100.0) { $pct = 100.0 }
    $script:progressPct = $pct
    $w = [int][math]::Round($progTrack.Width * $pct / 100.0)
    if ($w -ne $progFill.Width) {
        $progFill.Width = $w
        $progFill.Invalidate()
    }
    [Windows.Forms.Application]::DoEvents()
}
function Set-LaunchProgress([double]$phasePct) {
    if ($script:isFirstRun) {
        Set-Progress (72.0 + ($phasePct * 0.28))
    } else {
        Set-Progress (6.0 + ($phasePct * 0.94))
    }
}

function Set-Activity([string]$text) {
    if ($null -eq $text) { return }
    $t = $text.Trim()
    if ($t -eq "" -or $t -eq $script:activityText) { return }
    $script:activityText = $t
    if ($script:picture -ne $null) { $script:picture.Invalidate() }
    if ($script:titleLbl -ne $null) { $script:titleLbl.Invalidate() }
    [Windows.Forms.Application]::DoEvents()
}

function Set-Status([string]$text) {
    Write-Host $text
    Set-Activity $text
}

function Wait-Splash([double]$seconds) {
    $until = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $until) {
        [Windows.Forms.Application]::DoEvents()
        Start-Sleep -Milliseconds 100
    }
}

$started = @()
$monProc = $null
function Stop-Started {
    $started | ForEach-Object { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }
}

function Stop-Monitor {
    if ($monProc -and -not $monProc.HasExited) {
        $monProc.WaitForExit(10000) | Out-Null
        if (-not $monProc.HasExited) {
            Stop-Process -Id $monProc.Id -Force -ErrorAction SilentlyContinue
        }
    }
}

function Fail([string]$message) {
    Write-Host "ERROR: $message"
    Stop-Monitor
    $splash.Close()
    [Windows.Forms.MessageBox]::Show(
        "$message`n`nLogs: $logDir",
        "Final Fantasy VII: The First Soldier", "OK", "Error"
    ) | Out-Null
    Stop-Started
    Stop-Transcript | Out-Null
    exit 1
}

# --- [0/5] Verify user-supplied game archives & run zero-setup bootstrapper ---------------
Set-Status "Checking game files..."
Set-Progress 2
# One archive: the 35 DLC paks + ff7fs-1.0.28.xapk (bootstrap/extract_keys.py checks its contents).
# A NoxPlayer backup (*.npbk / *.vmdk) is converted into it on first build (bootstrap/nox_backup.py).
$hasDlc = Test-Path (Join-Path $gameDir "ff7fs-1.0.28-dlc.zip")
if (-not $hasDlc) {
    $hasDlc = [bool](Get-ChildItem -LiteralPath $gameDir -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Extension -in ".npbk", ".vmdk" })
}
if (-not $hasDlc) {
    $msg = "Missing v1.0.28 game archive in:`n$gameDir`n`nPlease place your backup file here:`n - ff7fs-1.0.28-dlc.zip (35 DLC paks + ff7fs-1.0.28.xapk)`n - or a NoxPlayer backup (.npbk) of your v1.0.28 install"
    Fail $msg
}

# Bootstrap portable Python 3.12 if runtime/python/python.exe or pip does not exist yet
$pipExe = Join-Path $runtimeDir "python\Scripts\pip.exe"
if (-not (Test-Path $python) -or -not (Test-Path $pipExe)) {
    Write-Host "First run: bootstrapping portable Python 3.12..."
    Set-Status "Downloading portable Python 3.12..."
    $pyDir = Join-Path $runtimeDir "python"
    $pyStage = Join-Path $env:TEMP ("ff7fs_py_" + $PID)
    $pyZip = Join-Path $env:TEMP ("ff7fs_python_embed_" + $PID + ".zip")
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        if (-not (Test-Path $python)) {
            Invoke-WebRequest -Uri "https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip" -OutFile $pyZip -UseBasicParsing
            New-Item -ItemType Directory -Force $pyStage | Out-Null
            if (Get-Command tar.exe -ErrorAction SilentlyContinue) {
                & tar.exe -xf $pyZip -C $pyStage
            } else {
                Expand-Archive -Path $pyZip -DestinationPath $pyStage -Force
            }
            Remove-Item $pyZip -Force -ErrorAction SilentlyContinue
            Get-ChildItem $pyStage -Filter "python*._pth" | ForEach-Object {
                $lines = Get-Content $_.FullName
                $lines = $lines | ForEach-Object { if ($_ -eq "#import site") { "import site" } else { $_ } }
                if ($lines -notcontains "Lib\site-packages") { $lines += "Lib\site-packages" }
                Set-Content -Path $_.FullName -Value $lines -Encoding ASCII
            }
            New-Item -ItemType Directory -Force $runtimeDir | Out-Null
            if (Test-Path $pyDir) { Remove-Item $pyDir -Recurse -Force -ErrorAction SilentlyContinue }
            Move-Item -Path $pyStage -Destination $pyDir -Force
            Set-Progress 6
        }
        if (-not (Test-Path $pipExe)) {
            Write-Host "First run: installing pip into portable Python..."
            Set-Status "Installing pip into portable Python..."
            $getPip = Join-Path $env:TEMP ("ff7fs_get_pip_" + $PID + ".py")
            Invoke-WebRequest -Uri "https://bootstrap.pypa.io/get-pip.py" -OutFile $getPip -UseBasicParsing
            & $python $getPip --no-warn-script-location | Out-Null
            Remove-Item $getPip -Force -ErrorAction SilentlyContinue
            Set-Progress 10
        }
    } catch {
        Remove-Item $pyStage -Recurse -Force -ErrorAction SilentlyContinue
        Fail "Failed to prepare runtime: $_"
    }
}

# Run idempotent bootstrapper (fast <1s when already built, automatic full setup on first run)
Set-Status "Checking tools and game build..."
$setupLog = Join-Path $logDir "setup.log"
$setupProc = Start-Process -FilePath $python -ArgumentList @("-u", "`"$(Join-Path $root 'bootstrap\setup.py')`"") `
    -WorkingDirectory $root -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput $setupLog -RedirectStandardError (Join-Path $logDir "setup_err.log")
$null = $setupProc.Handle
$dlBase = 12.0; $dlSpan = 26.0
while (-not $setupProc.HasExited) {
    Show-SplashImage
    if (Test-Path $setupLog) {
        $recent = Get-Content $setupLog -Tail 6 -ErrorAction SilentlyContinue
        foreach ($ln in $recent) {
            if ($ln -match '\[fetch_runtime\]') {
                if ($ln -match 'jdk|temurin') { $dlBase = 14.0; $dlSpan = 8.0; Set-Progress 14 }
                elseif ($ln -match 'sdk|cmdline|platform-tools|build-tools') { $dlBase = 22.0; $dlSpan = 6.0; Set-Progress 22 }
                elseif ($ln -match 'emulator|system-images|api-35|android-35') { $dlBase = 28.0; $dlSpan = 10.0; Set-Progress 28 }
                elseif ($ln -match '(\d+)%') {
                    $pVal = [double]$Matches[1]
                    Set-Progress ($dlBase + ($dlSpan * $pVal / 100.0))
                }
            } elseif ($ln -match '\[build_all\]') {
                if ($ln -match 'APK') { Set-Progress 42 }
                elseif ($ln -match 'DataTables|catalog') { Set-Progress 47 }
                elseif ($ln -match 'Lua mod pak') { Set-Progress 51 }
                elseif ($ln -match 'auxiliary paks') { Set-Progress 54 }
                elseif ($ln -match 'Root CA|TLS') { Set-Progress 57 }
                elseif ($ln -match 'branding|launcher/mouse') { Set-Progress 59 }
                elseif ($ln -match 'up to date') { if ($script:isFirstRun) { Set-Progress 60 } else { Set-Progress 6 } }
            } elseif ($ln -match '\[create_avd\]') {
                Set-Progress 62
            } elseif ($ln -match 'DLC progress:\s*(\d+)/(\d+)') {
                $curDlc = [double]$Matches[1]; $totDlc = [double]$Matches[2]
                if ($totDlc -gt 0) { Set-Progress (64.0 + (8.0 * $curDlc / $totDlc)) }
            } elseif ($ln -match '\[provision_avd\]') {
                Set-Progress 64
            } elseif ($ln -match '(\d+)%') {
                $pVal = [double]$Matches[1]
                if ($script:isFirstRun) { Set-Progress ($dlBase + ($dlSpan * $pVal / 100.0)) }
            }
        }
        $lastLine = @($recent | Where-Object { "$_".Trim() -ne "" }) | Select-Object -Last 1
        if ($lastLine) { Set-Activity ("$lastLine" -replace '^\s*\[[\w ]+\]\s*', '') }
    }
    Wait-Splash 0.4
}
$setupProc.WaitForExit()
if ($setupProc.ExitCode -ne 0) {
    Fail "First-time setup failed (exit code $($setupProc.ExitCode)). Check $setupLog and setup_err.log."
}
Show-SplashImage
Set-LaunchProgress 0

# Refresh AVD pointer INI for current folder location
[IO.File]::WriteAllLines((Join-Path $avdHome "$avdName.ini"), [string[]]@(
    "avd.ini.encoding=UTF-8",
    "path=$avdDir",
    "path.rel=avd\$avdName.avd",
    "target=android-35"
), (New-Object Text.UTF8Encoding $false))

# --- [1/5] Load settings.ini & start local DNS, lobby/API server, and optional Laya brain -
$settingsIniPath = Join-Path $root "settings.ini"
function Read-UserSettings([string]$Path) {
    $cfg = @{}
    if (-not (Test-Path $Path)) { return $cfg }
    $sec = ""
    foreach ($rawLine in (Get-Content -LiteralPath $Path -ErrorAction SilentlyContinue)) {
        $line = $rawLine.Trim()
        if ($line -eq "" -or $line.StartsWith("#") -or $line.StartsWith(";")) { continue }
        if ($line -match '^\[([^\]]+)\]$') {
            $sec = $Matches[1].Trim().ToLowerInvariant()
            if (-not $cfg.ContainsKey($sec)) { $cfg[$sec] = @{} }
            continue
        }
        $eq = $line.IndexOf('=')
        if ($eq -gt 0 -and $sec -ne "") {
            $k = $line.Substring(0, $eq).Trim().ToLowerInvariant()
            $v = ($line.Substring($eq + 1) -replace '\s+[#;].*$', '').Trim()
            $cfg[$sec][$k] = $v
        }
    }
    return $cfg
}
function Get-SettingStr($Cfg, [string]$Sec, [string]$Key, [string]$Def) {
    if ($Cfg.ContainsKey($Sec) -and $Cfg[$Sec].ContainsKey($Key) -and $Cfg[$Sec][$Key] -ne "") { return [string]$Cfg[$Sec][$Key] }
    return $Def
}
function Get-SettingInt($Cfg, [string]$Sec, [string]$Key, [int]$Def, [int]$Min, [int]$Max) {
    $raw = Get-SettingStr $Cfg $Sec $Key ""
    $out = 0
    if ($raw -ne "" -and [int]::TryParse($raw, [ref]$out)) {
        if ($out -lt $Min) { return $Min }
        if ($out -gt $Max) { return $Max }
        return $out
    }
    return $Def
}
function Get-SettingBool($Cfg, [string]$Sec, [string]$Key, [bool]$Def) {
    $raw = (Get-SettingStr $Cfg $Sec $Key "").ToLowerInvariant()
    if ($raw -in @("true", "1", "yes", "on")) { return $true }
    if ($raw -in @("false", "0", "no", "off")) { return $false }
    return $Def
}
function Update-AvdConfig([string]$ConfigPath, [hashtable]$Updates) {
    if (-not (Test-Path $ConfigPath)) { return }
    $lines = [System.Collections.Generic.List[string]]::new()
    $seen = @{}
    foreach ($ln in (Get-Content -LiteralPath $ConfigPath)) {
        $eq = $ln.IndexOf('=')
        if ($eq -gt 0) {
            $k = $ln.Substring(0, $eq).Trim()
            if ($Updates.ContainsKey($k)) {
                $lines.Add("$k=$($Updates[$k])")
                $seen[$k] = $true
                continue
            }
        }
        $lines.Add($ln)
    }
    foreach ($k in $Updates.Keys) {
        if (-not $seen.ContainsKey($k)) { $lines.Add("$k=$($Updates[$k])") }
    }
    [IO.File]::WriteAllLines($ConfigPath, $lines.ToArray(), (New-Object Text.UTF8Encoding $false))
}
function Build-PatchedEngineIni([string]$BasePath, [string]$OutPath, $Cfg) {
    $overrides = [ordered]@{}
    $preset = (Get-SettingStr $Cfg "display" "graphics_preset" "medium").ToLowerInvariant()
    if ($preset -eq "low") {
        $overrides["r.ShadowQuality"] = "0"; $overrides["r.PostProcessAAQuality"] = "0"; $overrides["r.BloomQuality"] = "0"
        $overrides["r.MotionBlurQuality"] = "0"; $overrides["r.MaterialQualityLevel"] = "0"; $overrides["r.DetailMode"] = "0"
        $overrides["r.MaxAnisotropy"] = "2"; $overrides["r.ParticleLODBias"] = "2"
        $overrides["r.Streaming.PoolSize"] = "384"; $overrides["r.Streaming.MipBias"] = "1"
    } elseif ($preset -eq "medium") {
        $overrides["r.ShadowQuality"] = "1"; $overrides["r.PostProcessAAQuality"] = "2"; $overrides["r.BloomQuality"] = "2"
        $overrides["r.MotionBlurQuality"] = "0"; $overrides["r.MaterialQualityLevel"] = "1"; $overrides["r.DetailMode"] = "1"
        $overrides["r.MaxAnisotropy"] = "4"; $overrides["r.ParticleLODBias"] = "1"
        $overrides["r.Streaming.PoolSize"] = "768"; $overrides["r.Streaming.MipBias"] = "0"
    } elseif ($preset -eq "high") {
        $overrides["r.ShadowQuality"] = "3"; $overrides["r.PostProcessAAQuality"] = "4"; $overrides["r.BloomQuality"] = "4"
        $overrides["r.MotionBlurQuality"] = "0"; $overrides["r.MaterialQualityLevel"] = "2"; $overrides["r.DetailMode"] = "2"
        $overrides["r.MaxAnisotropy"] = "8"; $overrides["r.ParticleLODBias"] = "0"
        $overrides["r.Streaming.PoolSize"] = "1536"; $overrides["r.Streaming.MipBias"] = "0"
    } elseif ($preset -eq "vr") {
        $msaa = Get-SettingInt $Cfg "vr" "msaa" 2 0 4
        $overrides["r.PostProcessAAQuality"] = "0"; $overrides["r.MotionBlurQuality"] = "0"
        $overrides["r.MobileMSAA"] = "$msaa"
    }
    $overrides["r.ScreenPercentage"] = "$(Get-SettingInt $Cfg 'display' 'render_scale' 85 40 150)"
    $overrides["t.MaxFPS"] = "$(Get-SettingInt $Cfg 'display' 'max_fps' 25 0 240)"
    $out = [System.Collections.Generic.List[string]]::new()
    $inCvars = $false; $written = @{}
    foreach ($ln in (Get-Content -LiteralPath $BasePath)) {
        $t = $ln.Trim()
        if ($t -match '^\[.+\]$') {
            if ($inCvars) {
                foreach ($k in $overrides.Keys) { if (-not $written.ContainsKey($k)) { $out.Add("$k=$($overrides[$k])"); $written[$k] = $true } }
            }
            $inCvars = ($t -eq "[ConsoleVariables]")
            $out.Add($ln); continue
        }
        if ($inCvars -and $t -ne "" -and -not $t.StartsWith(";") -and -not $t.StartsWith("#")) {
            $eq = $ln.IndexOf('=')
            if ($eq -gt 0) {
                $k = $ln.Substring(0, $eq).Trim()
                if ($overrides.Contains($k)) {
                    $out.Add("$k=$($overrides[$k])"); $written[$k] = $true; continue
                }
            }
        }
        $out.Add($ln)
    }
    if ($inCvars) {
        foreach ($k in $overrides.Keys) { if (-not $written.ContainsKey($k)) { $out.Add("$k=$($overrides[$k])"); $written[$k] = $true } }
    }
    [IO.File]::WriteAllLines($OutPath, $out.ToArray(), (New-Object Text.UTF8Encoding $false))
}

$userCfg = Read-UserSettings $settingsIniPath
$lcdW = 2400; $lcdH = 1080
$resCfg = (Get-SettingStr $userCfg "display" "resolution" "2400x1080").ToLowerInvariant()
if ($resCfg -match '^(\d+)x(\d+)$') {
    $pw = [int]$Matches[1]; $ph = [int]$Matches[2]
    if ($pw -ge 640 -and $pw -le 3840 -and $ph -ge 360 -and $ph -le 2160) { $lcdW = $pw; $lcdH = $ph }
}
$avdRamMb = Get-SettingInt $userCfg "emulator" "avd_ram_mb" 8192 2048 32768
$avdCores = Get-SettingInt $userCfg "emulator" "avd_cores" 0 0 16
# Emulator GPU flags. "auto" keeps the set tuned on the reference AMD iGPU; the overrides exist so players with
# other GPUs can test variants without editing this script (see docs/TROUBLESHOOTING.md, black 3D world).
$defaultGpuFeatures = "GuestAngle,QtRawKeyboardInput,VulkanRobustness,-VulkanAstcLdrEmulation,-VulkanEtc2Emulation,-VulkanAllocateDeviceMemoryOnly,-VulkanShaderFloat16Int8,-VulkanUseDedicatedAhbMemoryType"
$gpuMode = (Get-SettingStr $userCfg "emulator" "gpu_mode" "host").ToLowerInvariant()
if ($gpuMode -notin @("host", "swiftshader_indirect")) {
    Write-Host "settings.ini [Emulator] gpu_mode '$gpuMode' is not supported; using host."
    $gpuMode = "host"
}
$gpuFeatures = Get-SettingStr $userCfg "emulator" "gpu_features" "auto"
if ($gpuFeatures -eq "auto") {
    $gpuFeatures = $defaultGpuFeatures
} elseif ($gpuFeatures -notmatch '^[A-Za-z0-9,\-]+$') {
    Write-Host "settings.ini [Emulator] gpu_features '$gpuFeatures' is invalid; using auto."
    $gpuFeatures = $defaultGpuFeatures
}
Write-Host "Emulator GPU: mode=$gpuMode features=$gpuFeatures"
$volMaster = Get-SettingInt $userCfg "audio" "volume_master" 100 0 100
$volStep = [int][math]::Round($volMaster * 15.0 / 100.0)
$layaMode = (Get-SettingStr $userCfg "laya" "mode" "auto").ToLowerInvariant()
$startMax = Get-SettingBool $userCfg "display" "start_maximized" $false
$startFs = Get-SettingBool $userCfg "display" "fullscreen" $false
$mouseSens = Get-SettingStr $userCfg "controls" "mouse_sensitivity" "1.0"
$mouseInvY = Get-SettingBool $userCfg "controls" "invert_y" $false
$env:FF7FS_SETTINGS_INI = $settingsIniPath

function Start-LayaIfNeeded {
    if ($layaMode -eq "off") { Write-Host "Laya tactical brain disabled via settings.ini ([Laya] mode = off)."; return }
    if (Get-NetTCPConnection -LocalPort $layaPort -State Listen -ErrorAction SilentlyContinue) { return }
    $layaScript = Join-Path $serverDir "laya_brain.py"
    if (-not (Test-Path $layaScript)) { return }
    Write-Host "Starting Laya tactical brain on port $layaPort (mode=$layaMode)..."
    Set-Activity "Starting Laya service..."
    $layaArgs = @("-u", "`"$layaScript`"", "--host", "127.0.0.1", "--port", "$layaPort")
    if ($layaMode -eq "heuristic") { $layaArgs += @("--model", "`"`"") }
    $script:started += Start-Process -FilePath $python -ArgumentList $layaArgs `
        -WorkingDirectory $serverDir -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logDir "laya_out.log") -RedirectStandardError (Join-Path $logDir "laya_err.log")
}

if (-not (Get-NetUDPEndpoint -LocalPort $dnsPort -ErrorAction SilentlyContinue)) {
    Set-Status "Starting local DNS..."
    $started += Start-Process -FilePath $python -ArgumentList @("-u", "`"$serverDir\ff7fs_dns.py`"", "$dnsPort") `
        -WorkingDirectory $serverDir -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logDir "dns_out.log") -RedirectStandardError (Join-Path $logDir "dns_err.log")
}
if (-not (Get-NetTCPConnection -LocalPort $httpsPort -State Listen -ErrorAction SilentlyContinue)) {
    Set-Status "Starting local server..."
    $started += Start-Process -FilePath $python -ArgumentList @("-u", "`"$serverDir\ff7fs_server.py`"", "--host", "0.0.0.0", "--http-port", "$httpPort", "--https-port", "$httpsPort") `
        -WorkingDirectory $serverDir -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logDir "server_out.log") -RedirectStandardError (Join-Path $logDir "server_err.log")
    Wait-Splash 2
}
Start-LayaIfNeeded
Set-LaunchProgress 12

# --- [2/5] Boot Android 15 AVD parked off-screen ------------------------------------------
$devices = (& $adb devices) -join "`n"
$emuProc = $null
if ($devices -notmatch $serial) {
    Remove-Item -Path (Join-Path $avdDir "*.lock") -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -Path (Join-Path $avdDir "snapshots\default_boot") -Recurse -Force -ErrorAction SilentlyContinue
    Set-Status "Starting Android emulator..."
    $avdCfgUpdates = @{
        "hw.lcd.width"  = "$lcdW"
        "hw.lcd.height" = "$lcdH"
        "hw.ramSize"    = "$avdRamMb"
    }
    if ($avdCores -gt 0) { $avdCfgUpdates["hw.cpu.ncore"] = "$avdCores" }
    Update-AvdConfig (Join-Path $avdDir "config.ini") $avdCfgUpdates
    $emuArgs = @("-avd", $avdName, "-port", "$port", "-memory", "$avdRamMb", "-gpu", $gpuMode,
                 "-feature", $gpuFeatures,
                 "-no-snapshot-load", "-no-snapshot-save", "-no-metrics", "-no-boot-anim")
    if ($avdCores -gt 0) { $emuArgs += @("-cores", "$avdCores") }
    $emuProc = Start-Process -FilePath $emu -PassThru -NoNewWindow `
        -ArgumentList $emuArgs `
        -RedirectStandardOutput (Join-Path $logDir "emulator_out.log") -RedirectStandardError (Join-Path $logDir "emulator_err.log")

    $monScript = Join-Path $PSScriptRoot "sys_monitor.py"
    if (Test-Path $monScript) {
        $monProc = Start-Process -FilePath $python -WindowStyle Hidden -PassThru `
            -ArgumentList @("-u", "`"$monScript`"", "--emu-pid", "$($emuProc.Id)", "--adb", "`"$adb`"", "--serial", "$serial", "--avd", "$avdName", "--pkg", "$pkg", "--logs", "`"$logDir`"") `
            -RedirectStandardError (Join-Path $logDir "diagnostics_err.log")
    }

    $emuWindow = [IntPtr]::Zero
    $deadline = (Get-Date).AddSeconds(60)
    while ($emuWindow -eq [IntPtr]::Zero -and (Get-Date) -lt $deadline -and -not $emuProc.HasExited) {
        $emuWindow = [FF7FSWindow]::Find($emuWindowTitle)
        [Windows.Forms.Application]::DoEvents()
        Start-Sleep -Milliseconds 50
    }
    if ($emuProc.HasExited) { Fail "Emulator exited on startup (code $($emuProc.ExitCode))." }
    if ($emuWindow -ne [IntPtr]::Zero) {
        [FF7FSWindow]::Park($emuWindow)
        [FF7FSWindow]::HideSiblingWindows($emuWindow)
        Set-LaunchProgress 24
    }

    $deadline = (Get-Date).AddMinutes(4)
    do {
        Wait-Splash 1
        if ($emuProc.HasExited) { Fail "Emulator exited while booting Android." }
        if ((Get-Date) -gt $deadline) { Fail "Android did not finish booting within 4 minutes." }
        $props = "$(& $adb -s $serial shell 'echo $(getprop sys.boot_completed),$(getprop dev.bootcomplete),$(getprop init.svc.bootanim),$(getprop init.svc.zygote)' 2>$null)".Trim()
        $parts = $props -split ','
        $booted = if ($parts.Length -ge 1) { $parts[0] } else { "" }
        $devBoot = if ($parts.Length -ge 2) { $parts[1] } else { "" }
        $bootAnim = if ($parts.Length -ge 3) { $parts[2] } else { "" }
        $zygote = if ($parts.Length -ge 4) { $parts[3] } else { "" }
        if ($booted -eq "1") { Set-LaunchProgress 56; Set-Activity "Android booted" }
        elseif ($devBoot -eq "1") { Set-LaunchProgress 50; Set-Activity "Android: finishing boot..." }
        elseif ($bootAnim -eq "stopped") { Set-LaunchProgress 46; Set-Activity "Android: starting services..." }
        elseif ($bootAnim -eq "running") { Set-LaunchProgress 38; Set-Activity "Android: booting system..." }
        elseif ($zygote -eq "running") { Set-LaunchProgress 30; Set-Activity "Android: starting runtime..." }
    } while ($booted -ne "1")
    Set-LaunchProgress 56
    Wait-Splash 1
} else {
    Write-Host "Emulator $serial is already running."
    Set-LaunchProgress 56
}

# --- [3/5] Inject local Root CA & iptables NAT redirection --------------------------------
Set-Status "Installing local certificate and network rules..."
Set-LaunchProgress 62
& $adb -s $serial root | Out-Null
do { Wait-Splash 1 } while ("$(& $adb -s $serial get-state 2>$null)".Trim() -ne "device")
& $adb -s $serial shell "settings put global private_dns_mode off" 2>$null

$certsDir = Join-Path $buildDir "certs"
$caFiles = Get-ChildItem $certsDir -Filter "*.0" -ErrorAction SilentlyContinue
$caNames = @()
foreach ($ca in $caFiles) {
    & $adb -s $serial push $ca.FullName "/data/local/tmp/$($ca.Name)" | Out-Null
    $caNames += $ca.Name
}
$copyCmds = ($caNames | ForEach-Object { "cp /data/local/tmp/$_ `"`$dir`"/$_" }) -join "`n    "
# Shell scripts for the Android side must use LF only: this file is checked out with CRLF (.gitattributes),
# and a trailing CR breaks every command (e.g. "iptables: Garbage after port value").
$caScript = @"
inject_cacerts() {
    dir="`$1"
    bak="`$2"
    [ -d "`$dir" ] || return 0
    if ! mount | grep -q " `$dir "; then
        mkdir -p "`$bak"
        cp -a "`$dir"/* "`$bak"/ 2>/dev/null || true
        mount -t tmpfs tmpfs "`$dir"
        cp -a "`$bak"/* "`$dir"/ 2>/dev/null || true
    fi
    $copyCmds
    chown root:root "`$dir"/*
    chmod 644 "`$dir"/*
    chcon -R u:object_r:system_file:s0 "`$dir" 2>/dev/null || true
}
inject_cacerts /system/etc/security/cacerts /data/local/tmp/cacerts_backup
inject_cacerts /apex/com.android.conscrypt/cacerts /data/local/tmp/apex_cacerts_backup
"@
& $adb -s $serial shell ($caScript -replace "`r", "")

$natScript = @"
iptables -t nat -F OUTPUT
iptables -t nat -A OUTPUT -p udp --dport 53 -j DNAT --to-destination 10.0.2.2:$dnsPort
iptables -t nat -A OUTPUT -d 10.0.2.2 -p tcp --dport 443 -j DNAT --to-destination 10.0.2.2:$httpsPort
iptables -t nat -A OUTPUT -d 10.0.2.2 -p tcp --dport 80 -j DNAT --to-destination 10.0.2.2:$httpPort
iptables -t nat -A OUTPUT -d 10.0.2.2 -p tcp --dport 8080 -j DNAT --to-destination 10.0.2.2:$httpPort
"@
& $adb -s $serial shell ($natScript -replace "`r", "")
& $adb -s $serial shell "svc power stayon true; settings put secure immersive_mode_confirmations confirmed; settings put global policy_control immersive.full=*; settings put secure show_ime_with_hard_keyboard 0; settings put secure stylus_handwriting_enabled 0; settings put secure stylus_handwriting_default_value 0; settings put global stylus_handwriting_enabled 0; settings put secure spell_checker_enabled 0; pm disable-user --user 0 com.google.android.inputmethod.latin 2>/dev/null || true; pm disable-user --user 0 com.android.inputmethod.latin 2>/dev/null || true; cmd media_session volume --stream 3 --set $volStep 2>/dev/null || true; settings put system volume_music_speaker $volStep; settings put system volume_music_headset $volStep" | Out-Null

Set-LaunchProgress 70
# --- [4/5] Sync built mods (*.pak + Engine.ini) -------------------------------------------
Set-Status "Copying mod paks..."
$modsDir = Join-Path $buildDir "mods"
$paks = "$pkgDir/files/UE4Game/Game/Game/Saved/Paks"
$config = "$pkgDir/files/UE4Game/Game/Game/Saved/Config/Android"
& $adb -s $serial shell "mkdir -p $paks $config" | Out-Null
# Migrate any legacy PersistentDownloadDir DLC paks flat into Saved/Paks so UE4 mounts all 35 chunks
& $adb -s $serial shell "if [ -d $pkgDir/files/UE4Game/Game/Game/Saved/PersistentDownloadDir ]; then mv -f $pkgDir/files/UE4Game/Game/Game/Saved/PersistentDownloadDir/*/*.pak $paks/ 2>/dev/null || true; rm -rf $pkgDir/files/UE4Game/Game/Game/Saved/PersistentDownloadDir; fi" | Out-Null
# Retired pak: pakchunk9980_events overrode official DataTables for the removed Lua event director
& $adb -s $serial shell "rm -f $paks/pakchunk9980_events-Android_ASTC_P.pak" | Out-Null
$pakList = @(Get-ChildItem $modsDir -Filter "*.pak" -ErrorAction SilentlyContinue)
$pakIdx = 0
foreach ($pak in $pakList) {
    Set-Activity "Copying mod paks ($($pakIdx + 1)/$($pakList.Count)): $($pak.Name)"
    if ($pak.Name -eq "pakchunk9812_Costa-Android_ASTC_P.pak") {
        # [FF7FS local preservation] ANGLE on the API 35 AVD can put Costa's static
        # mesh buffers on a 256 MiB host-visible device heap. Let it use host memory
        # instead of exhausting that heap during RHI uploads. Keep other overrides.
        $angleProperty = "debug.angle.feature_overrides_disabled"
        $angleFlag = "preferDeviceLocalMemoryHostVisible"
        $disabled = [string](& $adb -s $serial shell getprop $angleProperty)
        if ($LASTEXITCODE -ne 0) { Fail "Cannot read the emulator ANGLE settings." }
        $disabled = $disabled.Trim()
        if (($disabled -split ':') -cnotcontains $angleFlag) {
            if ($disabled -notmatch '^[A-Za-z0-9_:*.-]*$') { Fail "Unexpected ANGLE feature list." }
            $disabled = if ($disabled) { "$disabled`:$angleFlag" } else { $angleFlag }
            & $adb -s $serial shell "setprop $angleProperty '$disabled'"
            if ($LASTEXITCODE -ne 0) { Fail "Cannot configure ANGLE for Costa." }
        }
        $active = [string](& $adb -s $serial shell getprop $angleProperty)
        if ($active.Trim() -cne $disabled) { Fail "Costa ANGLE buffer configuration was not applied." }
        Write-Host "Costa: ANGLE device-local buffer preference disabled."
        # [FF7FS local preservation] Skip the large optional scenery transfer on repeat starts.
        # Never expose a partially uploaded file to UE, even if the AVD runs out of space.
        $remote = "$paks/$($pak.Name)"
        $expected = (Get-FileHash -LiteralPath $pak.FullName -Algorithm SHA256).Hash
        if (-not $expected) { Fail "Cannot read the local Costa scenery pak." }
        $actual = [string](& $adb -s $serial shell "sha256sum '$remote' 2>/dev/null")
        if (($actual -split '\s+')[0] -ne $expected) {
            & $adb -s $serial push $pak.FullName "$remote.part" | Out-Null
            if ($LASTEXITCODE -ne 0) { Fail "Costa upload failed. Check the free space on Android /data." }
            $actual = [string](& $adb -s $serial shell "sha256sum '$remote.part'")
            if (($actual -split '\s+')[0] -ne $expected) { Fail "Costa upload verification failed." }
            & $adb -s $serial shell "mv '$remote.part' '$remote'" | Out-Null
            if ($LASTEXITCODE -ne 0) { Fail "Cannot activate the verified Costa scenery pak." }
        }
    } else {
        & $adb -s $serial push $pak.FullName "$paks/$($pak.Name)" | Out-Null
    }
    $pakIdx++
    if ($pakList.Count -gt 0) {
        Set-LaunchProgress (70.0 + (12.0 * $pakIdx / $pakList.Count))
    }
}
$engineIni = Join-Path $modsDir "Engine.ini"
if (Test-Path $engineIni) {
    Set-Activity "Applying settings.ini (Engine.ini, game settings)..."
    $tmpEngineIni = Join-Path $env:TEMP ("ff7fs_engine_" + $PID + ".ini")
    Build-PatchedEngineIni $engineIni $tmpEngineIni $userCfg
    & $adb -s $serial push $tmpEngineIni "$config/Engine.ini" | Out-Null
    Remove-Item $tmpEngineIni -Force -ErrorAction SilentlyContinue
}
if (Test-Path $settingsIniPath) {
    & $adb -s $serial push $settingsIniPath "$pkgDir/files/ff7fs_settings.ini" | Out-Null
}
& $adb -s $serial shell "owner=`$(stat -c %u:%g $pkgDir); chown `$owner $paks/*.pak $config/Engine.ini $pkgDir/files/ff7fs_settings.ini 2>/dev/null || true; chmod 666 $paks/*.pak $pkgDir/files/ff7fs_settings.ini 2>/dev/null || true"

& $adb -s $serial shell "rm -f $pkgDir/files/ff7fs_fps_meter" | Out-Null

# --- [5/5] Launch game & reveal emulator window cleanly -----------------------------------
# Self-heal: if the game package is missing (e.g. interrupted provisioning), reinstall splits now
$pmPath = "$(& $adb -s $serial shell "pm path $pkg" 2>$null)".Trim()
if ($pmPath -eq "") {
    Write-Host "Game package missing on AVD; reinstalling offline split APKs..."
    Set-Status "Installing the game in the emulator..."
    $apkDir = Join-Path $buildDir "apks"
    $apkSplits = @(
        (Join-Path $apkDir "$pkg.apk"),
        (Join-Path $apkDir "config.arm64_v8a.apk"),
        (Join-Path $apkDir "obbassets.apk")
    )
    & $adb -s $serial install-multiple -g $apkSplits[0] $apkSplits[1] $apkSplits[2] | Out-Null
    & $adb -s $serial shell "sync" 2>$null | Out-Null
    # Re-apply Saved/Paks ownership for the (possibly new) app UID
    & $adb -s $serial shell "owner=`$(stat -c %u:%g $pkgDir); chown -R `$owner $pkgDir/files 2>/dev/null || true; chmod 666 $paks/*.pak 2>/dev/null || true" | Out-Null
    $pmPath = "$(& $adb -s $serial shell "pm path $pkg" 2>$null)".Trim()
    if ($pmPath -eq "") {
        & $adb -s $serial emu kill 2>$null | Out-Null
        Fail "Failed to install the game files. Check userdata\logs\launcher.log."
    }
}

Set-Status "Opening Final Fantasy VII: The First Soldier..."
Set-LaunchProgress 86
$deviceOverlays = @("com.android.internal.emulation.pixel_6", "com.android.systemui.emulation.pixel_6")
for ($try = 0; $try -lt 10; $try++) {
    foreach ($overlay in $deviceOverlays) { & $adb -s $serial shell "cmd overlay disable --user 0 $overlay" 2>$null | Out-Null }
    Wait-Splash 1
    $enabled = "$(& $adb -s $serial shell "cmd overlay list | grep -F '[x]' | grep -F pixel_6" 2>$null)"
    if ($enabled.Trim() -eq "") { break }
}
& $adb -s $serial shell "monkey -p $pkg -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1"
Set-LaunchProgress 90
$deadline = (Get-Date).AddSeconds(60)
$launched = $false
do {
    Wait-Splash 1
    $resumed = "$(& $adb -s $serial shell "dumpsys activity activities | grep -m1 -E 'topResumedActivity|mResumedActivity'" 2>$null)"
    if ($resumed -match $pkg) { $launched = $true; Set-LaunchProgress 96; break }
} while ((Get-Date) -lt $deadline)

if (-not $launched) {
    Write-Host "Game activity did not start within 60s; aborting without revealing window."
    & $adb -s $serial emu kill 2>$null | Out-Null
    if ($emuProc -and -not $emuProc.WaitForExit(5000)) {
        Stop-Process -Id $emuProc.Id -Force -ErrorAction SilentlyContinue
    }
    Fail "The game did not start in time. Please try again."
}
Wait-Splash 3

$emuWindow = [FF7FSWindow]::Find($emuWindowTitle)
if ($emuWindow -eq [IntPtr]::Zero) { $emuWindow = [FF7FSWindow]::Find($gameWindowTitle) }
$gameIconObj = $null
$icoFile = Join-Path $buildDir "launcher\ff7fs.ico"
if (Test-Path $icoFile) {
    try { $gameIconObj = New-Object Drawing.Icon($icoFile) } catch {}
}
if ($emuWindow -ne [IntPtr]::Zero) {
    [FF7FSWindow]::SetTitle($emuWindow, $gameWindowTitle)
    [FF7FSWindow]::EnableMaximizeButton($emuWindow)
    if ($gameIconObj) { [FF7FSWindow]::SetIcon($emuWindow, $gameIconObj.Handle) }
    [FF7FSWindow]::HideSiblingWindows($emuWindow)
    $area = [Windows.Forms.Screen]::PrimaryScreen.WorkingArea
    [FF7FSWindow]::ShowWindow($emuWindow, $SW_RESTORE) | Out-Null
    [FF7FSWindow]::Center($emuWindow, $area.Left, $area.Top, $area.Width, $area.Height)
    [FF7FSWindow]::SetForegroundWindow($emuWindow) | Out-Null
    [FF7FSWindow]::HideSiblingWindows($emuWindow)
}

$mouseExe = Join-Path $buildDir "launcher\FF7FSMouse.exe"
$mouseLogPath = Join-Path $logDir "mouse.log"
if (Test-Path $mouseExe) {
    Get-Process FF7FSMouse -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    $mouseArgs = @("`"$adb`"", $serial, "/dev/input/event2", "/dev/input/event13", "`"$mouseLogPath`"", "--screen", "${lcdW}x${lcdH}", "--sens", "$mouseSens")
    if ($mouseInvY) { $mouseArgs += "--invert-y" }
    if ($startFs) { $mouseArgs += "--fullscreen" } elseif ($startMax) { $mouseArgs += "--start-maximized" }
    Start-Process -FilePath $mouseExe -ArgumentList $mouseArgs | Out-Null
}
Set-Progress 100
Write-Host "Ready."
$splash.Close()

if ($emuProc) {
    # Native PC game watchdog: persistent in-guest pidof loop (50ms granularity, zero adb-spawn
    # latency) hides the window immediately on crash/exit so the Android home screen never shows.
    $watchCmd = "while pidof $pkg >/dev/null 2>&1; do (sleep 0.05 2>/dev/null || sleep 1); done"
    $watchProc = Start-Process -FilePath $adb -ArgumentList @("-s", $serial, "shell", "`"$watchCmd`"") -WindowStyle Hidden -PassThru
    $null = $watchProc.Handle
    $tickCount = 0
    while (-not $emuProc.HasExited) {
        if ($watchProc.HasExited) {
            if ($emuWindow -ne [IntPtr]::Zero) {
                [FF7FSWindow]::ShowWindow($emuWindow, $SW_HIDE) | Out-Null
                [FF7FSWindow]::Park($emuWindow)
                [FF7FSWindow]::HideSiblingWindows($emuWindow)
            }
            Write-Host "Game exited or crashed; closing session cleanly."
            Get-Process FF7FSMouse -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
            & $adb -s $serial emu kill 2>$null | Out-Null
            if (-not $emuProc.WaitForExit(5000)) {
                Stop-Process -Id $emuProc.Id -Force -ErrorAction SilentlyContinue
            }
            break
        }
        $tickCount++
        if (($tickCount % 6) -eq 0 -and $emuWindow -ne [IntPtr]::Zero) {
            [FF7FSWindow]::SetTitle($emuWindow, $gameWindowTitle)
            [FF7FSWindow]::HideSiblingWindows($emuWindow)
        }
        Start-Sleep -Milliseconds 50
    }
    if ($watchProc -and -not $watchProc.HasExited) {
        Stop-Process -Id $watchProc.Id -Force -ErrorAction SilentlyContinue
    }
    Get-Process FF7FSMouse -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    if ($gameIconObj) { $gameIconObj.Dispose() }
    Stop-Monitor
    $otherEmu = Get-CimInstance Win32_Process -Filter "Name like 'qemu-system-%'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -match [regex]::Escape($avdName) }
    if (-not $otherEmu) {
        Stop-Started
        & $adb kill-server 2>$null
        Start-Sleep -Seconds 2
        Remove-Item -Path (Join-Path $avdDir "snapshots\default_boot") -Recurse -Force -ErrorAction SilentlyContinue
    }
}
Stop-Transcript | Out-Null
