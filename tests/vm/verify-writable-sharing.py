"""Verify changes through installed-system sharing on a disposable Windows copy."""

import json
import os
import pwd
import subprocess
import sys
import tempfile
from contextlib import ExitStack, suppress
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from installer.assessment import runtime
from installer.assessment.live import command, mounted_volume
from installer.assessment.windows import regular_file


def as_account(account, program, *arguments, check=True):
    return subprocess.run([sys.executable, "-c", program, *map(str, arguments)], check=check,
                          user=account.pw_uid, group=account.pw_gid, extra_groups=[], capture_output=True)


def main():
    if (os.geteuid() != 0 or os.readlink("/proc/self/ns/mnt") == os.readlink("/proc/1/ns/mnt")
            or Path("/sys/class/dmi/id/sys_vendor").read_text().strip() != "QEMU"
            or command(["/usr/bin/findmnt", "-n", "-o", "SOURCE", "/"],
                       stdout=subprocess.PIPE).stdout.strip() != b"/dev/vda1"
            or command(["/usr/bin/lsblk", "-bdn", "-o", "SIZE,SERIAL", "/dev/sda"],
                       stdout=subprocess.PIPE).stdout.split() != [b"120259084288", b"MOVELABGENUINE"]):
        raise SystemExit("Use a private namespace and the tagged disposable copy of Windows.")
    disk = Path("/dev/sda3")
    raw = command(["/usr/sbin/blkid", "--probe", "-o", "export", disk], stdout=subprocess.PIPE).stdout.decode()
    ids = dict(line.split("=", 1) for line in raw.splitlines() if "=" in line)
    identity = {"partition_uuid": ids["PART_ENTRY_UUID"].lower(), "filesystem_uuid": ids["UUID"]}
    account = pwd.getpwnam("moveguest")
    other = pwd.getpwnam("nobody")
    profile = ["Users", "MoveLab"]
    advanced = ["Move Projects", "Round trip"]
    runtime.verify_write_access(runtime.verified_volume(identity))
    with mounted_volume(disk, "ntfs", writable=True, uid=account.pw_uid, gid=account.pw_gid) as source:
        with suppress(FileExistsError):
            os.mkdir(advanced[0], dir_fd=source)
        folder = os.open(advanced[0], os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=source)
        try:
            with suppress(FileExistsError):
                os.mkdir(advanced[1], dir_fd=folder)
        finally:
            os.close(folder)

    config = {"schema_version": 2, "uid": account.pw_uid, "access": "read_write", "profile": profile,
              "system": identity, "volumes": [{**identity, "letter": "C:",
                                               "folders": [[*profile, "Documents"], advanced]}]}
    edit = """
from pathlib import Path
import errno
import sys
root = Path(sys.argv[1])
original = root / 'Documents' / 'move-dual-boot.txt'
assert original.read_text().strip(), 'The original Windows file is missing'
try:
    (root / 'Documents' / 'My Music').stat()
except OSError as error:
    assert error.errno == errno.ELOOP, error
else:
    raise AssertionError('A Windows junction could be followed')
with original.open('a', encoding='utf-8') as output:
    output.write('Debian ' + sys.argv[2] + '\\n')
folder = root / 'Round trip'
(folder / 'temporary.txt').write_text('temporary', encoding='utf-8')
(folder / 'temporary.txt').unlink()
(folder / 'new.txt').write_text('Created on Debian ' + sys.argv[2] + '\\n', encoding='utf-8')
(folder / 'new.txt').replace(folder / 'Café from Debian.txt')
try:
    (folder / 'CON.txt').touch()
except OSError:
    pass
else:
    raise AssertionError('A Windows reserved filename was accepted')
"""
    with tempfile.TemporaryDirectory(dir="/run") as temporary:
        parent = Path(temporary)
        parent.chmod(0o755)
        runtime.DESTINATION = parent / "Windows Files"
        runtime.DESTINATION.mkdir(mode=0o755)
        for mode in ("move", "dual_boot"):
            config["mode"] = mode
            with ExitStack() as stack:
                runtime.active_shares(stack, runtime.validate_configuration(config), account)
                try:
                    as_account(account, edit, runtime.DESTINATION, mode)
                except subprocess.CalledProcessError as error:
                    raise AssertionError(error.stderr.decode()) from error
                denied = as_account(other, "from pathlib import Path; import sys; Path(sys.argv[1]).read_bytes()",
                                    runtime.DESTINATION / "Documents" / "move-dual-boot.txt", check=False)
                assert denied.returncode and b"PermissionError" in denied.stderr
            assert not list(runtime.DESTINATION.iterdir())
    with mounted_volume(disk, "ntfs") as source:
        with regular_file(source, (*profile, "Documents", "move-dual-boot.txt")) as original:
            data = original.read()
            assert b"Debian move\n" in data and b"Debian dual_boot\n" in data
        with regular_file(source, (*advanced, "Café from Debian.txt")) as new_file:
            assert new_file.read() == b"Created on Debian dual_boot\n"
    print(json.dumps({"modes": ["move", "dual_boot"], "original_file_updated": True,
                      "advanced_folder_write": True, "other_user_denied": True,
                      "cleanup": True}, ensure_ascii=True))


if __name__ == "__main__":
    main()
