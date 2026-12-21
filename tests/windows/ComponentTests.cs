// SPDX-License-Identifier: GPL-3.0-or-later
// No Windows discovery, Startup registration, registry, Rufus, UAC or power operations.
using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace DebianMove {
    internal sealed partial class Assistant {
        internal bool Offers(string label) {
            return Find<WrapPanel>("Actions").Children.OfType<Button>().Any(b => (string)b.Content == label);
        }
        internal void FinishedScan(Assessment example, bool after) {
            scan = new ScanConfirmation(example, after, DateTime.UtcNow);
        }
        internal void Preview(int index, Assessment example, string file, bool missingDetails = false) {
            needsAdmin = missingDetails;
            report = example;
            page = index;
            Render();
            var view = (Grid)window.Content;
            var size = new Size(972, 652);
            view.Measure(size); view.Arrange(new Rect(size)); view.UpdateLayout();
            if (Find<TextBlock>("Heading").Text == "" || Find<WrapPanel>("Actions").Children.Count == 0
                    || Find<StackPanel>("Cards").Children.Count == 0) throw new InvalidDataException();
            if (missingDetails) {
                var options = Find<WrapPanel>("Actions");
                if (options.Children.Count != 2 || (string)((Button)options.Children[1]).Content != "Check as administrator")
                    throw new InvalidDataException("A stalled read needs an explicit next step.");
            }
            var image = new RenderTargetBitmap(972,652,96,96,PixelFormats.Pbgra32);
            image.Render(view);
            var encoder = new PngBitmapEncoder();
            encoder.Frames.Add(BitmapFrame.Create(image));
            using (var stream = File.Create(file)) encoder.Save(stream);
        }
    }

    internal static class ComponentTests {
        static int checks;
        static void Expect(bool value) {
            if (!value) throw new InvalidDataException("Failed check " + (checks + 1));
            ++checks;
        }
        [STAThread]
        public static int Main(string[] args) {
            try {
                string sample = @"{""Drive"":""C:"",""Uefi"":true,""InternalGpt"":true,""Ntfs"":true,""Efi"":true,
                    ""Healthy"":true,""OtherLinux"":false,""Encrypted"":false,""Dirty"":false,""CheckPending"":false,
                    ""FastStartup"":false,""DiskBytes"":1000204886016,""Bytes"":998948503552,""Free"":300000000000,
                    ""Unallocated"":1048576,""ShrinkEstimate"":141733920768,""Logical"":512,""Physical"":4096}";
                var item = new JavaScriptSerializer().Deserialize<Assessment>(sample);
                string id = Assessment.Identity("11000000-0000-0000-0000-000000000001",
                    "11000000-0000-0000-0000-000000000002", "example");
                item.Fingerprint = id;
                Expect(item.Clear() && item.MayPrepare());
                Expect(item.Permits("estimate", id) && Actions.ValidAction("estimate", id));
                Expect(!Actions.ValidAction("estimate", "") && !item.Permits("estimate", new String('f',64)));
                var pending = new TaskCompletionSource<Assessment>();
                var before = new JavaScriptSerializer().Deserialize<Assessment>(sample);
                before.Fingerprint = id;
                Expect(!Actions.Estimate(before, pending.Task, TimeSpan.Zero).ActionSucceeded);
                Expect(!before.ShrinkEstimate.HasValue && before.MayPrepare() && !pending.Task.IsCanceled);
                pending.SetResult(item);
                Expect(Actions.Estimate(before, pending.Task, TimeSpan.Zero).ActionSucceeded);
                before.Bytes -= Assessment.GiB;
                try {
                    Actions.Estimate(before, pending.Task, TimeSpan.Zero);
                    Expect(false);
                } catch (InvalidOperationException) { Expect(true); }
                item.SecureBoot = true;
                Expect(!item.MayPrepare() && item.Permits("scan", id));
                item.SecureBoot = false;
                Expect(item.MayPrepare());
                Expect(item.Permits("scan", id) && !item.Permits("schedule", id));
                Expect(!item.Permits("scan", new String('f',64)));
                Expect(!item.Permits("command", id) && !Actions.ValidAction("scan", "abc"));
                Expect(!Actions.ValidAction("schedule", "") && Actions.ValidAction("inspect", ""));
                Expect(WindowsChecks.Fast(1,0,null) == false && WindowsChecks.Fast(0,1,1) == true);
                Expect(WindowsChecks.Fast(null,1,null) == null);
                Expect(WindowsChecks.Scheduled(new[]{"autocheck autochk *"}) == false);
                Expect(WindowsChecks.Scheduled(new[]{"autocheck autochk /p C:", "autocheck autochk *"}) == true);
                Expect(WindowsChecks.Scheduled(null) == null);
                var repairFlags = WindowsChecks.OfflineCheckOptions();
                Expect(repairFlags.Count == 6 && repairFlags["FixErrors"] && repairFlags["OKToRunAtBootUp"]);
                Expect(!repairFlags["VigorousIndexCheck"] && !repairFlags["SkipFolderCycle"]);
                Expect(!repairFlags["RecoverBadSectors"] && !repairFlags["ForceDismount"]);
                var slow = new TaskCompletionSource<Assessment>();
                var first = Assistant.BasicResult(slow.Task, TimeSpan.Zero);
                Expect(first.GetAwaiter().GetResult() == null && !slow.Task.IsCanceled);
                slow.SetResult(item);
                Expect(first.Result == null);
                Expect(Assistant.BasicResult(Task.FromResult(item), TimeSpan.FromSeconds(1)).GetAwaiter().GetResult() == item);
                Expect(Assistant.BasicResult(Task.FromResult<Assessment>(null), TimeSpan.FromSeconds(1)).GetAwaiter().GetResult() == null);
                var app = new Application();
                var shell = new Assistant();
                shell.Preview(0, null, Path.Combine(args[0],"start.png"));
                shell.Preview(3, null, Path.Combine(args[0],"permission.png"), true);
                for (int i = 0; i < 3; i++) shell.Preview(i, item, Path.Combine(args[0],"page"+i+".png"));
                Expect(shell.Offers("Scan Windows") && !shell.Offers("Shut down fully") && !shell.Offers("Enable reminder"));
                var checkedAt = new DateTime(2026,1,1,0,0,0,DateTimeKind.Utc);
                var scanItem = new JavaScriptSerializer().Deserialize<Assessment>(sample);
                scanItem.Fingerprint = id;
                scanItem.Action = "scan";
                scanItem.ScanResult = 11;
                try { new ScanConfirmation(scanItem, false, checkedAt); Expect(false); }
                catch (InvalidOperationException) { Expect(true); }
                shell.Preview(0, scanItem, Path.Combine(args[0],"rescan.png"));
                Expect(shell.Offers("Scan Windows") && !shell.Offers("Make a USB"));
                scanItem.ScanResult = 0;
                scanItem.ActionSucceeded = true;
                var passed = new ScanConfirmation(scanItem, false, checkedAt);
                Expect(passed.Applies(scanItem, false, checkedAt.AddMinutes(15)));
                Expect(!passed.Applies(scanItem, false, checkedAt.AddMinutes(16)));
                Expect(!passed.Applies(scanItem, false, checkedAt.AddSeconds(-1)));
                Expect(!passed.Applies(scanItem, true, checkedAt));
                shell.FinishedScan(scanItem, false);
                shell.Preview(0, scanItem, Path.Combine(args[0],"scanned.png"));
                Expect(shell.Offers("Make a USB") && !shell.Offers("Shut down fully"));
                shell.Preview(2, scanItem, Path.Combine(args[0],"ready.png"));
                Expect(shell.Offers("Enable reminder") && shell.Offers("Shut down fully"));
                shell.Preview(3, scanItem, Path.Combine(args[0],"verify-fresh.png"));
                Expect(shell.Offers("Scan Windows") && !shell.Offers("Shut down fully"));
                shell.FinishedScan(scanItem, true);
                shell.Preview(3, scanItem, Path.Combine(args[0],"verified.png"));
                Expect(shell.Offers("Shut down fully") && !shell.Offers("Scan Windows"));
                scanItem.Bytes -= Assessment.GiB;
                Expect(!passed.Applies(scanItem, false, checkedAt));
                scanItem.Bytes += Assessment.GiB;
                scanItem.Fingerprint = new String('f',64);
                Expect(!passed.Applies(scanItem, false, checkedAt));
                scanItem.Fingerprint = id;
                scanItem.Dirty = true;
                Expect(!passed.Applies(scanItem, false, checkedAt));
                scanItem.Dirty = false;
                scanItem.ScanResult = 11;
                Expect(!passed.Applies(scanItem, false, checkedAt));
                item.Encrypted = null;
                Expect(!item.MayPrepare() && !item.Permits("scan", id));
                item.Encrypted = true;
                Expect(!item.SafeToCheck() && item.Findings(false).Any(f => f.Severity == Level.Block));
                item.Encrypted = false;
                item.Dirty = true;
                Expect(item.Permits("schedule", id) && !item.MayPrepare());
                Expect(!item.Permits("estimate", id));
                item.ScanResult = 11;
                Expect(item.Findings(true).First().Text.Contains("snapshot"));
                Expect(item.Findings(true).First().Text.Contains("Schedule a drive check"));
                Expect(!Actions.ScheduledResult(1, item) && !Actions.ScheduledResult(0, item));
                item.ScanResult = null;
                shell.Preview(3, item, Path.Combine(args[0],"page3.png"));
                item.CheckPending = true;
                Expect(!item.Permits("schedule", id) && !item.Permits("scan", id));
                Expect(Actions.ScheduledResult(1, item) && !Actions.ScheduledResult(2, item));
                item.CheckPending = false;
                item.Dirty = false;
                Expect(Actions.ScheduledResult(0, item) && !Actions.ScheduledResult(1, item));
                item.FastStartup = true;
                Expect(!item.MayPrepare() && item.Permits("disable-fast-start", id));
                item.FastStartup = false;
                item.Free = 16 * Assessment.GiB;
                Expect(!item.MayPrepare());
                item.Unallocated = 64 * Assessment.GiB;
                item.Bytes -= item.Unallocated;
                Expect(item.MayPrepare());
                item.Logical = 4096;
                Expect(item.MayPrepare());
                item.Physical = 512;
                Expect(!item.MayPrepare());
                item.Physical = 4096;
                item.Efi = false;
                Expect(!item.SafeToCheck());
                item.Efi = true;
                item.Drive = "C: &x";
                Expect(!item.WellFormed());
                item.Drive = "D:";
                var now = new DateTime(2026,1,1,0,0,0, DateTimeKind.Utc);
                var ticket = new Ticket { Version=2, Purpose="after-usb", Volume=id, Issued=now.Ticks, ShortcutHash=id,
                    Expiry=now.AddDays(7).Ticks, Build=Build.IsoHash };
                Expect(ticket.Matches(item, now, Build.IsoHash));
                Expect(!ticket.Matches(item, now.AddDays(7), Build.IsoHash));
                Expect(!ticket.Valid(now.AddDays(-1), Build.IsoHash));
                Expect(!ticket.Valid(now, new String('f',64)));
                item.Fingerprint = new String('a',64);
                Expect(!ticket.Matches(item, now, Build.IsoHash));
                string marker = Path.Combine(args[0], Guid.NewGuid().ToString("N") + ".fixture");
                try {
                    File.WriteAllBytes(marker, new byte[128]);
                    ticket.ShortcutHash = Handoff.HashShortcut(marker);
                    Expect(Handoff.MatchesShortcut(ticket, marker));
                    File.WriteAllBytes(marker, new byte[256]);
                    Expect(!Handoff.MatchesShortcut(ticket, marker));
                    File.Delete(marker);
                    Expect(!Handoff.MatchesShortcut(ticket, marker));
                    ticket.ShortcutHash = null;
                    Expect(!ticket.Valid(now, Build.IsoHash));
                    ticket.ShortcutHash = id;
                } finally { if (File.Exists(marker)) File.Delete(marker); }
                ticket.Purpose = "execute";
                Expect(!ticket.Valid(now, Build.IsoHash));
                var bytes = Encoding.ASCII.GetBytes("abc");
                const string digest = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
                Expect(Media.Matches(new MemoryStream(bytes),3,digest,null,CancellationToken.None));
                string path = Path.Combine(args[0], Guid.NewGuid().ToString("N") + ".iso");
                try {
                    Media.SaveCopy(new MemoryStream(bytes), path, 3, digest, null, CancellationToken.None);
                    Expect(File.ReadAllBytes(path).SequenceEqual(bytes));
                    try {
                        Media.SaveCopy(new MemoryStream(bytes), path, 3, digest, null, CancellationToken.None);
                        Expect(false);
                    } catch (IOException) { Expect(File.ReadAllBytes(path).SequenceEqual(bytes)); }
                } finally { if (File.Exists(path)) File.Delete(path); }
                try {
                    Media.SaveCopy(new MemoryStream(bytes), path, 3, new String('f',64), null, CancellationToken.None);
                    Expect(false);
                } catch (InvalidDataException) { Expect(!File.Exists(path)); }
                try {
                    Media.SaveCopy(new MemoryStream(bytes), path, 3, digest, null, new CancellationToken(true));
                    Expect(false);
                } catch (OperationCanceledException) { Expect(!File.Exists(path)); }
                Expect(!Media.Matches(new MemoryStream(bytes),4,digest,null,CancellationToken.None));
                bytes[0] = 0;
                Expect(!Media.Matches(new MemoryStream(bytes),3,digest,null,CancellationToken.None));
                byte[] bundle = Encoding.ASCII.GetBytes("header" + Media.Marker + "abc");
                using (var input = new MemoryStream(bundle))
                using (var output = new MemoryStream()) {
                    Expect(Media.Prefix(input, 3) == 6);
                    byte[] helper = Media.HelperBytes(input, 3);
                    Expect(Encoding.ASCII.GetString(helper) == "header");
                    Expect(Media.HelperBytes(new MemoryStream(helper), 1024).SequenceEqual(helper));
                    string worker = Path.Combine(args[0], Guid.NewGuid().ToString("N") + ".bin");
                    try {
                        using (var locked = Media.LockHelper(worker, helper, false)) {
                            Expect(locked.Length == helper.Length);
                            try {
                                using (File.OpenWrite(worker)) { Expect(false); }
                            } catch (IOException) { Expect(true); }
                        }
                        using (Media.LockHelper(worker, helper, true)) { Expect(true); }
                        try {
                            using (Media.LockHelper(worker, helper, false)) { Expect(false); }
                        } catch (IOException) { Expect(true); }
                        File.WriteAllBytes(worker, new byte[helper.Length]);
                        try {
                            using (Media.LockHelper(worker, helper, true)) { Expect(false); }
                        } catch (InvalidDataException) { Expect(true); }
                    } finally { if (File.Exists(worker)) File.Delete(worker); }
                    Media.CopyImage(input, output, 3, null, CancellationToken.None);
                    Expect(output.ToArray().SequenceEqual(Encoding.ASCII.GetBytes("abc")));
                    try { Media.Prefix(input, 2); Expect(false); } catch (InvalidDataException) { Expect(true); }
                    try { Media.CopyImage(input, output, 3, null, new CancellationToken(true)); Expect(false); }
                    catch (OperationCanceledException) { Expect(output.Length == 3); }
                    bundle[8] ^= 1;
                    try { Media.Prefix(input, 3); Expect(false); } catch (InvalidDataException) { Expect(true); }
                }
                Media.VerifyResource();
                Console.WriteLine("{0} synthetic checks, embedded Rufus digest and 11 offscreen Windows views passed.", checks);
                app.Shutdown();
                return 0;
            } catch (Exception ex) { Console.Error.WriteLine(ex); return 1; }
        }
    }
}
