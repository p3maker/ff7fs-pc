// FF7FS mouse bridge: PC mouse + keyboard play on the Android emulator.
//
// The emulator turns the PC mouse into a finger on the touch screen, so the game has no mouse look.
// This helper runs next to the emulator. V (while the emulator window has focus) captures the mouse:
// an invisible, never-activated window covers the game screen, so clicks and movement come here while
// the keyboard (WASD...) keeps going to the emulator. Raw mouse movement drags an invisible extra
// finger (multi-touch slot 9) over an empty area of the screen, which is the game's own touch camera.
// Left button = fire (key P), right button = aim/zoom (key I), middle button or V = release.
// Events are written straight into the Android input devices through two long-lived
// "adb exec-in cat > /dev/input/eventN" pipes.
//
//     FF7FSMouse.exe <adb.exe> <serial> [touch device] [keyboard device]
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

static class FF7FSMouse
{
    // Screen of the AVD (default landscape hw.lcd 2400x1080) and the touch device range (0..32767)
    const int TouchMax = 32767;
    static int ScreenW = 2400, ScreenH = 1080;
    // Where the camera finger is put down: right of center, above the bottom HUD buttons
    static int AnchorX = 1500, AnchorY = 430;
    // How far the finger may travel before it is lifted and put down again at the anchor
    static int RangeX = 650, RangeY = 330;
    const int Slot = 9;
    static double Sensitivity = 1.0;   // screen pixels of finger travel per PC mouse count
    static bool InvertY = false;
    static bool StartMaximized = false, StartFullscreen = false, AppliedStartupMode = false;

    const ushort EV_SYN = 0, EV_KEY = 1, EV_ABS = 3;
    const ushort ABS_MT_SLOT = 0x2f, ABS_MT_TOUCH_MAJOR = 0x30, ABS_MT_POSITION_X = 0x35, ABS_MT_POSITION_Y = 0x36,
                 ABS_MT_TOOL_TYPE = 0x37, ABS_MT_TRACKING_ID = 0x39, ABS_MT_PRESSURE = 0x3a;
    const ushort KEY_P = 25, KEY_I = 23;

    static Stream touch, keys;
    static readonly object writeLock = new object();
    static bool fingerDown;
    static int fingerX, fingerY, trackingId = 4000;
    static double carryX, carryY;
    static StreamWriter log;
    static string windowSuffix;   // ":5558" (title "Android Emulator - FF7FS_API35:5558"); never another emulator
    static Overlay overlay;
    static bool hotkeyOn;
    static bool isMaximized, isBorderless;
    static RECT savedRect, cachedEmuRect;
    static IntPtr cachedEmulator;
    static int savedStyle, missingTicks;
    static long lastMaxToggleTick;
    static IntPtr mouseHook = IntPtr.Zero;
    static LowLevelMouseProc mouseHookProc;

