"""Exercise multiple prepared links and a missing sibling on a fresh NTFS file in QEMU."""

import os
from pathlib import Path
import pwd
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from installer.assessment import runtime
from installer.assessment.live import mounted_volume
from installer.assessment.sharing import publish_folders
from installer.assessment.windows import regular_file


def as_user(account, script, *paths):
    subprocess.run([sys.executable, "-c", script, *paths], check=True,
                   user=account.pw_uid, group=account.pw_gid, extra_groups=[])


def main():
    if (os.geteuid() or Path("/sys/class/dmi/id/sys_vendor").read_text().strip() != "QEMU"
            or os.readlink("/proc/self/ns/mnt") == os.readlink("/proc/1/ns/mnt")):
        raise SystemExit("Use a disposable QEMU guest with a private mount namespace.")
    account = pwd.getpwnam("nobody")
    options = dict(uid=account.pw_uid, gid=account.pw_gid)
    identity = {"partition_uuid": "12345678-4321-1234-1234-123456789abc", "filesystem_uuid": "1234567812345678"}
    profile = ["Users", "Sample"]
    paths = [[*profile, "Documents"], [*profile, "Music"], ["Gone"], ["Projects", "Documents"]]
    config = {"schema_version": 2, "mode": "dual_boot", "uid": account.pw_uid, "access": "read_write",
              "profile": profile, "system": identity, "volumes": [
                  {**identity, "letter": "C:", "folders": paths},
              ]}
    runtime.validate_configuration(config)
    with tempfile.TemporaryDirectory() as work:
        image = Path(work) / "fixture.ntfs"
        with image.open("xb") as file:
            file.truncate(128 * 1024 * 1024)
        subprocess.run(["mkntfs", "-F", "-Q", image], check=True, stdout=subprocess.DEVNULL)
        with mounted_volume(image, "ntfs", writable=True, **options) as volume:
            for parts in (paths[0], paths[1], paths[3]):
                directory = Path(f"/proc/self/fd/{volume}").joinpath(*parts)
                directory.mkdir(parents=True, exist_ok=True)
                (directory / "Windows.txt").write_text("Windows\n")
        # Never recursively clean up a path that held a mount.
        parent = Path(tempfile.mkdtemp(dir="/run"))
        parent.chmod(0o755)
        runtime.DESTINATION = parent / "Windows Files"
        runtime.DESTINATION.mkdir(mode=0o755)
        layout = runtime.folder_layout(config)[0][1]
        assert [label for _, label in layout] == ["Documents", "Music", "Gone", "Documents (C 2)"]
        for writable in (False, True):
            status = runtime.waiting_folders(config, account)
            denied = """
from pathlib import Path
import sys
folder = Path(sys.argv[1])
assert any(folder.iterdir())
try:
    (folder / "Wrong disk.txt").touch()
except PermissionError:
    pass
else:
    raise AssertionError("A waiting folder permitted writes")
"""
            as_user(account, denied, runtime.DESTINATION / "Documents")
            missing = []
            with mounted_volume(image, "ntfs", writable=writable, **options) as volume:
                selected = [(volume, parts, label) for parts, label in layout]
                with publish_folders(selected, runtime.DESTINATION, writable=writable, uid=account.pw_uid,
                                     prepared=True, unavailable=lambda name, reason: missing.append(name)):
                    assert missing == ["Gone"]
                    for label in status:
                        folder = runtime.DESTINATION / label
                        if label == "Gone":
                            as_user(account, denied, folder)
                            continue
                        action = """
from pathlib import Path
import sys
path = Path(sys.argv[1]) / 'Windows.txt'
assert path.read_text() == "Windows\\n"
try:
    path.write_text("Debian\\n")
    path.replace(path.with_name('Résumé.txt'))
    assert sys.argv[2] == 'rw'
except OSError:
    assert sys.argv[2] == 'ro'
"""
                        as_user(account, action, folder, "rw" if writable else "ro")
            for label in status:
                folder = runtime.DESTINATION / label
                assert not os.path.ismount(folder)
                as_user(account, denied, folder)
        with mounted_volume(image, "ntfs") as volume:
            for parts in (paths[0], paths[1], paths[3]):
                with regular_file(volume, (*parts, "Résumé.txt")) as file:
                    assert file.read() == b"Debian\n"
        for label in status:
            path = runtime.DESTINATION / label
            (path / "Open AppBridge for folder status.txt").unlink()
            path.rmdir()
        runtime.DESTINATION.rmdir()
        parent.rmdir()
    print("Multiple mapped NTFS folders passed read-only, writable, missing, collision and reconnect checks.")


if __name__ == "__main__":
    main()
