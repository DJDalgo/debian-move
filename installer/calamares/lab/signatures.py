"""Remove a single, reviewed filesystem marker from a verified free GPT extent."""

import os
import stat

from apps import diagnostics
from installer.assessment import region
from installer.assessment.windows import EvidenceError


def clear_marker(fd, selected, found, consent):
    """The descriptor must be exclusively pinned by the caller. No probing outside the range."""
    if not region.consent_matches(found, consent) or region.inspect(fd, selected) != found:
        raise EvidenceError("The previous filesystem marker changed. Review the space again.")
    fields = [region.MAGIC[found["kind"]]]
    if found["kind"] == "ntfs":
        fields.append((510, b"\x55\xaa"))
    for relative, magic in fields:
        if (relative < 0 or relative + len(magic) > selected.size
                or os.pread(fd, len(magic), selected.offset + relative) != magic):
            raise EvidenceError("The previous filesystem marker could not be verified.")
    for relative, magic in fields:
        if os.pwrite(fd, bytes(len(magic)), selected.offset + relative) != len(magic):
            raise EvidenceError("The old marker could not be cleared completely. Check the drive.")
    os.fsync(fd)
    if region.inspect(fd, selected)["kind"] != "empty":
        raise EvidenceError("Another marker remains. Setup stopped before creating the Debian partition.")


def prepare_region(target, preserved, selected, consent, transaction, revalidate):
    import fcntl

    def pinned(flags):
        descriptor = os.open(target.path, os.O_NOFOLLOW | os.O_CLOEXEC | flags)
        try:
            meta = os.fstat(descriptor)
            if not stat.S_ISBLK(meta.st_mode) or meta.st_rdev != target.device_id:
                raise EvidenceError("The selected drive changed while checking the free space.")
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            revalidate()
            return descriptor
        except BaseException:
            os.close(descriptor)
            raise

    if region.extent(preserved, selected.start, selected.count) != selected:
        raise EvidenceError("The approved disk or free space changed.")
    fd = pinned(os.O_RDONLY)
    try:
        found = region.inspect(fd, selected)
    finally:
        os.close(fd)
    if found["kind"] != "empty":
        if not region.consent_matches(found, consent):
            diagnostics.record("signatures", "signature_review", device="target")
            raise EvidenceError("Space reserved for Debian contains remnants of a previous filesystem "
                                f"({found['kind']}). Removing this marker affects recovery of old files. "
                                "Finish any Windows check, then use the prepared space and review this step.")
        transaction.update("clearing", signature=found["kind"])
        # O_EXCL on the whole block device refuses any active mounted partitions.
        # Only the small, fixed signature fields are addressed. Never wipe a partition table.
        fd = pinned(os.O_RDWR | os.O_EXCL)
        try:
            revalidate()
            clear_marker(fd, selected, found, consent)
        finally:
            os.close(fd)
        diagnostics.record("signatures", "ok", device="target")
    revalidate()
    transaction.update("clear")
