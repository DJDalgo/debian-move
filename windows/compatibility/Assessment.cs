// SPDX-License-Identifier: GPL-3.0-or-later
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

namespace DebianMove {
    // Bind one successful online scan to its actual drive, size, purpose and time.
    // Re-reading a clean dirty flag cannot replace a failed or expired scan.
    internal sealed class ScanConfirmation {
        readonly string identity, drive;
        readonly long size, diskSize;
        readonly int logical, physical;
        readonly DateTime finished;
        readonly bool returning;

        internal ScanConfirmation(Assessment result, bool after, DateTime now) {
            if (result == null || result.Action != "scan" || !result.ActionSucceeded
                || result.ScanResult != 0 || !result.Clear()) throw new InvalidOperationException();
            identity = result.Fingerprint;
            drive = result.Drive;
            size = result.Bytes;
            diskSize = result.DiskBytes;
            logical = result.Logical;
            physical = result.Physical;
            returning = after;
            finished = now;
        }
        internal bool Applies(Assessment current, bool after, DateTime now) {
            return current != null && current.Clear() && current.Fingerprint == identity && current.Drive == drive
                && current.Bytes == size && current.DiskBytes == diskSize
                && current.Logical == logical && current.Physical == physical
                && (!current.ScanResult.HasValue || (current.ScanResult == 0 && current.ActionSucceeded))
                && returning == after && now >= finished && now - finished <= TimeSpan.FromMinutes(15);
        }
    }

    internal enum Level { Ready, Info, Warning, Block }
    internal sealed class Finding {
        internal readonly Level Severity;
        internal readonly string Name, Text;
        internal Finding(Level severity, string name, string text) {
            Severity = severity; Name = name; Text = text;
        }
    }

    // Only the running Windows system volume is eligible. No paths, tool
    // arguments, credentials, serials or raw registry data cross the boundary.
    internal sealed class Assessment {
        internal const long GiB = 1073741824;
        public string Drive { get; set; }
        public string Fingerprint { get; set; }
        public bool Uefi { get; set; }
        public bool? SecureBoot { get; set; }
        public bool InternalGpt { get; set; }
        public bool Ntfs { get; set; }
        public bool Efi { get; set; }
        public bool Healthy { get; set; }
        public bool OtherLinux { get; set; }
        public bool? Encrypted { get; set; }
        public bool? Dirty { get; set; }
        public bool? CheckPending { get; set; }
        public bool? FastStartup { get; set; }
        public long Bytes { get; set; }
        public long DiskBytes { get; set; }
        public long Free { get; set; }
        public long Unallocated { get; set; }
        public long? ShrinkEstimate { get; set; }
        public int Logical { get; set; }
        public int Physical { get; set; }
        public int? ScanResult { get; set; }
        public string Action { get; set; }
        public bool ActionSucceeded { get; set; }

