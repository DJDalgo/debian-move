"""Publish only explicitly approved Windows folders using bind mounts."""

import os
import subprocess
from contextlib import ExitStack, contextmanager

from installer.assessment.folders import checked_folder, valid_name, verify_writable_tree
from installer.assessment.live import command
from installer.assessment.windows import EvidenceError, FOLDERS


@contextmanager
def share_folders(volume, profile, selected, destination):
    """Publish a version 1 profile selection as read-only."""
    if len(profile) != 2 or profile[0].casefold() != "users":
        raise EvidenceError("Choose a verified Windows profile.")
    if not selected or len(set(selected)) != len(selected) or not set(selected) <= set(FOLDERS):
        raise EvidenceError("Choose supported Windows folders.")
    with publish_folders([(volume, [*profile, folder], folder) for folder in selected], destination):
        yield


@contextmanager
def publish_folders(selections, destination, *, writable=False, uid=None):
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY | os.O_CLOEXEC
    target = os.open(destination, flags)
    try:
        metadata = os.fstat(target)
        if metadata.st_uid != 0 or metadata.st_mode & 0o022:
            raise EvidenceError("Folder sharing needs a protected destination.")
        mode_before = metadata.st_mode & 0o777
        with ExitStack() as opened, ExitStack() as cleanup:
            os.fchmod(target, 0o700)
            cleanup.callback(os.fchmod, target, mode_before)
            verified = []
            for volume, parts, name in selections:
                if bool(os.fstatvfs(volume).f_flag & os.ST_RDONLY) == writable or not valid_name(name):
                    raise EvidenceError("The Windows folders could not be shared with the selected access.")
                source = opened.enter_context(checked_folder(volume, parts, check_attributes=writable))
                info = os.fstat(source)
                if uid is not None and (info.st_uid != uid or info.st_mode & 0o077):
                    raise EvidenceError("The Windows share is not restricted to the selected Debian account.")
                if writable:
                    verify_writable_tree(source)
                verified.append((source, name))
            for source, name in verified:
                os.mkdir(name, mode=0o700, dir_fd=target)
                cleanup.callback(os.rmdir, name, dir_fd=target)
                point = destination / name
                command(["/usr/bin/mount", "--no-canonicalize", "--bind",
                         f"/proc/self/fd/{source}", str(point)], pass_fds=(source,))
                cleanup.callback(command, ["/usr/bin/umount", str(point)])
                mode = "rw" if writable else "ro"
                flags = {mode, "nosuid", "nodev", "noexec", "nosymfollow"}
                command(["/usr/bin/mount", "--no-canonicalize", "-o",
                         "remount,bind," + ",".join(sorted(flags)), str(point)])
                output = command(["/usr/bin/findmnt", "-n", "-o", "VFS-OPTIONS", "--mountpoint", str(point)],
                                 stdout=subprocess.PIPE).stdout.decode().strip()
                if not flags.issubset(output.split(",")):
                    raise EvidenceError("A shared folder is missing required access protections.")
            os.fchmod(target, mode_before)
            try:
                yield
            finally:
                os.fchmod(target, 0o700)
    finally:
        os.close(target)
