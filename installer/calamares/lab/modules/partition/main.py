"""Lab replacement for the Calamares partition module."""

import sys

import libcalamares

sys.path.insert(0, "/opt/debian-move-lab")
from installer.calamares.lab import queue


def pretty_name():
    return {
        "prepare": "Verify the Windows drive and create Debian’s partition",
        "configure": "Prepare startup choices",
        "verify": "Verify both startup entries",
    }.get(libcalamares.job.configuration.get("phase"), "Debian Move storage checks")


def run():
    storage = libcalamares.globalstorage
    phase = libcalamares.job.configuration.get("phase")
    try:
        queue.require_lab()
        if phase == "prepare":
            approval_digest, mounts, sharing = queue.prepare()
            storage.insert("debianMoveLabApprovalDigest", approval_digest)
            if sharing is not None:
                storage.insert("debianMoveLabSharing", sharing)
            for name, value in mounts.items():
                storage.insert(name, value)
        elif phase == "configure":
            root = queue.installation_root(storage.value("rootMountPoint"), storage.value("partitions"))
            signatures = queue.configure(root, storage.value("debianMoveLabApprovalDigest"),
                                         storage.value("username"), storage.value("debianMoveLabSharing"))
            storage.insert("debianMoveLabBootFiles", signatures)
        elif phase == "verify":
            partitions = storage.value("partitions")
            root = queue.installation_root(storage.value("rootMountPoint"), partitions)
            queue.verify(root, storage.value("debianMoveLabBootFiles"), partitions[1])
        else:
            raise queue.EvidenceError("Unknown installer lab step.")
    except (queue.EvidenceError, OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        message = str(error) if isinstance(error, queue.EvidenceError) else "The expected lab records are unavailable."
        return ("Debian Move lab stopped", message)
    return None