    [STAThread]
    static int Main(string[] args)
    {
        try { SetProcessDPIAware(); } catch (Exception) { }
        if (args.Length < 2)
        {
            return 2;
        }
        string adb = args[0], serial = args[1];
        windowSuffix = ":" + serial.Substring(serial.LastIndexOf('-') + 1);
        string touchDevice = args.Length > 2 ? args[2] : "/dev/input/event2";
        string keyDevice = args.Length > 3 ? args[3] : "/dev/input/event13";
        string logPath = args.Length > 4 ? args[4] : ResolveDefaultLogPath();
        for (int i = 5; i < args.Length; i++)
        {
            string a = args[i];
            if (a == "--sens" && i + 1 < args.Length)
            {
                double v;
                if (double.TryParse(args[++i], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out v))
                    Sensitivity = Math.Max(0.1, Math.Min(10.0, v));
            }
            else if (a == "--invert-y")
            {
                InvertY = true;
            }
            else if (a == "--start-maximized")
            {
                StartMaximized = true;
            }
            else if (a == "--fullscreen")
            {
                StartFullscreen = true;
            }
            else if (a == "--screen" && i + 1 < args.Length)
            {
                string[] parts = args[++i].ToLowerInvariant().Split('x');
                int sw, sh;
                if (parts.Length == 2 && int.TryParse(parts[0], out sw) && int.TryParse(parts[1], out sh) && sw >= 640 && sh >= 360)
                {
                    ScreenW = sw;
                    ScreenH = sh;
                    AnchorX = (int)Math.Round(sw * 1500.0 / 2400.0);
                    AnchorY = (int)Math.Round(sh * 430.0 / 1080.0);
                    RangeX = (int)Math.Round(sw * 650.0 / 2400.0);
                    RangeY = (int)Math.Round(sh * 330.0 / 1080.0);
                }
            }
        }
        try
        {
            string logDir = Path.GetDirectoryName(logPath);
            if (!string.IsNullOrEmpty(logDir)) Directory.CreateDirectory(logDir);
            log = new StreamWriter(logPath, false);
            log.AutoFlush = true;
        }
        catch (Exception)
        {
            log = StreamWriter.Null;
        }
        Log(string.Format(System.Globalization.CultureInfo.InvariantCulture,
            "config: screen={0}x{1} sens={2:0.00} invertY={3} startMax={4} startFs={5}",
            ScreenW, ScreenH, Sensitivity, InvertY, StartMaximized, StartFullscreen));

        try
        {
            touch = OpenPipe(adb, serial, touchDevice);
            keys = OpenPipe(adb, serial, keyDevice);
            Log("pipes open: " + touchDevice + ", " + keyDevice);
        }
        catch (Exception ex)
        {
            Log("pipe open warning: " + ex.Message);
        }

        overlay = new Overlay();
        IntPtr handle = overlay.Handle;   // creates the (hidden) window for the hotkey and raw input

        mouseHookProc = MouseHookCallback;
        mouseHook = SetWindowsHookEx(WH_MOUSE_LL, mouseHookProc, GetModuleHandle(null), 0);
        Log("mouse hook: " + (mouseHook != IntPtr.Zero ? "ok" : "failed"));

        var timer = new Timer { Interval = 40 };
        timer.Tick += (s, e) =>
        {
            IntPtr emulator = FindEmulator();
            if (emulator == IntPtr.Zero)
            {
                missingTicks++;
                if (missingTicks >= 25)
                {
                    Log("emulator window gone; exiting");
                    Application.Exit();
                }
                return;
            }
            missingTicks = 0;
            cachedEmulator = emulator;
            if (!AppliedStartupMode)
            {
                AppliedStartupMode = true;
                if (StartFullscreen)
                {
                    ToggleBorderlessFullscreen(emulator);
                }
                else if (StartMaximized)
                {
                    ToggleMaximize(emulator);
                }
            }
            GetWindowRect(emulator, out cachedEmuRect);

            // V (mouse look) and F11 (borderless fullscreen) are ours only while the emulator is in front
            bool front = GetForegroundWindow() == emulator;
            if (front != hotkeyOn)
            {
                hotkeyOn = front;
                if (front)
                {
                    RegisterHotKey(handle, 1, MOD_NOREPEAT, (uint)Keys.V);
                    RegisterHotKey(handle, 2, MOD_NOREPEAT, (uint)Keys.F11);
                }
                else
                {
                    UnregisterHotKey(handle, 1);
                    UnregisterHotKey(handle, 2);
                }
            }
            if (overlay.Captured && !front)
            {
                overlay.Release("emulator lost focus");
            }
        };
        timer.Start();
        Application.ApplicationExit += (s, e) =>
        {
            if (mouseHook != IntPtr.Zero) { UnhookWindowsHookEx(mouseHook); mouseHook = IntPtr.Zero; }
            if (overlay.Captured) overlay.Release("exit");
        };
        Application.Run();
        return 0;
    }

    static string ResolveDefaultLogPath()
    {
        string baseDir = AppDomain.CurrentDomain.BaseDirectory;
        string p1 = Path.GetFullPath(Path.Combine(baseDir, "..", "logs", "mouse.log"));
        if (Directory.Exists(Path.GetDirectoryName(p1))) return p1;
        string p2 = Path.GetFullPath(Path.Combine(baseDir, "..", "..", "userdata", "logs", "mouse.log"));
        if (Directory.Exists(Path.GetDirectoryName(p2))) return p2;
        return p1;
    }

