// SPDX-License-Identifier: GPL-3.0-or-later
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Threading;

namespace DebianMove {
    internal sealed class StorageFullException : IOException { }
    internal static class Media {
        internal const string RufusHash = "8351a56c134aa6dd26a930d702cc3fd57f11ef90b17e55a8de960d5a73d46cfc";
        internal const string RufusSigner = "FC4686753937A93FDCD48C2BB4375E239AF92DCB";
        internal static string Digest(string path) {
            using (var stream = File.OpenRead(path))
            using (var hash = SHA256.Create()) return Assessment.Hex(hash.ComputeHash(stream));
        }
        internal static bool Matches(Stream input, long expectedSize, string expectedHash, IProgress<int> progress,
                                     CancellationToken cancellation) {
            if (!Assessment.ValidId(expectedHash) || expectedSize <= 0 || input.Length != expectedSize) return false;
            using (var hash = SHA256.Create()) {
                var chunk = new byte[1024 * 1024];
                int n, last = -1;
                long total = 0;
                while ((n = input.Read(chunk, 0, chunk.Length)) > 0) {
                    cancellation.ThrowIfCancellationRequested();
                    hash.TransformBlock(chunk, 0, n, null, 0);
                    total += n;
                    int pct = (int)(100L * total / expectedSize);
                    if (pct != last && progress != null) progress.Report(pct);
                    last = pct;
                }
                hash.TransformFinalBlock(new byte[0], 0, 0);
                return total == expectedSize && Assessment.Hex(hash.Hash) == expectedHash;
            }
        }
        // Keep the ISO outside the PE image. The CLR only needs to map the
        // small program, and the optional sign-in copy omits the installer.
        internal const string Marker = "DebianMove.ISO.1";
        internal static long Prefix(Stream source, long size) {
            if (size <= 0 || size >= source.Length || source.Length - size <= Marker.Length)
                throw new InvalidDataException();
            long prefix = source.Length - size - Marker.Length;
            source.Position = prefix;
            foreach (char c in Marker)
                if (source.ReadByte() != (int)c) throw new InvalidDataException();
            return prefix;
        }
        internal static bool Bundled {
            get {
                if (Build.IsoBytes.Equals(0L)) return true; // Offscreen component views.
                using (var source = File.OpenRead(Actions.Executable)) {
                    if (source.Length <= Build.IsoBytes) return false;
                    Prefix(source, Build.IsoBytes);
                    return true;
                }
            }
        }
        internal static byte[] HelperBytes(Stream source, long imageBytes) {
            long count = source.Length > imageBytes ? Prefix(source, imageBytes) : source.Length;
            if (count < 1 || count > 16 * 1024 * 1024) throw new InvalidDataException();
            source.Position = 0;
            byte[] data = new BinaryReader(source).ReadBytes((int)count);
            if (data.Length != count) throw new EndOfStreamException();
            return data;
        }
        // Verify the exact program bytes, then keep the file read-locked while
        // Windows opens it. An existing sign-in copy must match byte for byte.
        internal static FileStream LockHelper(string destination, byte[] data, bool reuse) {
            if (!reuse || !File.Exists(destination)) {
                using (var output = new FileStream(destination, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
                    output.Write(data, 0, data.Length); output.Flush(true);
                }
            }
            if ((File.GetAttributes(destination) & FileAttributes.ReparsePoint) != 0)
                throw new InvalidDataException();
            var locked = File.OpenRead(destination);
            try {
                using (var hash = SHA256.Create()) {
                    if (!Matches(locked, data.Length, Assessment.Hex(hash.ComputeHash(data)), null, CancellationToken.None))
                        throw new InvalidDataException();
                }
                return locked;
            } catch { locked.Dispose(); throw; }
        }
        internal static void InstallHelper(string destination) {
            using (var source = File.OpenRead(Actions.Executable))
            using (LockHelper(destination, HelperBytes(source, Build.IsoBytes), true)) { }
        }
        // Elevating a multi-gigabyte installer makes Windows read the whole
        // image for every prompt. Elevate just the same small program instead.
        internal static Assessment WithWorker(Func<string, Assessment> run) {
            Handoff.EnsureLocal();
            string folder = Path.Combine(Handoff.Folder, Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(folder);
            string file = Path.Combine(folder, "Debian Move Check.exe");
            try {
                using (var source = File.OpenRead(Actions.Executable))
                using (LockHelper(file, HelperBytes(source, Build.IsoBytes), false)) {
                    if (Directory.GetFileSystemEntries(folder).Length != 1 ||
                            (File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0)
                        throw new InvalidDataException();
                    return run(file);
                }
            } finally {
                try { File.Delete(file); Directory.Delete(folder, false); } catch (IOException) { } catch (UnauthorizedAccessException) { }
            }
        }
        internal static void CopyImage(Stream source, Stream output, long size, IProgress<int> progress,
                                       CancellationToken token) {
            Prefix(source, size);
            var buffer = new byte[1024 * 1024];
            long total = 0;
            int last = -1;
            while (total < size) {
                token.ThrowIfCancellationRequested();
                int n = source.Read(buffer, 0, (int)Math.Min(buffer.Length, size - total));
                if (n <= 0) throw new EndOfStreamException();
                output.Write(buffer, 0, n);
                total += n;
                int pct = (int)(100L * total / size);
                if (pct != last && progress != null) progress.Report(pct);
                last = pct;
            }
        }
        internal static FileStream Extract(IProgress<int> extract, IProgress<int> verify, CancellationToken token) {
            Handoff.EnsureLocal();
            if (new DriveInfo(Path.GetPathRoot(Handoff.Folder)).AvailableFreeSpace < Build.IsoBytes + 128L * 1024 * 1024)
                throw new StorageFullException();
            var directory = Path.Combine(Handoff.Folder, "USB-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(directory);
            string file = Path.Combine(directory, "debian-move-" + Build.Label.Replace(' ', '-') + "-amd64.iso");
            try {
                using (var source = File.OpenRead(Actions.Executable))
                using (var output = new FileStream(file, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
                    CopyImage(source, output, Build.IsoBytes, extract, token);
                    output.Flush(true);
                }
                return VerifiedIso(file, verify, token);
            } catch {
                Discard(file);
                throw;
            }
        }
        internal static void Discard(string file) {
            string parent = Path.GetDirectoryName(file);
            if (!String.Equals(Path.GetDirectoryName(parent), Handoff.Folder, StringComparison.OrdinalIgnoreCase)
                    || !Path.GetFileName(parent).StartsWith("USB-", StringComparison.Ordinal)
                    || Path.GetExtension(file) != ".iso") return;
            try { File.Delete(file); Directory.Delete(parent, false); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
        internal static void VerifyResource() {
            using (var resource = Assembly.GetExecutingAssembly().GetManifestResourceStream("Rufus.exe")) {
                if (resource == null || !Matches(resource, 1985016, RufusHash, null, CancellationToken.None))
                    throw new InvalidDataException();
            }
        }
        internal static FileStream VerifiedIso(string path, IProgress<int> progress, CancellationToken token) {
            if (!Path.IsPathRooted(path) || path.StartsWith(@"\\", StringComparison.Ordinal)
                    || !String.Equals(Path.GetExtension(path), ".iso", StringComparison.OrdinalIgnoreCase)
                    || (File.GetAttributes(path) & (FileAttributes.Offline | FileAttributes.ReparsePoint)) != 0)
                throw new InvalidDataException();
            var iso = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read, 1048576, FileOptions.SequentialScan);
            try {
                if (!Matches(iso, Build.IsoBytes, Build.IsoHash, progress, token)) throw new InvalidDataException();
                return iso;
            } catch { iso.Dispose(); throw; }
        }
        internal static void SaveCopy(Stream source, string destination, long size, string digest,
                                      IProgress<int> progress, CancellationToken token) {
            if (!Path.IsPathRooted(destination) || destination.StartsWith(@"\\", StringComparison.Ordinal)
                    || !String.Equals(Path.GetExtension(destination), ".iso", StringComparison.OrdinalIgnoreCase)
                    || destination.IndexOf(':', 2) >= 0 || File.Exists(destination))
                throw new IOException();
            var folder = new DirectoryInfo(Path.GetDirectoryName(destination));
            for (var p = folder; p != null; p = p.Parent)
                if ((p.Attributes & (FileAttributes.Offline | FileAttributes.ReparsePoint)) != 0)
                    throw new IOException();
            string staging = Path.Combine(folder.FullName, ".move-" + Guid.NewGuid().ToString("N") + ".part");
            bool created = false;
            try {
                using (var output = new FileStream(staging, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None)) {
                    created = true;
                    source.Position = 0;
                    byte[] buffer = new byte[1048576];
                    long total = 0;
                    int count, last = -1;
                    while ((count = source.Read(buffer, 0, buffer.Length)) != 0) {
                        token.ThrowIfCancellationRequested();
                        output.Write(buffer, 0, count);
                        total += count;
                        int pct = (int)(100L * total / size);
                        if (pct != last && progress != null) progress.Report(pct);
                        last = pct;
                    }
                    output.Flush(true);
                    output.Position = 0;
                    if (!Matches(output, size, digest, null, token)) throw new InvalidDataException();
                }
                token.ThrowIfCancellationRequested();
                File.Move(staging, destination);
                created = false;
            } finally {
                if (created) File.Delete(staging);
            }
        }
        internal static void OpenRufus(FileStream iso) {
            VerifyResource();
            Handoff.EnsureLocal();
            string folder = Path.Combine(Handoff.Folder, Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(folder);
            string file = Path.Combine(folder, "rufus-4.16.exe");
            try {
                using (var input = Assembly.GetExecutingAssembly().GetManifestResourceStream("Rufus.exe"))
                using (var target = new FileStream(file, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
                    input.CopyTo(target); target.Flush(true);
                }
                using (var locked = File.OpenRead(file))
                using (var certificate = new X509Certificate2(X509Certificate.CreateFromSignedFile(file))) {
                    if (!Matches(locked, 1985016, RufusHash, null, CancellationToken.None)
                            || certificate.Thumbprint != RufusSigner) throw new InvalidDataException();
                    // Only preselect the verified image. Rufus owns device selection
                    // and erase consent. Never automate the Start button.
                    using (var tool = Process.Start(new ProcessStartInfo(file, "-i \"" + iso.Name + "\"") {
                        WorkingDirectory = Environment.SystemDirectory, UseShellExecute = true, Verb = "runas"
                    })) {
                        tool.WaitForExit();
                        if (tool.ExitCode != 0) throw new InvalidOperationException();
                    }
                }
            } finally {
                try { File.Delete(file); Directory.Delete(folder, false); } catch (IOException) { } catch (UnauthorizedAccessException) { }
            }
        }
    }
}
