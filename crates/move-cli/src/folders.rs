use std::ffi::{CString, OsStr};
use std::fs::{self, File, OpenOptions};
use std::io;
use std::os::fd::{AsRawFd, FromRawFd, RawFd};
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};

const CHANGED: &str = "A Windows folder changed during verification.";
const UNSAFE_ITEM: &str =
    "A selected folder contains a Windows link, encrypted file or unsupported item.";
const LIST_LIMIT: &str = "This location has too many folders to list. Enter a folder path instead.";

pub fn directory(fd: RawFd) -> Result<File, &'static str> {
    OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NONBLOCK | libc::O_DIRECTORY)
        .open(format!("/proc/self/fd/{fd}"))
        .map_err(|_| CHANGED)
}

fn entries(parent: &File) -> Result<fs::ReadDir, &'static str> {
    fs::read_dir(format!("/proc/self/fd/{}", parent.as_raw_fd())).map_err(|_| CHANGED)
}

pub fn open_named(parent: &File, name: &OsStr, is_dir: bool) -> io::Result<File> {
    let name = CString::new(name.as_encoded_bytes())?;
    let flags = libc::O_RDONLY | libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC;
    let flags = flags | if is_dir { libc::O_DIRECTORY } else { 0 };
    // SAFETY: parent remains open, name is NUL terminated, and flags cannot create a file.
    let fd = unsafe { libc::openat(parent.as_raw_fd(), name.as_ptr(), flags) };
    if fd < 0 {
        return Err(io::Error::last_os_error());
    }
    // SAFETY: successful openat returns an owned descriptor.
    Ok(unsafe { File::from_raw_fd(fd) })
}

fn open_child(parent: &File, entry: &fs::DirEntry, is_dir: bool) -> Result<File, &'static str> {
    open_named(parent, &entry.file_name(), is_dir).map_err(|_| CHANGED)
}

// NTFS reparse point, offline, EFS, recall-on-open and recall-on-data-access.
const UNAVAILABLE: u32 = 0x400 | 0x1000 | 0x4000 | 0x40000 | 0x400000;

pub(crate) fn ntfs_flags(file: &File) -> Result<(), &'static str> {
    let mut flags = [0; 4];
    // SAFETY: file is a live descriptor and the fixed buffer covers the supplied length.
    let length = unsafe {
        libc::fgetxattr(
            file.as_raw_fd(),
            c"system.ntfs_attrib_be".as_ptr(),
            flags.as_mut_ptr().cast(),
            flags.len(),
        )
    };
    if length == 4 && u32::from_be_bytes(flags) & (0x1000 | 0x40000 | 0x400000) != 0 {
        return Err(
            "[F12] Download online-only files in Windows before sharing or importing them.",
        );
    }
    if length != 4 || u32::from_be_bytes(flags) & UNAVAILABLE != 0 {
        return Err(UNSAFE_ITEM);
    }
    Ok(())
}

pub fn browse(fd: RawFd) -> Result<Vec<String>, &'static str> {
    let parent = directory(fd)?;
    let device = parent.metadata().map_err(|_| CHANGED)?.dev();
    let mut names = Vec::new();
    for (count, entry) in entries(&parent)?.enumerate() {
        if count == 500_000 || names.len() == 32_768 {
            return Err(LIST_LIMIT);
        }
        let entry = entry.map_err(|_| CHANGED)?;
        let before = entry.metadata().map_err(|_| CHANGED)?;
        if !before.is_dir() || before.dev() != device {
            continue;
        }
        let Ok(child) = open_child(&parent, &entry, true) else {
            continue;
        };
        let after = child.metadata().map_err(|_| CHANGED)?;
        if after.dev() == device && before.ino() == after.ino() && ntfs_flags(&child).is_ok() {
            if let Ok(name) = entry.file_name().into_string() {
                names.push(name);
            }
        }
    }
    Ok(names)
}

pub fn verify_writable(fd: RawFd) -> Result<(), &'static str> {
    fn visit(
        parent: &File,
        depth: u8,
        device: u64,
        remaining: &mut usize,
    ) -> Result<(), &'static str> {
        if depth > 64 {
            return Err("Choose a smaller folder without deeply nested subfolders.");
        }
        for entry in entries(parent)? {
            *remaining = remaining.checked_sub(1).ok_or(
                "Choose smaller folders so Debian can check every item before enabling edits.",
            )?;
            let entry = entry.map_err(|_| CHANGED)?;
            let before = entry.metadata().map_err(|_| CHANGED)?;
            if before.is_symlink() {
                // Published folders use nosymfollow, so these entries cannot lead outside the share.
                continue;
            }
            let is_dir = before.is_dir();
            if before.dev() != device || !(is_dir || (before.is_file() && before.nlink() == 1)) {
                return Err(UNSAFE_ITEM);
            }
            let child = open_child(parent, &entry, is_dir)?;
            let after = child.metadata().map_err(|_| CHANGED)?;
            if after.dev() != device
                || after.ino() != before.ino()
                || !(if is_dir {
                    after.is_dir()
                } else {
                    after.is_file() && after.nlink() == 1
                })
            {
                return Err(CHANGED);
            }
            ntfs_flags(&child)?;
            if is_dir {
                visit(&child, depth + 1, device, remaining)?;
            }
        }
        Ok(())
    }

    let root = directory(fd)?;
    ntfs_flags(&root)?;
    visit(
        &root,
        0,
        root.metadata().map_err(|_| CHANGED)?.dev(),
        &mut 500_000,
    )
}