    static IntPtr MouseHookCallback(int nCode, IntPtr wParam, IntPtr lParam)
    {
        if (nCode >= 0 && wParam == (IntPtr)WM_LBUTTONDOWN && overlay != null && !overlay.Captured)
        {
            IntPtr emu = cachedEmulator;
            if (emu != IntPtr.Zero)
            {
                var info = (MSLLHOOKSTRUCT)Marshal.PtrToStructure(lParam, typeof(MSLLHOOKSTRUCT));
                int x = info.pt.X, y = info.pt.Y;
                RECT r = cachedEmuRect;
                // Fast O(1) filter: only inspect clicks in the top titlebar strip of the emulator window
                if (x >= r.Left && x <= r.Right && y >= r.Top - 8 && y <= r.Top + 64)
                {
                    PostMessage(overlay.Handle, WM_APP_CHECK_MAX, (IntPtr)x, (IntPtr)y);
                }
            }
        }
        return CallNextHookEx(mouseHook, nCode, wParam, lParam);
    }

    static void HandlePotentialMaximizeClick(int x, int y)
    {
        IntPtr emu = FindEmulator();
        if (emu == IntPtr.Zero) return;
        IntPtr lp = (IntPtr)(((y & 0xFFFF) << 16) | (x & 0xFFFF));
        int hit = SendMessage(emu, WM_NCHITTEST, IntPtr.Zero, lp).ToInt32();
        bool isMaxHit = (hit == HTMAXBUTTON);
        if (!isMaxHit)
        {
            // Fallback via exact OS-reported Maximize button rect (handles Windows 11 DWM / Qt6 quirks)
            var tbi = new TITLEBARINFOEX { cbSize = (uint)Marshal.SizeOf(typeof(TITLEBARINFOEX)) };
            if (SendMessage(emu, WM_GETTITLEBARINFOEX, IntPtr.Zero, ref tbi) != IntPtr.Zero)
            {
                RECT mb = tbi.rgrect[3]; // index 3 = Maximize button
                if (mb.Right > mb.Left && mb.Bottom > mb.Top &&
                    x >= mb.Left && x <= mb.Right && y >= mb.Top && y <= mb.Bottom)
                {
                    isMaxHit = true;
                }
            }
        }
        if (isMaxHit)
        {
            long now = Environment.TickCount;
            if (Math.Abs(now - lastMaxToggleTick) < 250) return;
            lastMaxToggleTick = now;
            ToggleMaximize(emu);
        }
    }

    static IntPtr FindEmulator()
    {
        var qemuPids = new HashSet<uint>();
        foreach (var p in Process.GetProcessesByName("qemu-system-x86_64"))
        {
            try { qemuPids.Add((uint)p.Id); } catch (Exception) { }
        }
        if (qemuPids.Count == 0) return IntPtr.Zero;

        IntPtr found = IntPtr.Zero;
        EnumWindows((h, l) =>
        {
            uint pid;
            GetWindowThreadProcessId(h, out pid);
            if (!qemuPids.Contains(pid) || !IsWindowVisible(h)) return true;
            var sb = new StringBuilder(256);
            GetWindowText(h, sb, sb.Capacity);
            string title = sb.ToString();
            if (title == "FF7 The First Soldier" || title.EndsWith(windowSuffix))
            {
                found = h;
                return false;
            }
            return true;
        }, IntPtr.Zero);
        return found;
    }

    static void ToggleMaximize(IntPtr emulator)
    {
        if (isBorderless)
        {
            ToggleBorderlessFullscreen(emulator);
            return;
        }
        if (!isMaximized)
        {
            GetWindowRect(emulator, out savedRect);
            Rectangle wa = Screen.FromHandle(emulator).WorkingArea;
            SetWindowPos(emulator, IntPtr.Zero, wa.Left, wa.Top, wa.Width, wa.Height, SWP_NOZORDER | SWP_FRAMECHANGED);
            RECT after;
            GetWindowRect(emulator, out after);
            if ((after.Right - after.Left) < wa.Width - 80)
            {
                ShowWindow(emulator, SW_MAXIMIZE);
            }
            isMaximized = true;
            Log("maximized to " + wa.Width + "x" + wa.Height);
        }
        else
        {
            ShowWindow(emulator, SW_RESTORE);
            int w = Math.Max(640, savedRect.Right - savedRect.Left);
            int h = Math.Max(360, savedRect.Bottom - savedRect.Top);
            SetWindowPos(emulator, IntPtr.Zero, savedRect.Left, savedRect.Top, w, h, SWP_NOZORDER | SWP_FRAMECHANGED);
            isMaximized = false;
            Log("restored to " + w + "x" + h);
        }
    }