        internal static bool ValidId(string id) {
            return id != null && Regex.IsMatch(id, @"\A[0-9a-f]{64}\z");
        }
        internal static string Hex(byte[] value) {
            return BitConverter.ToString(value).Replace("-", "").ToLowerInvariant();
        }
        internal static string Identity(string disk, string partition, string volume) {
            Guid a, b;
            if (!Guid.TryParse(disk, out a) || !Guid.TryParse(partition, out b) || a == Guid.Empty
                    || b == Guid.Empty || a == b || String.IsNullOrEmpty(volume))
                throw new InvalidOperationException();
            using (var h = SHA256.Create())
                return Hex(h.ComputeHash(Encoding.UTF8.GetBytes("DM1|" + a.ToString("D") + "|"
                    + b.ToString("D") + "|" + volume.ToUpperInvariant())));
        }
        internal bool WellFormed() {
            return ValidId(Fingerprint) && Regex.IsMatch(Drive ?? "", @"\A[A-Z]:\z")
                && Bytes > 0 && DiskBytes >= Bytes && Free >= 0 && Free <= Bytes
                && Unallocated >= 0 && Unallocated <= DiskBytes - Bytes
                && (!ShrinkEstimate.HasValue || (ShrinkEstimate >= 0 && ShrinkEstimate <= Bytes));
        }
        internal bool CompatibleLayout() {
            return WellFormed() && InternalGpt && Uefi && Efi && Ntfs && Healthy
                && (Logical == 512 || Logical == 4096) && (Physical == 512 || Physical == 4096)
                && Physical >= Logical;
        }
        internal bool SafeToCheck() {
            return CompatibleLayout() && Encrypted == false && Dirty.HasValue && CheckPending.HasValue;
        }
        internal bool Clear() {
            return SafeToCheck() && Dirty == false && CheckPending == false && FastStartup == false;
        }
        internal bool MayPrepare() {
            return Clear() && SecureBoot != true && (Unallocated >= 32 * GiB || Free >= 32 * GiB);
        }
        internal bool Permits(string operation, string requested) {
            if (operation == "inspect") return String.IsNullOrEmpty(requested) || Fingerprint == requested;
            if (!ValidId(requested) || requested != Fingerprint || !SafeToCheck()) return false;
            switch (operation) {
                case "estimate": return Clear();
                case "scan": return CheckPending == false;
                case "schedule": return Dirty == true && CheckPending == false;
                case "disable-fast-start": return FastStartup == true;
                default: return false;
            }
        }
        internal static string Size(long bytes) {
            if (bytes > 0 && bytes < GiB / 10) return "< 0.1 GiB";
            return (bytes / (double)GiB).ToString("0.#", CultureInfo.CurrentCulture) + " GiB";
        }
        internal IEnumerable<Finding> Findings(bool returning) {
            if (!WellFormed()) {
                yield return new Finding(Level.Block, "Drive not identified",
                    "Windows could not verify the system volume. Do not start setup. Try checking again as an administrator.");
                yield break;
            }
            if (ScanResult.HasValue) {
                bool success = ScanResult == 0 && Dirty == false && CheckPending == false;
                string result = ScanResult == 0 ? "Windows finished the online scan. "
                    : ScanResult == 1 ? "Windows reported repairs. "
                    : ScanResult == 11 ? "The online check could not finish (code 11). Windows may be unable to create a temporary snapshot. "
                    : "Windows returned code " + ScanResult + ". ";
                yield return new Finding(success ? Level.Ready : Level.Warning, "Scan result",
                    success ? "Windows completed the check without reporting errors."
                    : result + (CheckPending == true ? "Restart and select Windows."
                       : Dirty == true ? "Back up your files. Choose Schedule a drive check for an offline repair."
                       : ScanResult == 1 ? "Scan again to verify them."
                       : "Open Windows drive Properties → Tools → Error checking. Do not ignore a failed check."));
            }
            yield return new Finding(CompatibleLayout() ? Level.Ready : Level.Block, "Windows on " + Drive,
                Size(Bytes) + " on a " + Size(DiskBytes) + " drive. " +
                (!Uefi ? "This PC must use UEFI." : !InternalGpt ? "An internal, writable GPT boot disk is required."
                : !Efi ? "A single Windows EFI partition on this disk is required." : !Ntfs ? "The Windows volume must use NTFS."
                : !Healthy ? "Windows reports a disk health problem. Back up your files and check the drive first."
                : !CompatibleLayout() ? "Unsupported or unknown sector sizes."
                : "UEFI, GPT and NTFS detected. " + Logical + " / " + Physical + " byte sectors."));
            yield return new Finding(Encrypted == false ? Level.Ready : Level.Block, "Device encryption",
                Encrypted == false ? "Windows reports that this volume is fully decrypted."
                : Encrypted == true ? "BitLocker or device encryption is active. Setup must wait for full decryption. Pausing protection is insufficient."
                : "Could not verify encryption. Allow the administrator check. If this persists, check BitLocker in Windows.");
            yield return new Finding(Dirty == false && CheckPending == false ? Level.Ready : Level.Block,
                "Windows drive check", CheckPending == true ? "Windows has a pending or custom disk check. Restart into Windows and let it finish."
                : Dirty == true ? "Windows marked this drive for checking. Back up your files, then use Schedule a drive check."
                : Dirty == null || CheckPending == null ? "The drive status is unknown. Use the administrator check."
                : "Windows reports no dirty flag or scheduled disk check. Setup will independently verify NTFS.");
            yield return new Finding(FastStartup == false ? Level.Ready : Level.Warning, "Fast Startup",
                FastStartup == false ? "Off. Use a full shutdown before switching to Debian."
                : FastStartup == true ? "On. Turn it off before sharing files. You can also change it in Windows Power Options."
                : "Status unavailable. Check Power Options and use a full shutdown.");
            if (!returning) {
                if (SecureBoot != false)
                    yield return new Finding(SecureBoot == true ? Level.Block : Level.Warning, "Secure Boot",
                        SecureBoot == true ? "Secure Boot is on. This test installer requires a PC with Secure Boot off. No firmware settings have been changed."
                        : "Open System Information to check Secure Boot State. This build requires Secure Boot off. The USB will check again.");
                yield return new Finding(MayPrepare() ? Level.Info :
                    (Free < 32 * GiB && Unallocated < 32 * GiB ? Level.Block : Level.Info), "Space for Debian",
                    Size(Free) + " free in Windows. Largest free region " + Size(Unallocated) + ". "
                    + (ShrinkEstimate.HasValue ? "Windows estimates up to " + Size(ShrinkEstimate.Value) + " can be released. " : "")
                    + "Setup needs at least 32 GiB and calculates the safe limit again from USB.");
                if (OtherLinux) yield return new Finding(Level.Warning, "Linux partition found",
                    "Existing partitions will be preserved. The USB installer checks for conflicting boot files.");
            }
        }
    }
}
