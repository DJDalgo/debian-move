// SPDX-License-Identifier: GPL-3.0-or-later
using System;
using System.ComponentModel;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

[assembly: AssemblyTitle("Debian Move Windows Compatibility")]
[assembly: AssemblyCompany("Debian Move project")]
[assembly: AssemblyProduct("Debian Move Windows Compatibility")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.10")]

namespace DebianMove {
    internal sealed partial class Assistant {
        CancellationTokenSource cancellation;
        ScanConfirmation scan;
        bool ScanPassed(bool returning) {
            return scan != null && scan.Applies(report, returning, DateTime.UtcNow);
        }
        bool needsAdmin;
        Task<Assessment> basicRead;

        // A storage provider can ignore the WMI query timeout, especially at
        // sign-in. Only bound the initial read. Never interrupt a real scan,
        // authorize an action from a late result or start a second basic read.
        internal static async Task<Assessment> BasicResult(Task<Assessment> read, TimeSpan budget) {
            if (await Task.WhenAny(read, Task.Delay(budget)).ConfigureAwait(false) != read) return null;
            return await read.ConfigureAwait(false);
        }
        async Task<Assessment> BasicCheck() {
            if (basicRead != null && !basicRead.IsCompleted) return null;
            basicRead = Task.Run(() => {
                try { return WindowsChecks.Read(); }
                catch (Exception ex) when (ex is UnauthorizedAccessException || ex is System.Management.ManagementException
                        || ex is System.Runtime.InteropServices.COMException || ex is InvalidOperationException
                        || ex is System.Security.SecurityException) { return null; }
            });
            return await BasicResult(basicRead, TimeSpan.FromSeconds(25));
        }

        bool Confirm(string question) {
            return MessageBox.Show(window, question, "Debian Move", MessageBoxButton.YesNo,
                MessageBoxImage.Question, MessageBoxResult.No) == MessageBoxResult.Yes;
        }
        void Failure(Exception ex) {
            bool cancelled = ex is OperationCanceledException || ex is Win32Exception && ((Win32Exception)ex).NativeErrorCode == 1223;
            Message(cancelled ? "Cancelled. No further steps will run."
                : ex is StorageFullException ? "Free at least 2.2 GB on the Windows drive for the temporary installer image."
                : ex is TimeoutException ? "Windows is taking longer than expected. Check for an active scan before trying again."
                : ex is InvalidDataException ? "The file or Windows identity could not be verified. Use the matching local build and check this PC again."
                : ex is NotSupportedException ? "A 64-bit Windows installation on a GPT disk is required."
                : "This step could not be verified. Try Check as administrator or use Windows drive Properties → Tools → Error checking.", true);
        }
        async void Work(string status, Func<Task> job, bool canCancel = false) {
            if (busy) return;
            busy = true;
            Find<StackPanel>("Navigation").IsEnabled = false;
            Find<WrapPanel>("Tools").IsEnabled = false;
            var actions = Find<WrapPanel>("Actions");
            actions.Children.Clear();
            Message(status);
            var bar = Find<ProgressBar>("Progress");
            bar.Value = 0;
            bar.IsIndeterminate = !canCancel;
            bar.Visibility = Visibility.Visible;
            if (canCancel) {
                cancellation = new CancellationTokenSource();
                var stop = new Button { Content = "Cancel verification" };
                stop.Click += delegate { if (cancellation != null) cancellation.Cancel(); };
                actions.Children.Add(stop);
            }
            Exception failure = null;
            try { await job(); }
            catch (Exception ex) { failure = ex; }
            finally {
                if (cancellation != null) { cancellation.Dispose(); cancellation = null; }
                busy = false;
                Find<StackPanel>("Navigation").IsEnabled = true;
                Find<WrapPanel>("Tools").IsEnabled = true;
                bar.Visibility = Visibility.Collapsed;
                Render();
                if (failure != null) Failure(failure);
            }
        }
        async Task<Assessment> Recheck(string action, string id) {
            var answer = await Task.Run(() => Actions.Request(action, id));
            if (ticket != null && !ticket.Matches(answer, DateTime.UtcNow, Build.IsoHash)) {
                report = null;
                scan = null;
                await RemoveTicket();
                throw new InvalidDataException();
            }
            return answer;
        }
        void Inspect(bool elevate) {
            Work(elevate ? "Allow Debian Move Check in the Windows permission prompt to read drive health and encryption."
                         : "Reading the Windows drive. Some checks need administrator permission…", async delegate {
                report = null;
                scan = null;
                var result = elevate ? await Recheck("inspect", "") : await BasicCheck();
                needsAdmin = result == null;
                if (needsAdmin) {
                    notice = "Windows did not provide all the drive details. Choose Check as administrator to finish the read-only check.";
                    return;
                }
                if (ticket != null && !ticket.Matches(result, DateTime.UtcNow, Build.IsoHash)) {
                    await RemoveTicket();
                    notice = "This reminder belongs to another Windows volume or has expired. Check Windows manually.";
                    return;
                }
                report = result;
                if (result.Encrypted == null || result.Dirty == null || result.CheckPending == null)
                    notice = elevate
                        ? "Windows could not verify the drive. Check encryption and drive health in Windows before continuing."
                        : "Choose Check as administrator. Allow Debian Move Check to read the remaining details.";
            });
        }
        void Change(string action) {
            if (report == null || !report.Permits(action, report.Fingerprint)) return;
            var id = report.Fingerprint;
            Work(action == "estimate" ? "Allow the Windows permission prompt to estimate space. This optional step waits up to 45 seconds for the estimate."
                                   : action == "scan" ? "Checking Windows. This can take several minutes. Keep your PC plugged in."
                                    : "Confirm this change in the Windows administrator window…", async delegate {
                if (action != "estimate") scan = null;
                report = null;
                var value = await Recheck(action, id);
                report = value;
                if (action == "estimate") {
                    notice = value.ActionSucceeded ? "Windows estimates up to " + Assessment.Size(value.ShrinkEstimate.Value)
                        + " can be released. Setup on the USB will independently check the limit."
                        : "Windows did not return an estimate. Setup checks the safe limit again before resizing.";
                } else if (action == "scan" && value.ActionSucceeded && value.Clear()) {
                    scan = new ScanConfirmation(value, page == 3, DateTime.UtcNow);
                    if (ticket != null && (page == 3 || ticket.Purpose == "after-check")) await RemoveTicket();
                } else if (!value.ActionSucceeded) {
                    notice = action == "schedule" ? "Windows could not confirm the repair. Use drive Properties → Tools → Error checking before continuing."
                        : action == "scan" && value.Dirty == true ? "Windows still needs an offline check. Back up your files and choose Schedule a drive check."
                        : action == "scan" ? "The scan did not pass. Review the scan result before proceeding."
                        : "Windows did not confirm this step. Read the drive check results before proceeding.";
                }
            });
        }
        async Task RemoveTicket() {
            try {
                await Task.Run(() => Handoff.Cancel());
                ticket = null;
            } catch {
                notice = "Windows could not remove the reminder. Press Windows + R, enter shell:startup and remove only the Debian Move verification shortcut.";
            }
        }
        void Cancel() {
            Work("Removing the sign-in reminder…", RemoveTicket);
        }
        void Register(string purpose) {
            if (!Confirm("Add a visible Debian Move shortcut to this account’s Startup folder? A small local copy will check your drive status at sign-in until you finish, cancel or reach seven days. Repairs and power actions still need your approval.")) return;
            var id = report.Fingerprint;
            Work("Rechecking the Windows drive and saving the reminder…", async delegate {
                report = await Recheck("inspect", id);
                if (purpose == "after-usb" && (!report.MayPrepare() || !ScanPassed(false))) {
                    scan = null;
                    notice = "Check this PC and scan Windows again before enabling the reminder.";
                    return;
                }
                try { ticket = await Task.Run(() => Handoff.Register(report, purpose)); }
                catch {
                    notice = "Reminder could not be registered. Run this app as a normal user or reopen it manually after installation.";
                }
            });
        }
        void Power(bool restart) {
            var id = report.Fingerprint;
            bool after = page == 3;
            long size = report.Bytes;
            Work("Rechecking current Windows health before continuing…", async delegate {
                var current = await Recheck("inspect", id);
                report = current;
                if (current.Bytes != size || (restart ? !current.SafeToCheck() || current.CheckPending != true
                    : !ScanPassed(after) || (!after && !current.MayPrepare()))) {
                    scan = null;
                    notice = "Check Windows again. The drive state changed or the scan has expired."; return;
                }
                if (!Confirm(restart ? "Save your work. Restart now? Press W for Windows each time the menu appears until the check finishes. Do not press a key to skip the disk check."
                    : "Save your work. Shut down fully now?\n\n" +
                        (after ? "If Debian finished installing, turn the PC on and choose Debian. If setup stopped after reserving space, boot your USB again to review that space."
                               : "Turn the PC on again and choose the UEFI entry for your prepared USB."))) return;
                await Task.Run(() => Actions.Power(restart));
            });
        }
        bool temporary;
        void CloseIso() {
            if (iso == null) return;
            var path = iso.Name;
            iso.Dispose();
            iso = null;
            if (temporary) Media.Discard(path);
            temporary = false;
        }
        void PrepareBuiltIn() {
            CloseIso();
            completed = false;
            Func<string,int,IProgress<int>> step = (description, offset) => new Progress<int>(amount => {
                if (busy && cancellation != null) {
                    Find<ProgressBar>("Progress").Value = offset + amount / 2;
                    Message(description + " " + amount + "%");
                }
            });
            var extraction = step("Preparing the included installer…", 0);
            var verification = step("Verifying every byte of the installer…", 50);
            Work("Preparing your USB image…", async delegate {
                var token = cancellation.Token;
                iso = await Task.Run(() => Media.Extract(extraction, verification, token));
                temporary = true;
            }, true);
        }
        void Choose() {
            var dialog = new Microsoft.Win32.OpenFileDialog {
                Title = "Choose your local Debian Move installation image", Filter = "Debian Move image (*.iso)|*.iso",
                Multiselect = false, CheckFileExists = true, DereferenceLinks = false
            };
            if (dialog.ShowDialog(window) != true) return;
            CloseIso();
            completed = false;
            var progress = new Progress<int>(amount => {
                if (busy && cancellation != null) {
                    Find<ProgressBar>("Progress").Value = amount;
                    Message("Verifying the complete ISO… " + amount + "%");
                }
            });
            Work("Verifying the complete ISO…", async delegate {
                var token = cancellation.Token;
                var path = dialog.FileName;
                iso = await Task.Run(() => Media.VerifiedIso(path, progress, token));
            }, true);
        }
        void SaveCopy() {
            if (iso == null) return;
            var dialog = new Microsoft.Win32.SaveFileDialog {
                Title = "Save a separate copy on this PC", Filter = "Debian Move image (*.iso)|*.iso",
                FileName = Path.GetFileName(iso.Name), OverwritePrompt = false, AddExtension = true
            };
            if (dialog.ShowDialog(window) != true) return;
            var progress = new Progress<int>(amount => {
                if (!busy || cancellation == null) return;
                Find<ProgressBar>("Progress").Value = amount;
                Message(amount < 100 ? "Saving a separate ISO… " + amount + "%" : "Checking the saved ISO…");
            });
            Work("Saving a copy of the installer…", async delegate {
                var token = cancellation.Token;
                var path = dialog.FileName;
                try {
                    await Task.Run(() => Media.SaveCopy(iso, path, Build.IsoBytes, Build.IsoHash, progress, token));
                    notice = "ISO saved and verified. Use Rufus to write the bootable USB.";
                } catch (IOException) {
                    notice = "Could not save this ISO. Choose a new name in a local folder with at least 2.2 GB free.";
                }
            }, true);
        }
        void Launch() {
            if (iso == null || !Confirm("Open Rufus with the verified image? Check the USB name and capacity in Rufus. Everything on the device you select there will be erased if you press Start.")) return;
            completed = false;
            Work("In Rufus, check the device, choose DD Image mode if asked and wait for READY. Close Rufus to continue.", async delegate {
                await Task.Run(() => Media.OpenRufus(iso));
                completed = Confirm("Did Rufus finish writing the USB and show READY without errors?");
                if (completed) { CloseIso(); page = 2; }
            });
        }
        internal Window Start(bool returning) {
            page = returning ? 3 : 0;
            bool stale = false;
            try {
                ticket = Handoff.Load();
                stale = ticket != null && (!ticket.Valid(DateTime.UtcNow, Build.IsoHash) || !Handoff.Registered(ticket));
                if (!stale && ticket != null) page = 3;
            } catch { stale = true; }
            if (returning && ticket == null) stale = true;
            Render();
            if (stale) window.Loaded += delegate {
                Work("Removing an expired or incomplete reminder…", async delegate {
                    notice = "There is no current reminder for this build. You can check Windows manually.";
                    await RemoveTicket();
                });
            };
            else if (ticket != null) window.Loaded += delegate { Inspect(false); };
            return window;
        }
    }

    internal static class Program {
        [STAThread]
        internal static int Main(string[] args) {
            try {
                if (args.Length != 0 && args[0] == "--worker") return Actions.Worker(args);
                if (args.Length > 1 || (args.Length == 1 && args[0] != "--return")) return 4;
                var application = new Application();
                return application.Run(new Assistant().Start(args.Length == 1));
            } catch (Exception) {
                MessageBox.Show("The Windows helper could not start. Use the setup walkthrough for manual checks.",
                    "Debian Move", MessageBoxButton.OK, MessageBoxImage.Error);
                return 1;
            }
        }
    }
}