    static void ToggleBorderlessFullscreen(IntPtr emulator)
    {
        if (!isBorderless)
        {
            if (!isMaximized)
            {
                GetWindowRect(emulator, out savedRect);
            }
            savedStyle = GetWindowLong(emulator, GWL_STYLE);
            int fsStyle = savedStyle & ~(WS_CAPTION | WS_THICKFRAME);
            SetWindowLong(emulator, GWL_STYLE, fsStyle);
            Rectangle b = Screen.FromHandle(emulator).Bounds;
            SetWindowPos(emulator, IntPtr.Zero, b.Left, b.Top, b.Width, b.Height, SWP_NOZORDER | SWP_FRAMECHANGED);
            isBorderless = true;
            Log("borderless fullscreen " + b.Width + "x" + b.Height);
        }
        else
        {
            SetWindowLong(emulator, GWL_STYLE, savedStyle);
            int w = Math.Max(640, savedRect.Right - savedRect.Left);
            int h = Math.Max(360, savedRect.Bottom - savedRect.Top);
            SetWindowPos(emulator, IntPtr.Zero, savedRect.Left, savedRect.Top, w, h, SWP_NOZORDER | SWP_FRAMECHANGED);
            isBorderless = false;
            isMaximized = false;
            Log("exited borderless fullscreen");
        }
    }

    static Stream OpenPipe(string adb, string serial, string device)
    {
        var psi = new ProcessStartInfo(adb, "-s " + serial + " exec-in \"cat > " + device + "\"")
        {
            UseShellExecute = false, RedirectStandardInput = true, CreateNoWindow = true
        };
        return Process.Start(psi).StandardInput.BaseStream;
    }

    // ---- capture overlay -------------------------------------------------------------------

    class Overlay : Form
    {
        public bool Captured;

        public Overlay()
        {
            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = false;
            TopMost = true;
            BackColor = Color.Black;
            Opacity = 0.01;   // layered and practically invisible, but still hit by the mouse
            StartPosition = FormStartPosition.Manual;
            Cursor = MakeBlankCursor();
        }

        protected override bool ShowWithoutActivation { get { return true; } }

        protected override CreateParams CreateParams
        {
            get
            {
                var cp = base.CreateParams;
                cp.ExStyle |= WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST;
                return cp;
            }
        }

        protected override void WndProc(ref Message m)
        {
            switch (m.Msg)
            {
                case WM_APP_CHECK_MAX:
                    HandlePotentialMaximizeClick(m.WParam.ToInt32(), m.LParam.ToInt32());
                    return;
                case WM_MOUSEACTIVATE:
                    m.Result = (IntPtr)MA_NOACTIVATE;   // the keyboard stays with the emulator
                    return;
                case WM_HOTKEY:
                    if (m.WParam.ToInt32() == 2)
                    {
                        IntPtr emu = FindEmulator();
                        if (emu != IntPtr.Zero) ToggleBorderlessFullscreen(emu);
                        return;
                    }
                    if (Captured) Release("V"); else Capture();
                    return;
                case WM_INPUT:
                    if (Captured) ReadRawMouse(m.LParam);
                    break;
                case WM_LBUTTONDOWN: if (Captured) Key(KEY_P, 1); return;
                case WM_LBUTTONUP: if (Captured) Key(KEY_P, 0); return;
                case WM_RBUTTONDOWN: if (Captured) Key(KEY_I, 1); return;
                case WM_RBUTTONUP: if (Captured) Key(KEY_I, 0); return;
                case WM_MBUTTONDOWN: if (Captured) Release("middle button"); return;
            }
            base.WndProc(ref m);
        }

