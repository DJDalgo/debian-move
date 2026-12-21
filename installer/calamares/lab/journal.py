"""Two alternating, checksummed ESP records. No Windows paths or account data."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile
import time
from uuid import uuid4

from apps import diagnostics
from installer.assessment import history
from installer.assessment.windows import EvidenceError
from installer.calamares.handoff import partitions_after_resize


def initial(note, approval, actual_size, previous=None):
    plan = note["proposal"]["plan"]
    disk, windows = plan["preserve"], plan["windows"]
    selection = note.get("appbridge") or {}
    return {"version": 1, "id": str(uuid4()), "generation": (previous or {}).get("generation", 0) + 1,
            "approval": approval, "system": windows["system_uuid"], "esp": windows["efi_uuid"],
            "original": history.outline(disk),
            "prepared": history.outline(dict(disk, partitions=partitions_after_resize(plan))),
            "start": plan["debian_root_start_lba"], "count": plan["debian_root_sectors"],
            "original_ntfs_bytes": actual_size, "ntfs_bytes": actual_size,
            "verify_windows": False, "root": None, "stage": "reviewed", "completed": ["reviewed"],
            "pending": sorted(history.STEPS["reviewed"]), "time": int(time.time()),
            "resumed": history.digest(previous) if previous else None,
            "manifest": {"apps": len(selection.get("apps", [])), "imports": bool(selection.get("data")),
                         "gaming": bool(selection.get("gaming")), "selection": history.digest(selection)},
            "error": None}


def store(esp, value, before):
    folder = Path(esp) / "EFI" / history.DIRECTORY
    if history.read(esp) != before:
        raise EvidenceError("The recovery record changed. Setup stopped.")
    if before is None:
        folder.mkdir(mode=0o700)
    path = folder / f"setup-{value['generation'] % 2}.json"
    payload = json.dumps({"transaction": value, "digest": history.digest(value)}, sort_keys=True).encode()
    if history.decode(payload) != value:
        raise EvidenceError("The installation journal did not validate.")
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        except OSError:
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
        handle = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(handle)
        finally:
            os.close(handle)
        if history.read(esp) != value:
            raise EvidenceError("Could not verify the saved installation record.")
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def startup_volume(target, esp):
    from installer.calamares.lab.queue import run
    node = (Path("/dev/disk/by-partuuid") / esp).resolve(strict=True)
    target.check_partition(esp, node)
    location = Path(tempfile.mkdtemp(dir="/run", prefix="move-record-"))
    try:
        run(["/usr/bin/mount", "-t", "vfat", "-o", "rw,nosuid,nodev,noexec,umask=0077", node, location])
        try:
            target.check_partition(esp, node)
            verify_mount(location, esp)
            yield location
        finally:
            run(["/usr/bin/umount", location])
    finally:
        # Never recursively clean up a potentially mounted directory.
        location.rmdir()


def verify_mount(path, esp):
    from installer.calamares.lab.queue import run
    link = Path("/dev/disk/by-partuuid") / esp
    device = link.resolve(strict=True).stat().st_rdev
    seen = run(["/usr/bin/findmnt", "-rn", "-o", "MAJ:MIN,FSTYPE", "-M", path]).decode().split()
    if seen != [f"{os.major(device)}:{os.minor(device)}", "vfat"]:
        raise EvidenceError("The recovery record is not on the verified startup partition.")


class Transaction:
    def __init__(self, value, target=None, location=None):
        self.value = value
        self.target = target
        self.location = location

    @classmethod
    def begin(cls, target, note, approval, actual_size):
        plan = note["proposal"]["plan"]
        esp = plan["windows"]["efi_uuid"]
        with startup_volume(target, esp) as location:
            old = history.read(location)
            resume = history.recovery(old, plan["preserve"], plan["windows"])
            if resume:
                if (note.get("resume") != resume["token"] or plan.get("windows_shrink")
                        or plan["debian_root_start_lba"] != resume["start"]
                        or plan["debian_root_sectors"] != resume["count"]
                        or old.get("ntfs_bytes") != actual_size):
                    raise EvidenceError("Review and confirm the already prepared space. Windows will not be shrunk again.")
            elif note.get("resume"):
                raise EvidenceError("The interrupted setup record is no longer available.")
            value = initial(note, approval, actual_size, old)
            store(location, value, old)
        diagnostics.record("journal", "recovered" if old else "started")
        return cls(value, target=target)

    @classmethod
    def mounted(cls, root, note, approval):
        location = root / "boot/efi"
        esp = note["proposal"]["plan"]["windows"]["efi_uuid"]
        verify_mount(location, esp)
        value = history.read(location)
        if not value or value["approval"] != approval or value["esp"] != esp:
            raise EvidenceError(history.REVIEW)
        return cls(value, location=location)

    @classmethod
    def finish(cls, note, approval):
        from installer.calamares.lab.target import InstallDisk
        from installer.calamares.lab.queue import run
        plan = note["proposal"]["plan"]
        target = InstallDisk.identify(plan["preserve"], run)
        esp = plan["windows"]["efi_uuid"]
        with startup_volume(target, esp) as location:
            value = history.read(location)
            if not value or value["approval"] != approval or value["esp"] != esp:
                raise EvidenceError(history.REVIEW)
            transaction = cls(value, location=location)
            transaction.update("complete")
        return transaction.value

    def update(self, stage, **fields):
        value = self.value
        if stage not in history.STEPS[value["stage"]]:
            raise EvidenceError("An installation step is out of order. " + history.REVIEW)
        self._save(dict(value, stage=stage, completed=[*value["completed"], stage],
                        pending=sorted(history.STEPS[stage]), **fields))

    def fail(self, reason):
        self._save(dict(self.value, error=reason))

    def _save(self, changed):
        changed.update(generation=self.value["generation"] + 1, time=int(time.time()))
        if self.location:
            verify_mount(self.location, self.value["esp"])
            store(self.location, changed, self.value)
        else:
            with startup_volume(self.target, self.value["esp"]) as esp:
                store(esp, changed, self.value)
        self.value = changed
