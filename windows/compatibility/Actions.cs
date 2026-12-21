// SPDX-License-Identifier: GPL-3.0-or-later
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;

namespace DebianMove {
    internal static class Actions {
        internal static string Executable { get { return Assembly.GetExecutingAssembly().Location; } }
        internal static bool Admin {
            get {
                using (var id = WindowsIdentity.GetCurrent())
                    return new WindowsPrincipal(id).IsInRole(WindowsBuiltInRole.Administrator);
            }
        }
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool GetNamedPipeClientProcessId(Microsoft.Win32.SafeHandles.SafePipeHandle pipe, out uint pid);

        internal static string Description(string action, string drive) {
            switch (action) {
                case "inspect": return "Read drive health, encryption and startup settings. Nothing will be changed.";
                case "disable-fast-start": return "Turn off hibernation and Fast Startup in Windows? Hibernate and hybrid sleep will no longer be available. You can turn hibernation back on later in Windows.";
                case "scan": return "Run Windows error checking on " + drive + "? This can take some time. Windows may carry out online repairs. Keep the computer plugged in and back up your files first.";
                case "schedule": return "Ask Windows to repair filesystem errors on " + drive + " at startup? Keep the charger connected. Select Windows after restarting and let all checks finish. You may need to select Windows again.";
                default: throw new InvalidOperationException();
            }
        }
        internal static bool ValidAction(string action, string id) {
            return (action == "inspect" && id == "") ||
                (Assessment.ValidId(id) && new[] { "inspect", "estimate", "disable-fast-start", "scan", "schedule" }.Contains(action));
        }
        static int RunSystem(string file, string arguments) {
            var start = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, file), arguments) {
                UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = Environment.SystemDirectory,
                RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true
            };
            using (var p = Process.Start(start)) {
                p.StandardInput.Close();
                p.BeginOutputReadLine(); p.BeginErrorReadLine();
                // Do not kill or repeat an in-progress filesystem check.
                p.WaitForExit();
                return p.ExitCode;
            }
        }
        internal static void Power(bool restart) {
            if (RunSystem("shutdown.exe", restart ? "/r /t 0" : "/s /t 0") != 0)
                throw new InvalidOperationException();
        }
        // Some storage providers ignore InvokeMethodOptions.Timeout while
        // analyzing a volume. Limit the wait for this read-only estimate only.
        // Never time out or repeat an in-progress repair or filesystem check.
        internal static Assessment Estimate(Assessment current, Task<Assessment> analysis, TimeSpan budget) {
            var estimate = analysis.Wait(budget) ? analysis.Result : current;
            if (!estimate.Permits("estimate", current.Fingerprint) ||
                estimate.Bytes != current.Bytes || estimate.Drive != current.Drive)
                throw new InvalidOperationException();
            if (ReferenceEquals(estimate, current)) estimate.ShrinkEstimate = null;
            estimate.Action = "estimate";
            estimate.ActionSucceeded = estimate.ShrinkEstimate.HasValue;
            return estimate;
        }
        static Assessment Execute(string action, string id, Action checkpoint) {
            Assessment before = WindowsChecks.Read();
            if (!before.Permits(action, id)) throw new InvalidOperationException();
            if (action == "inspect") return before;
            if (action == "estimate")
                return Estimate(before, Task.Run(() => WindowsChecks.Read(true)), TimeSpan.FromSeconds(45));
            // A timed-out or closed parent must never leave a helper that can
            // begin a late change. Recheck the live pipe before asking and again
            // after the owner responds, just before a state-changing operation.
            checkpoint();
            var question = Description(action, before.Drive);
            if (action != "disable-fast-start") question += "\n\nChoose Yes only if you have a current backup.";
            if (MessageBox.Show(question, "Debian Move · Windows administrator", MessageBoxButton.YesNo,
                                MessageBoxImage.Warning, MessageBoxResult.No) != MessageBoxResult.Yes)
                throw new OperationCanceledException();
            var fresh = WindowsChecks.Read();
            if (!fresh.Permits(action, id) || fresh.Bytes != before.Bytes || fresh.Drive != before.Drive)
                throw new InvalidOperationException();
            checkpoint();
            int code;
            switch (action) {
                case "disable-fast-start": code = RunSystem("powercfg.exe", "/hibernate off"); break;
                case "schedule": code = WindowsChecks.RequestOfflineCheck(fresh); break;
                case "scan": code = RunSystem("chkdsk.exe", fresh.Drive + " /scan"); break;
                default: throw new InvalidOperationException();
            }
            var after = WindowsChecks.Read();
            if (after.Fingerprint != id || after.Bytes != fresh.Bytes) throw new InvalidOperationException();
            if (action == "scan") after.ScanResult = code;
            after.Action = action;
            // Win32_LogicalDisk.Chkdsk returns 1 for scheduled, 0 for
            // completed. Both require an independent follow-up observation.
            after.ActionSucceeded = action == "schedule" ? ScheduledResult(code, after)
                : code == 0 && (action == "scan" ? after.Dirty == false && after.CheckPending == false
                                               : after.FastStartup == false);
            return after;
        }

        internal static bool ScheduledResult(int code, Assessment after) {
            return after.SafeToCheck() &&
                   ((code == 1 && after.CheckPending == true) ||
                    (code == 0 && after.CheckPending == false && after.Dirty == false));
        }

        // An elevated helper accepts no paths or shell commands. Its only output
        // is the structured response over a local, single-use, write-only pipe.
        internal static int Worker(string[] args) {
            Guid nonce;
            if (args.Length != 4 || !Admin || !Guid.TryParseExact(args[1], "N", out nonce)) return 4;
            string id = args[3] == "-" ? "" : args[3];
            if (!ValidAction(args[2], id)) return 4;
            try {
                using (var pipe = new NamedPipeClientStream(".", "MoveCheck." + nonce.ToString("N"),
                            PipeDirection.Out, PipeOptions.None, TokenImpersonationLevel.Identification)) {
                    pipe.Connect(5000);
                    using (var writer = new StreamWriter(pipe, new UTF8Encoding(false))) {
                        try {
                            var result = Execute(args[2], id, delegate {
                                // JSON permits leading whitespace. Each write
                                // fails if the requesting instance has gone away.
                                pipe.WriteByte(0x20);
                                pipe.Flush();
                            });
                            writer.Write(new JavaScriptSerializer().Serialize(result)); return 0;
                        } catch (OperationCanceledException) { return 2; }
                          catch (NotSupportedException) { return 3; }
                    }
                }
            } catch (Exception) { return 1; }
        }
        internal static Assessment Request(string action, string id) {
            if (!ValidAction(action, id)) throw new InvalidOperationException();
            if (Admin) return Execute(action, id, delegate { });
            return Media.WithWorker(path => ElevatedRequest(path, action, id));
        }
        static Assessment ElevatedRequest(string path, string action, string id) {
            var acl = new PipeSecurity();
            acl.SetAccessRuleProtection(true, false);
            acl.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.NetworkSid, null),
                            PipeAccessRights.FullControl, AccessControlType.Deny));
            acl.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid, null),
                            PipeAccessRights.Write, AccessControlType.Allow));
            using (var me = WindowsIdentity.GetCurrent())
                acl.AddAccessRule(new PipeAccessRule(me.User, PipeAccessRights.FullControl, AccessControlType.Allow));
            var token = Guid.NewGuid().ToString("N");
            using (var pipe = new NamedPipeServerStream("MoveCheck." + token, PipeDirection.In, 1, PipeTransmissionMode.Byte,
                    PipeOptions.Asynchronous, 4096, 4096, acl)) {
                var ready = pipe.BeginWaitForConnection(null, null);
                var start = new ProcessStartInfo(path, "--worker " + token + " " + action + " " + (id == "" ? "-" : id)) {
                    UseShellExecute = true, Verb = "runas", WorkingDirectory = Environment.SystemDirectory
                };
                using (var child = Process.Start(start)) {
                    if (!ready.AsyncWaitHandle.WaitOne(45000)) throw new TimeoutException();
                    pipe.EndWaitForConnection(ready);
                    uint pid;
                    if (!GetNamedPipeClientProcessId(pipe.SafePipeHandle, out pid) || pid != child.Id)
                        throw new InvalidOperationException();
                    var buffer = new byte[16384];
                    int used = 0, count;
                    do {
                        var read = pipe.BeginRead(buffer, used, buffer.Length - used, null, null);
                        if (!read.AsyncWaitHandle.WaitOne(TimeSpan.FromMinutes(action == "scan" || action == "schedule" ? 360 : 5)))
                            throw new TimeoutException();
                        count = pipe.EndRead(read);
                        used += count;
                        if (used == buffer.Length) throw new InvalidDataException();
                    } while (count != 0);
                    if (!child.WaitForExit(5000)) throw new TimeoutException();
                    if (child.ExitCode == 2) throw new OperationCanceledException();
                    if (child.ExitCode == 3) throw new NotSupportedException();
                    if (child.ExitCode != 0 || used == 0) throw new InvalidOperationException();
                    var value = new JavaScriptSerializer().Deserialize<Assessment>(Encoding.UTF8.GetString(buffer, 0, used));
                    if (value == null || !value.WellFormed() || (id != "" && value.Fingerprint != id)
                            || (action != "inspect" && value.Action != action)) throw new InvalidDataException();
                    return value;
                }
            }
        }
    }
}