        new void Capture()
        {
            IntPtr emulator = FindEmulator();
            if (emulator == IntPtr.Zero)
            {
                return;
            }
            RECT rect;
            GetWindowRect(emulator, out rect);
            int w = rect.Right - rect.Left, h = rect.Bottom - rect.Top;
            Bounds = new Rectangle(rect.Left, rect.Top, w, h);
            Show();
            SetWindowPos(Handle, HWND_TOPMOST, rect.Left, rect.Top, w, h, SWP_NOACTIVATE | SWP_SHOWWINDOW);
            var device = new RAWINPUTDEVICE { usUsagePage = 1, usUsage = 2, dwFlags = RIDEV_INPUTSINK, hwndTarget = Handle };
            RegisterRawInputDevices(new[] { device }, 1, (uint)Marshal.SizeOf(typeof(RAWINPUTDEVICE)));
            System.Windows.Forms.Cursor.Position = new System.Drawing.Point(rect.Left + w / 2, rect.Top + h / 2);
            var clip = new RECT { Left = rect.Left + 40, Top = rect.Top + 60, Right = rect.Right - 40, Bottom = rect.Bottom - 40 };
            ClipCursor(ref clip);
            carryX = carryY = 0;
            Captured = true;
            Log("captured " + w + "x" + h);
        }

        public void Release(string why)
        {
            Captured = false;
            ClipCursor(IntPtr.Zero);
            var device = new RAWINPUTDEVICE { usUsagePage = 1, usUsage = 2, dwFlags = RIDEV_REMOVE, hwndTarget = IntPtr.Zero };
            RegisterRawInputDevices(new[] { device }, 1, (uint)Marshal.SizeOf(typeof(RAWINPUTDEVICE)));
            Hide();
            FingerUp();
            Key(KEY_P, 0);
            Key(KEY_I, 0);
            Log("released: " + why);
        }

        void ReadRawMouse(IntPtr hRawInput)
        {
            uint size = 0;
            uint header = (uint)Marshal.SizeOf(typeof(RAWINPUTHEADER));
            GetRawInputData(hRawInput, RID_INPUT, IntPtr.Zero, ref size, header);
            IntPtr buffer = Marshal.AllocHGlobal((int)size);
            try
            {
                if (GetRawInputData(hRawInput, RID_INPUT, buffer, ref size, header) != size)
                {
                    return;
                }
                var raw = (RAWINPUTMOUSE)Marshal.PtrToStructure(buffer, typeof(RAWINPUTMOUSE));
                if (raw.header.dwType == RIM_TYPEMOUSE && (raw.usFlags & MOUSE_MOVE_ABSOLUTE) == 0)
                {
                    MoveCamera(raw.lLastX, raw.lLastY);
                }
            }
            finally
            {
                Marshal.FreeHGlobal(buffer);
            }
        }

        static Cursor MakeBlankCursor()
        {
            var andMask = new byte[128];
            var xorMask = new byte[128];
            for (int i = 0; i < andMask.Length; i++) andMask[i] = 0xff;
            return new Cursor(CreateCursor(IntPtr.Zero, 0, 0, 32, 32, andMask, xorMask));
        }
    }

    // ---- camera finger ---------------------------------------------------------------------

    static void MoveCamera(int dx, int dy)
    {
        if (dx == 0 && dy == 0)
        {
            return;
        }
        carryX += dx * Sensitivity;
        carryY += (InvertY ? -dy : dy) * Sensitivity;
        int mx = (int)carryX, my = (int)carryY;
        carryX -= mx;
        carryY -= my;
        if (!fingerDown)
        {
            FingerDown(AnchorX, AnchorY);
        }
        int nx = fingerX + mx, ny = fingerY + my;
        if (Math.Abs(nx - AnchorX) > RangeX || Math.Abs(ny - AnchorY) > RangeY)
        {
            // out of room: lift the finger and put it down again at the anchor
            FingerUp();
            FingerDown(AnchorX, AnchorY);
            nx = AnchorX + mx;
            ny = AnchorY + my;
        }
        fingerX = nx;
        fingerY = ny;
        Touch(ABS_MT_POSITION_X, ToTouchX(nx), ABS_MT_POSITION_Y, ToTouchY(ny));
    }

