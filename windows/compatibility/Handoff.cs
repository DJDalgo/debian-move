// SPDX-License-Identifier: GPL-3.0-or-later
using System;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;

namespace DebianMove {
    internal sealed class Ticket {
        public int Version { get; set; }
        public string Volume { get; set; }
        public long Issued { get; set; }
        public long Expiry { get; set; }
        public string Purpose { get; set; }
        public string Build { get; set; }
        public string ShortcutHash { get; set; }

        internal bool Valid(DateTime now, string expectedBuild) {
            return Version == 2 && Assessment.ValidId(ShortcutHash) && (Purpose == "after-usb" || Purpose == "after-check")
                && Assessment.ValidId(Volume) && Assessment.ValidId(Build) && Build == expectedBuild
                && Issued > 0 && Issued <= now.Ticks && Expiry > now.Ticks
                && Expiry - Issued <= TimeSpan.FromDays(7).Ticks;
        }
        internal bool Matches(Assessment result, DateTime now, string expectedBuild) {
            return Valid(now, expectedBuild) && result != null && result.WellFormed() && result.Fingerprint == Volume;
        }
    }

    // Sign-in only opens the guided verification page for the consenting user.
    // It never launches a privileged command, schedules a repair or restarts.
    internal static class Handoff {
        internal static readonly string Folder = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Debian Move", "Compatibility");
        static readonly string State = Path.Combine(Folder, "return.bin");
        static readonly byte[] Context = Encoding.UTF8.GetBytes("Debian Move / return / v1");
        static string Installed { get { return Path.Combine(Folder, "Compatibility-" +
            typeof(Handoff).Module.ModuleVersionId.ToString("N") + ".exe"); } }

        // A visible, per-user Startup shortcut works without an elevated
        // scheduled task. Only the signed-in user can approve a reminder.
        static string StartupLink() {
            string startup = Environment.GetFolderPath(Environment.SpecialFolder.Startup);
            if (String.IsNullOrEmpty(startup) || !Directory.Exists(startup) ||
                startup.StartsWith(@"\\", StringComparison.Ordinal) ||
                new DriveInfo(Path.GetPathRoot(startup)).DriveType != DriveType.Fixed)
                throw new IOException();
            for (var dir = new DirectoryInfo(startup); dir != null; dir = dir.Parent)
                if ((dir.Attributes & FileAttributes.ReparsePoint) != 0) throw new IOException();
            return Path.Combine(startup, "Debian Move - Verify Windows.lnk");
        }
        internal static string HashShortcut(string path) {
            var info = new FileInfo(path);
            if ((info.Attributes & FileAttributes.ReparsePoint) != 0 || info.Length < 64 || info.Length > 65536)
                throw new InvalidDataException();
            using (var stream = File.OpenRead(path))
            using (var hash = SHA256.Create()) return Assessment.Hex(hash.ComputeHash(stream));
        }
        internal static bool MatchesShortcut(Ticket ticket, string path) {
            return ticket != null && Assessment.ValidId(ticket.ShortcutHash) && File.Exists(path) &&
                HashShortcut(path) == ticket.ShortcutHash;
        }
        internal static bool Registered(Ticket ticket) {
            return MatchesShortcut(ticket, StartupLink());
        }
        internal static void EnsureLocal() {
            if (Folder.StartsWith(@"\\", StringComparison.Ordinal)) throw new IOException();
            var folder = Directory.CreateDirectory(Folder);
            for (var p = folder; p != null; p = p.Parent)
                if ((p.Attributes & FileAttributes.ReparsePoint) != 0) throw new IOException();
        }
        internal static Ticket Load() {
            if (!File.Exists(State)) return null;
            var file = new FileInfo(State);
            if ((file.Attributes & FileAttributes.ReparsePoint) != 0 || file.Length < 64 || file.Length > 4096)
                throw new InvalidDataException();
            byte[] data = ProtectedData.Unprotect(File.ReadAllBytes(State), Context, DataProtectionScope.CurrentUser);
            return new JavaScriptSerializer().Deserialize<Ticket>(Encoding.UTF8.GetString(data));
        }
        internal static void Cancel() {
            EnsureLocal();
            string link = StartupLink();
            if (File.Exists(link)) {
                if (!MatchesShortcut(Load(), link)) throw new InvalidDataException();
                File.Delete(link);
            }
            if (File.Exists(State)) File.Delete(State);
        }
        internal static Ticket Register(Assessment current, string purpose) {
            if (Actions.Admin || !current.WellFormed() || (purpose == "after-usb" ? !current.MayPrepare()
                    : purpose != "after-check" || !current.SafeToCheck() || current.CheckPending != true))
                throw new InvalidOperationException();
            var now = DateTime.UtcNow;
            EnsureLocal();
            string link = StartupLink();
            if (File.Exists(link) || File.Exists(State)) throw new InvalidOperationException();
            string staged = Path.Combine(Folder, Guid.NewGuid().ToString("N") + ".lnk");
            bool stateCreated = false, registered = false;
            var ticket = new Ticket { Version = 2, Volume = current.Fingerprint, Issued = now.Ticks,
                Expiry = now.AddDays(7).Ticks, Purpose = purpose, Build = Build.IsoHash };
            try {
                Media.InstallHelper(Installed);
                dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell", true));
                dynamic shortcut = shell.CreateShortcut(staged);
                shortcut.TargetPath = Installed;
                shortcut.Arguments = "--return";
                shortcut.WorkingDirectory = Environment.SystemDirectory;
                shortcut.Description = "Finish your Windows checks after Debian Move setup.";
                shortcut.Save();
                dynamic check = shell.CreateShortcut(staged);
                if (!String.Equals((string)check.TargetPath, Installed, StringComparison.OrdinalIgnoreCase) ||
                        (string)check.Arguments != "--return") throw new InvalidDataException();
                ticket.ShortcutHash = HashShortcut(staged);
                if (!ticket.Valid(now, Build.IsoHash)) throw new InvalidDataException();
                var data = Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(ticket));
                var encoded = ProtectedData.Protect(data, Context, DataProtectionScope.CurrentUser);
                using (var stream = new FileStream(State, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
                    stateCreated = true;
                    stream.Write(encoded, 0, encoded.Length);
                    stream.Flush(true);
                }
                // Do not replace an existing shortcut, even one of the same name.
                File.Move(staged, link);
                registered = true;
                var saved = Load();
                if (!saved.Matches(current, DateTime.UtcNow, Build.IsoHash) || !MatchesShortcut(saved, link))
                    throw new InvalidOperationException();
                return saved;
            } catch {
                if (registered && MatchesShortcut(ticket, link)) File.Delete(link);
                if (stateCreated) File.Delete(State);
                throw;
            } finally {
                if (File.Exists(staged)) File.Delete(staged);
            }
        }
    }
}
