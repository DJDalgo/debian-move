"""Lab replacement for the Calamares partition module."""

import sys

import libcalamares

sys.path.insert(0, "/opt/debian-move-lab")
from installer.calamares.lab import queue


def pretty_name():
    return {
        "prepare": "Check the USB and Windows drive, then create Debian’s partition",
        "configure": "Prepare startup choices",
        "verify": "Verify both startup entries",
        "appbridge": "Set up selected apps and copy Windows app data",
        "restart": "Finish setup and prepare startup choices",
    }.get(libcalamares.job.configuration.get("phase"), "Debian Move storage checks")


def run():
    storage = libcalamares.globalstorage
    phase = libcalamares.job.configuration.get("phase")
    step = phase if phase in queue.diagnostics.OPERATIONS else "unknown"
    queue.diagnostics.record(step, "started")
    try:
        queue.installer_mode()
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
        elif phase == "appbridge":
            root = queue.installation_root(storage.value("rootMountPoint"), storage.value("partitions"))
            queue.install_appbridge(root, storage.value("debianMoveLabApprovalDigest"),
                                   storage.value("username"))
        elif phase == "restart":
            queue.schedule_restart(storage.value("rootMountPoint"), storage.value("debianMoveLabApprovalDigest"))
        else:
            raise queue.EvidenceError("Unknown installer lab step.")
    except (queue.EvidenceError, OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        message = str(error) if isinstance(error, queue.EvidenceError) else "The expected lab records are unavailable."
        queue.diagnostics.record(step, "failed", -1)
        return ("Debian Move setup stopped", message)
    queue.diagnostics.record(step, "ok")
    return None