    static void FingerDown(int x, int y)
    {
        fingerDown = true;
        fingerX = x;
        fingerY = y;
        trackingId = trackingId >= 65000 ? 4000 : trackingId + 1;
        lock (writeLock)
        {
            var b = new MemoryStream();
            Ev(b, EV_ABS, ABS_MT_SLOT, Slot);
            Ev(b, EV_ABS, ABS_MT_TRACKING_ID, trackingId);
            Ev(b, EV_ABS, ABS_MT_TOOL_TYPE, 0);
            Ev(b, EV_ABS, ABS_MT_TOUCH_MAJOR, 8);
            Ev(b, EV_ABS, ABS_MT_PRESSURE, 128);
            Ev(b, EV_ABS, ABS_MT_POSITION_X, ToTouchX(x));
            Ev(b, EV_ABS, ABS_MT_POSITION_Y, ToTouchY(y));
            Ev(b, EV_ABS, ABS_MT_SLOT, 0);   // leave the emulator's own finger (slot 0) selected
            Ev(b, EV_SYN, 0, 0);
            Send(touch, b);
        }
    }

    static void FingerUp()
    {
        if (!fingerDown)
        {
            return;
        }
        fingerDown = false;
        lock (writeLock)
        {
            var b = new MemoryStream();
            Ev(b, EV_ABS, ABS_MT_SLOT, Slot);
            Ev(b, EV_ABS, ABS_MT_TRACKING_ID, -1);
            Ev(b, EV_ABS, ABS_MT_SLOT, 0);
            Ev(b, EV_SYN, 0, 0);
            Send(touch, b);
        }
    }

    static void Touch(ushort codeX, int x, ushort codeY, int y)
    {
        lock (writeLock)
        {
            var b = new MemoryStream();
            Ev(b, EV_ABS, ABS_MT_SLOT, Slot);
            Ev(b, EV_ABS, codeX, x);
            Ev(b, EV_ABS, codeY, y);
            Ev(b, EV_ABS, ABS_MT_SLOT, 0);
            Ev(b, EV_SYN, 0, 0);
            Send(touch, b);
        }
    }

    static int ToTouchX(int x) { return Math.Max(0, Math.Min(TouchMax, x * TouchMax / (ScreenW - 1))); }
    static int ToTouchY(int y) { return Math.Max(0, Math.Min(TouchMax, y * TouchMax / (ScreenH - 1))); }

    // ---- keys ------------------------------------------------------------------------------

    static void Key(ushort code, int value)
    {
        lock (writeLock)
        {
            var b = new MemoryStream();
            Ev(b, EV_KEY, code, value);
            Ev(b, EV_SYN, 0, 0);
            Send(keys, b);
        }
    }

    // struct input_event on x86_64: timeval (2 x 8 bytes), u16 type, u16 code, s32 value
    static void Ev(MemoryStream b, ushort type, ushort code, int value)
    {
        b.Write(new byte[16], 0, 16);
        b.Write(BitConverter.GetBytes(type), 0, 2);
        b.Write(BitConverter.GetBytes(code), 0, 2);
        b.Write(BitConverter.GetBytes(value), 0, 4);
    }

    static void Send(Stream pipe, MemoryStream b)
    {
        if (pipe == null) return;
        try
        {
            pipe.Write(b.GetBuffer(), 0, (int)b.Length);
            pipe.Flush();
        }
        catch (Exception e)
        {
            Log("write failed: " + e.Message);
        }
    }

    static void Log(string message)
    {
        try { log.WriteLine(DateTime.Now.ToString("HH:mm:ss ") + message); } catch (Exception) { }
    }

    // ---- Win32 -----------------------------------------------------------------------------

