// SPDX-License-Identifier: GPL-3.0-or-later
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Management;
using System.Runtime.InteropServices;
using Microsoft.Win32;

namespace DebianMove {
    internal static class WindowsChecks {
        const string Storage = @"root\Microsoft\Windows\Storage";
        const string Encryption = @"root\CIMV2\Security\MicrosoftVolumeEncryption";
        const string SystemKey = @"SYSTEM\CurrentControlSet\Control\";
        [DllImport("kernel32.dll")]
        static extern bool GetFirmwareType(out uint type);

        static List<ManagementObject> Query(string scope, string query) {
            var options = new EnumerationOptions { Timeout = TimeSpan.FromSeconds(15), ReturnImmediately = true };
            using (var search = new ManagementObjectSearcher(new ManagementScope(scope), new ObjectQuery(query), options))
            using (var results = search.Get()) return results.Cast<ManagementObject>().ToList();
        }
        static long Number(ManagementObject row, string key) {
            object value = row[key];
            if (value == null) throw new InvalidOperationException();
            return Convert.ToInt64(value, CultureInfo.InvariantCulture);
        }
        static bool? IsEncrypted(string drive) {
            try {
                using (var volume = Query(Encryption, "SELECT * FROM Win32_EncryptableVolume WHERE DriveLetter='"
                        + drive + "'").Single()) {
                    using (var args = volume.GetMethodParameters("GetConversionStatus")) {
                        if (args != null) args["PrecisionFactor"] = 0u;
                        using (var result = volume.InvokeMethod("GetConversionStatus", args, null)) {
                            if (result["ReturnValue"] == null || Convert.ToUInt32(result["ReturnValue"]) != 0
                                    || result["ConversionStatus"] == null) return null;
                            return Convert.ToUInt32(result["ConversionStatus"]) != 0;
                        }
                    }
                }
            } catch (Exception) { return null; }
        }
        static int? Dword(string path, string name) {
            using (var key = Registry.LocalMachine.OpenSubKey(path, false))
                return key == null ? null : key.GetValue(name) as int?;
        }
        internal static bool? Fast(int? enabled, int? hibernation, int? policy) {
            if (hibernation == 0) return false;
            if (policy == 1) return true;
            return enabled == 1 ? true : enabled == 0 ? false : (bool?)null;
        }
        internal static bool? Scheduled(string[] entries) {
            if (entries == null) return null;
            var checks = entries.Select(s => (s ?? "").Trim().ToLowerInvariant())
                                .Where(s => s.Contains("autochk")).ToList();
            if (checks.Count == 0) return null;
            return checks.Count != 1 || checks[0] != "autocheck autochk *";
        }
        // Win32_LogicalDisk.Chkdsk has a counterintuitive flag. True requests
        // the shortened /I index scan. Use full index and directory-cycle checks.
        // https://learn.microsoft.com/windows/win32/cimwin32prov/chkdsk-method-in-class-win32-logicaldisk
        internal static Dictionary<string, bool> OfflineCheckOptions() {
            return new Dictionary<string, bool> {
                { "FixErrors", true },
                { "VigorousIndexCheck", false },
                { "SkipFolderCycle", false },
                { "ForceDismount", false },
                { "RecoverBadSectors", false },
                { "OKToRunAtBootUp", true }
            };
        }
        // Use the Windows CHKDSK interface to request an offline filesystem
        // repair on the *running* Windows volume. A normal startup check alone
        // can leave a newly resized NTFS volume marked dirty.
        internal static int RequestOfflineCheck(Assessment current) {
            if (!current.Permits("schedule", current.Fingerprint) ||
                !String.Equals(System.IO.Path.GetPathRoot(Environment.SystemDirectory),
                               current.Drive + @"\", StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException();
            using (var volume = Query(@"root\CIMV2", "SELECT * FROM Win32_LogicalDisk WHERE DeviceID='" +
                                    current.Drive + "'").Single()) {
                if (Number(volume, "DriveType") != 3 || !String.Equals(volume["FileSystem"] as string,
                        "NTFS", StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException();
                using (var args = volume.GetMethodParameters("Chkdsk")) {
                    foreach (var option in OfflineCheckOptions()) args[option.Key] = option.Value;
                    using (var result = volume.InvokeMethod("Chkdsk", args, null)) {
                        if (result["ReturnValue"] == null) throw new InvalidOperationException();
                        return Convert.ToInt32(result["ReturnValue"], CultureInfo.InvariantCulture);
                    }
                }
            }
        }
        internal static Assessment Read(bool estimate = false) {
            if (!Environment.Is64BitOperatingSystem) throw new NotSupportedException();
            string drive = System.IO.Path.GetPathRoot(Environment.SystemDirectory).TrimEnd('\\').ToUpperInvariant();
            if (!System.Text.RegularExpressions.Regex.IsMatch(drive, @"\A[A-Z]:\z")) throw new InvalidOperationException();
            uint firmware;
            var result = new Assessment { Drive = drive, Uefi = GetFirmwareType(out firmware) && firmware == 2 };
            using (var part = Query(Storage, "SELECT * FROM MSFT_Partition WHERE IsBoot=TRUE").Single())
            using (var disk = Query(Storage, "SELECT * FROM MSFT_Disk WHERE Number=" +
                    Number(part, "DiskNumber").ToString(CultureInfo.InvariantCulture)).Single())
            using (var volume = Query(@"root\cimv2", "SELECT * FROM Win32_Volume WHERE DriveLetter='" + drive + "'").Single()) {
                var paths = part["AccessPaths"] as string[];
                if (Convert.ToChar(part["DriveLetter"]) != drive[0] || paths == null
                        || !paths.Contains(volume["DeviceID"] as string, StringComparer.OrdinalIgnoreCase)
                        || Number(volume, "DriveType") != 3) throw new InvalidOperationException();
                result.Bytes = Number(part, "Size");
                result.Free = Number(volume, "FreeSpace");
                result.DiskBytes = Number(disk, "Size");
                result.Dirty = volume["DirtyBitSet"] as bool?;
                result.Ntfs = String.Equals(volume["FileSystem"] as string, "NTFS", StringComparison.OrdinalIgnoreCase);
                result.Encrypted = IsEncrypted(drive);
                result.Unallocated = Number(disk, "LargestFreeExtent");
                result.Logical = checked((int)Number(disk, "LogicalSectorSize"));
                result.Physical = checked((int)Number(disk, "PhysicalSectorSize"));
                result.Healthy = Number(disk, "HealthStatus") == 0;
                long bus = Number(disk, "BusType");
                result.InternalGpt = (bus == 17 || bus == 11 || bus == 3 || bus == 1 || bus == 10)
                    && Number(disk, "PartitionStyle") == 2 && true.Equals(disk["IsBoot"]) && true.Equals(disk["IsSystem"])
                    && false.Equals(disk["IsReadOnly"]) && false.Equals(disk["IsOffline"]) && false.Equals(part["IsReadOnly"])
                    && false.Equals(part["IsOffline"]);
                var same = Query(Storage, "SELECT * FROM MSFT_Partition WHERE DiskNumber=" +
                                     Number(part, "DiskNumber").ToString(CultureInfo.InvariantCulture));
                try {
                    Func<ManagementObject, string> gpt = p => Convert.ToString(p["GptType"]).Trim('{','}').ToLowerInvariant();
                    result.Efi = same.Count(p => gpt(p) == "c12a7328-f81f-11d2-ba4b-00a0c93ec93b" && true.Equals(p["IsSystem"])) == 1;
                    result.OtherLinux = same.Any(p => gpt(p) == "0fc63daf-8483-4772-8e79-3d69d8477de4"
                        || gpt(p) == "4f68bce3-e8cd-4db1-96e7-fbcaf984b709");
                    result.InternalGpt &= gpt(part) == "ebd0a0a2-b9e5-4433-87c0-68b6b72699c7";
                } finally { foreach (var p in same) p.Dispose(); }
                if (Number(disk, "PartitionStyle") == 2) {
                    result.Fingerprint = Assessment.Identity(disk["Guid"] as string, part["Guid"] as string,
                                                            volume["DeviceID"] as string);
                } else {
                    throw new NotSupportedException("GPT");
                }
                // GetSupportedSize may launch a long Windows optimization analysis.
                // Only request it when the owner asks for the optional estimate.
                if (estimate && result.Healthy && result.Ntfs && result.InternalGpt
                        && result.Encrypted == false && result.Dirty == false) {
                    try {
                        using (var bounds = part.InvokeMethod("GetSupportedSize", null,
                                new InvokeMethodOptions { Timeout = TimeSpan.FromSeconds(30) })) {
                            if (bounds["ReturnValue"] != null && Convert.ToUInt32(bounds["ReturnValue"]) == 0
                                    && bounds["SizeMin"] != null)
                                result.ShrinkEstimate = Math.Max(0, result.Bytes - Convert.ToInt64(bounds["SizeMin"]));
                        }
                    } catch (Exception) { /* The USB installer computes its own safe floor. */ }
                }
            }
            using (var session = Registry.LocalMachine.OpenSubKey(SystemKey + "Session Manager", false))
                result.CheckPending = session == null ? null : Scheduled(session.GetValue("BootExecute") as string[]);
            result.FastStartup = Fast(Dword(SystemKey + @"Session Manager\Power", "HiberbootEnabled"),
                Dword(SystemKey + "Power", "HibernateEnabled"),
                Dword(@"SOFTWARE\Policies\Microsoft\Windows\System", "HiberbootEnabled"));
            int? secure = Dword(SystemKey + @"SecureBoot\State", "UEFISecureBootEnabled");
            result.SecureBoot = secure == 0 ? false : secure == 1 ? true : (bool?)null;
            if (!result.WellFormed()) throw new InvalidOperationException();
            return result;
        }
    }
}
