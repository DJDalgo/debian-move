use crate::folders::{directory, ntfs_flags, open_named};
use regex::Regex;
use serde::Deserialize;
use std::ffi::{CString, OsStr};
use std::fs::File;
use std::io;
use std::mem::MaybeUninit;
use std::os::fd::{AsRawFd, FromRawFd, RawFd};
use std::os::unix::fs::MetadataExt;

const SOURCE: &str = "The selected Windows app files could not be opened safely.";
const DESTINATION: &str = "Could not write the AppBridge copy.";

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    base: Vec<String>,
    pattern: String,
    depth: usize,
    count: usize,
    min_free: u64,
    ntfs: bool,
}

fn component(name: &str) -> bool {
    !matches!(name, "" | "." | "..")
        && !name.bytes().any(|byte| {
            matches!(
                byte,
                0..=31 | b'<' | b'>' | b':' | b'"' | b'/' | b'\\' | b'|' | b'?' | b'*'
            )
        })
}

fn available(file: &File) -> io::Result<u64> {
    let mut buffer = MaybeUninit::<libc::statvfs>::uninit();
    // SAFETY: the live descriptor and pointer refer to a file and an output statvfs structure.
    if unsafe { libc::fstatvfs(file.as_raw_fd(), buffer.as_mut_ptr()) } != 0 {
        return Err(io::Error::last_os_error());
    }
    // SAFETY: a successful fstatvfs initializes the output structure.
    let info = unsafe { buffer.assume_init() };
    Ok(info.f_bavail.saturating_mul(info.f_frsize))
}

fn output(root: &File, path: &[String]) -> io::Result<File> {
    let mut parent = root.try_clone()?;
    let (name, directories) = path.split_last().ok_or(io::ErrorKind::InvalidInput)?;
    for subdirectory in directories {
        let name = CString::new(subdirectory.as_bytes())?;
        // SAFETY: parent remains open and name is NUL terminated.
        if unsafe { libc::mkdirat(parent.as_raw_fd(), name.as_ptr(), 0o700) } != 0 {
            let error = io::Error::last_os_error();
            if error.kind() != io::ErrorKind::AlreadyExists {
                return Err(error);
            }
        }
        parent = open_named(&parent, OsStr::new(subdirectory), true)?;
    }
    let name = CString::new(name.as_bytes())?;
    let flags = libc::O_WRONLY | libc::O_CREAT | libc::O_EXCL | libc::O_NOFOLLOW | libc::O_CLOEXEC;
    // SAFETY: parent remains open, name is NUL terminated and mode is limited to the owner.
    let fd = unsafe { libc::openat(parent.as_raw_fd(), name.as_ptr(), flags, 0o600) };
    if fd < 0 {
        return Err(io::Error::last_os_error());
    }
    // SAFETY: successful openat returns an owned descriptor.
    Ok(unsafe { File::from_raw_fd(fd) })
}

struct CopyTree<'a> {
    destination: &'a File,
    device: u64,
    pattern: Regex,
    depth: usize,
    remaining: usize,
    ntfs: bool,
    min_free: u64,
}

impl CopyTree<'_> {
    fn visit(&mut self, parent: &File, path: &mut Vec<String>) -> Result<usize, &'static str> {
        let mut copied = 0;
        let entries = std::fs::read_dir(format!("/proc/self/fd/{}", parent.as_raw_fd()))
            .map_err(|_| SOURCE)?;
        for entry in entries {
            self.remaining = self
                .remaining
                .checked_sub(1)
                .ok_or("Too many files for this AppBridge transfer.")?;
            let entry = entry.map_err(|_| SOURCE)?;
            let Ok(name) = entry.file_name().into_string() else {
                continue;
            };
            if !component(&name) {
                continue;
            }
            let before = entry.metadata().map_err(|_| SOURCE)?;
            if before.is_symlink()
                || !(before.is_file() || before.is_dir())
                || (before.is_file() && before.nlink() != 1)
            {
                continue;
            }
            path.push(name);
            if (before.is_dir() && path.len() < self.depth)
                || (before.is_file() && self.pattern.is_match(&path.join("/")))
            {
                let mut child = open_named(
                    parent,
                    OsStr::new(path.last().ok_or(SOURCE)?),
                    before.is_dir(),
                )
                .map_err(|_| SOURCE)?;
                let after = child.metadata().map_err(|_| SOURCE)?;
                if after.dev() != self.device
                    || after.dev() != before.dev()
                    || after.ino() != before.ino()
                    || after.is_dir() != before.is_dir()
                    || after.is_file() != before.is_file()
                    || (after.is_file() && (after.nlink() != 1 || after.len() != before.len()))
                {
                    return Err(SOURCE);
                }
                if self.ntfs {
                    ntfs_flags(&child)?;
                }
                if after.is_dir() {
                    copied += self.visit(&child, path)?;
                } else {
                    if after.len().saturating_add(self.min_free)
                        > available(self.destination).map_err(|_| DESTINATION)?
                    {
                        return Err("There is not enough space for this AppBridge transfer.");
                    }
                    let mut target = output(self.destination, path).map_err(|_| DESTINATION)?;
                    if io::copy(&mut child, &mut target).map_err(|_| DESTINATION)? != after.len() {
                        return Err(SOURCE);
                    }
                    copied += 1;
                }
            }
            path.pop();
        }
        Ok(copied)
    }
}

pub fn copy(source: RawFd, destination: RawFd, request: Request) -> Result<usize, &'static str> {
    if request.base.is_empty()
        || request.base.len() > 32
        || !request.base.iter().all(|name| component(name))
        || !(1..=64).contains(&request.depth)
        || !(1..=500_000).contains(&request.count)
        || request.pattern.len() > 1024
    {
        return Err("The AppBridge file selection is invalid.");
    }
    let pattern = Regex::new(&format!(r"\A(?:{})\z", request.pattern))
        .map_err(|_| "The AppBridge file selection is invalid.")?;
    let mut source = directory(source)?;
    let destination = directory(destination)?;
    let device = source.metadata().map_err(|_| SOURCE)?.dev();
    for part in request.base {
        source = match open_named(&source, OsStr::new(&part), true) {
            Ok(directory) => directory,
            Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(0),
            Err(_) => return Err(SOURCE),
        };
        if request.ntfs {
            ntfs_flags(&source)?;
        }
        if source.metadata().map_err(|_| SOURCE)?.dev() != device {
            return Err(SOURCE);
        }
    }
    CopyTree {
        destination: &destination,
        device,
        pattern,
        depth: request.depth,
        remaining: request.count,
        ntfs: request.ntfs,
        min_free: request.min_free,
    }
    .visit(&source, &mut Vec::new())
}