    [StructLayout(LayoutKind.Sequential)] struct RECT { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)] struct POINT { public int X, Y; }
    [StructLayout(LayoutKind.Sequential)]
    struct MSLLHOOKSTRUCT { public POINT pt; public uint mouseData, flags, time; public IntPtr dwExtraInfo; }
    [StructLayout(LayoutKind.Sequential)]
    struct TITLEBARINFOEX
    {
        public uint cbSize;
        public RECT rcTitleBar;
        [MarshalAs(UnmanagedType.ByValArray, SizeConst = 6)] public uint[] rgstate;
        [MarshalAs(UnmanagedType.ByValArray, SizeConst = 6)] public RECT[] rgrect;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct RAWINPUTDEVICE { public ushort usUsagePage, usUsage; public uint dwFlags; public IntPtr hwndTarget; }
    [StructLayout(LayoutKind.Sequential)]
    struct RAWINPUTHEADER { public uint dwType, dwSize; public IntPtr hDevice, wParam; }
    [StructLayout(LayoutKind.Sequential)]
    struct RAWINPUTMOUSE
    {
        public RAWINPUTHEADER header;
        public ushort usFlags;
        public ushort padding;
        public ushort usButtonFlags, usButtonData;
        public uint ulRawButtons;
        public int lLastX, lLastY;
        public uint ulExtraInformation;
    }

    const int GWL_STYLE = -16, WS_CAPTION = 0x00C00000, WS_THICKFRAME = 0x00040000;
    const int WM_NCHITTEST = 0x0084, HTMAXBUTTON = 9, WM_GETTITLEBARINFOEX = 0x033F;
    const int WM_APP_CHECK_MAX = 0x8001, WH_MOUSE_LL = 14, SW_MAXIMIZE = 3, SW_RESTORE = 9;
    const int WS_EX_NOACTIVATE = 0x08000000, WS_EX_TOOLWINDOW = 0x80, WS_EX_TOPMOST = 0x8;
    const int WM_MOUSEACTIVATE = 0x21, MA_NOACTIVATE = 3, WM_HOTKEY = 0x312, WM_INPUT = 0xff;
    const int WM_LBUTTONDOWN = 0x201, WM_LBUTTONUP = 0x202, WM_RBUTTONDOWN = 0x204, WM_RBUTTONUP = 0x205, WM_MBUTTONDOWN = 0x207;
    const uint MOD_NOREPEAT = 0x4000, RIDEV_INPUTSINK = 0x100, RIDEV_REMOVE = 0x1, RID_INPUT = 0x10000003,
               RIM_TYPEMOUSE = 0, MOUSE_MOVE_ABSOLUTE = 1, SWP_NOZORDER = 0x4, SWP_NOACTIVATE = 0x10,
               SWP_FRAMECHANGED = 0x20, SWP_SHOWWINDOW = 0x40;
    static readonly IntPtr HWND_TOPMOST = new IntPtr(-1);

    delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
    delegate IntPtr LowLevelMouseProc(int nCode, IntPtr wParam, IntPtr lParam);

    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumWindowsProc callback, IntPtr lParam);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr hwnd, int id, uint modifiers, uint vk);
    [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr hwnd, int id);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr hwnd, out RECT rect);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr hwnd, IntPtr after, int x, int y, int w, int h, uint flags);
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr hwnd, int index);
    [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr hwnd, int index, int value);
    [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr hwnd, int msg, IntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr hwnd, int msg, IntPtr wParam, ref TITLEBARINFOEX lParam);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr hwnd, int msg, IntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll", SetLastError = true)] static extern IntPtr SetWindowsHookEx(int idHook, LowLevelMouseProc lpfn, IntPtr hMod, uint dwThreadId);
    [DllImport("user32.dll", SetLastError = true)] static extern bool UnhookWindowsHookEx(IntPtr hhk);
    [DllImport("user32.dll")] static extern IntPtr CallNextHookEx(IntPtr hhk, int nCode, IntPtr wParam, IntPtr lParam);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern IntPtr GetModuleHandle(string lpModuleName);
    [DllImport("user32.dll")] static extern bool ClipCursor(ref RECT rect);
    [DllImport("user32.dll")] static extern bool ClipCursor(IntPtr rect);
    [DllImport("user32.dll")] static extern bool RegisterRawInputDevices(RAWINPUTDEVICE[] devices, uint count, uint size);
    [DllImport("user32.dll")] static extern uint GetRawInputData(IntPtr hRawInput, uint command, IntPtr data, ref uint size, uint headerSize);
    [DllImport("user32.dll")] static extern IntPtr CreateCursor(IntPtr inst, int x, int y, int w, int h, byte[] andMask, byte[] xorMask);
}
