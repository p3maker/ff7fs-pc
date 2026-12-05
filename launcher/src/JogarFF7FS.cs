// "Play FF7FS.exe": runs launcher\iniciar.ps1 hidden (no terminal window).
// Built automatically by bootstrap/build_all.py using Windows built-in csc.exe.
using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

static class JogarFF7FS
{
    [STAThread]
    static void Main()
    {
        string baseDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
        string rootDir = baseDir;
        string script = Path.Combine(rootDir, "launcher", "iniciar.ps1");
        if (!File.Exists(script))
        {
            // Also support running from build\Play FF7FS.exe
            DirectoryInfo parent = Directory.GetParent(baseDir);
            if (parent != null)
            {
                string alt = Path.Combine(parent.FullName, "launcher", "iniciar.ps1");
                if (File.Exists(alt))
                {
                    rootDir = parent.FullName;
                    script = alt;
                }
            }
        }
        if (!File.Exists(script))
        {
            MessageBox.Show(
                "Launcher script not found:\n" + script,
                "Final Fantasy VII: The First Soldier",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
            return;
        }
        var info = new ProcessStartInfo(
            "powershell.exe",
            "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"" + script + "\""
        );
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        info.WorkingDirectory = rootDir;
        Process.Start(info);
    }
}
