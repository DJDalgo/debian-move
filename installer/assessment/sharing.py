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
def publish_folders(selections, destination, *, writable=False, uid=None, unavailable=None,
                    prepared=False):
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY | os.O_CLOEXEC
    target = os.open(destination, flags)
    try:
        metadata = os.fstat(target)
        if metadata.st_uid != 0 or metadata.st_mode & 0o022:
            raise EvidenceError("Folder sharing needs a protected destination.")
        mode_before = metadata.st_mode & 0o777
        with ExitStack() as opened, ExitStack() as cleanup:
            verified = []
            for volume, parts, name in selections:
                if bool(os.fstatvfs(volume).f_flag & os.ST_RDONLY) == writable or not valid_name(name):
                    raise EvidenceError("The Windows folders could not be shared with the selected access.")
                try:
                    source = opened.enter_context(checked_folder(volume, parts, check_attributes=writable))
                    info = os.fstat(source)
                    if uid is not None and (info.st_uid != uid or info.st_mode & 0o077):
                        raise EvidenceError("The Windows share is not restricted to the selected Debian account.")
                    if writable:
                        verify_writable_tree(source)
                except (EvidenceError, OSError) as error:
                    if unavailable is None:
                        raise
                    unavailable(name, str(error) if isinstance(error, EvidenceError)
                                else "This folder is missing or could not be checked.")
                    continue
                verified.append((source, name))
            # Keep the protected waiting folders visible while a large tree is checked.
            # Hide the parent only during the bind and mount-option changes.
            os.fchmod(target, 0o700)
            cleanup.callback(os.fchmod, target, mode_before)
            for source, name in verified:
                point = destination / name
                if prepared:
                    placeholder = os.open(name, flags, dir_fd=target)
                    try:
                        info = os.fstat(placeholder)
                        if (info.st_uid != 0 or info.st_mode & 0o022 or info.st_dev != metadata.st_dev
                                or os.path.ismount(point)):
                            raise EvidenceError("The Windows folder destination is already in use.")
                    finally:
                        os.close(placeholder)
                else:
                    os.mkdir(name, mode=0o700, dir_fd=target)
                    cleanup.callback(os.rmdir, name, dir_fd=target)
                command(["/usr/bin/mount", "--no-canonicalize", "--bind",
                         f"/proc/self/fd/{source}", str(point)], pass_fds=(source,))
                cleanup.callback(command, ["/usr/bin/umount", str(point)])
                mode = "rw" if writable else "ro"
                protections = {mode, "nosuid", "nodev", "noexec", "nosymfollow"}
                command(["/usr/bin/mount", "--no-canonicalize", "-o",
                         "remount,bind," + ",".join(sorted(protections)), str(point)])
                output = command(["/usr/bin/findmnt", "-n", "-o", "VFS-OPTIONS", "--mountpoint", str(point)],
                                 stdout=subprocess.PIPE).stdout.decode().strip()
                if not protections.issubset(output.split(",")):
                    raise EvidenceError("A shared folder is missing required access protections.")
            os.fchmod(target, mode_before)
            try:
                yield
            finally:
                os.fchmod(target, 0o700)
    finally:
        os.close(target)
