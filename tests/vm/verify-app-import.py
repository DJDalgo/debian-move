"""Prove the installed-account handoff with synthetic hive and NTFS files in QEMU."""

import hashlib
import json
import os
from pathlib import Path
import pwd
import subprocess
import sys
import tempfile

PROJECT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(PROJECT), str(PROJECT / "tests/apps")]
from apps.deferred import as_account
from installer.assessment.live import mounted_volume
from installer.assessment.windows import SOFTWARE, VERSION_KEY
from test_data import choices, profile_files
from test_registry import make_hive


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main(template):
    if (os.geteuid() or Path("/sys/class/dmi/id/sys_vendor").read_text().strip() != "QEMU"
            or os.readlink("/proc/self/ns/mnt") == os.readlink("/proc/1/ns/mnt")):
        raise SystemExit("Use sudo inside a disposable QEMU guest with a private mount namespace.")
    account = pwd.getpwnam(os.environ["SUDO_USER"])
    uid, gid = account.pw_uid, account.pw_gid
    assert uid >= 1000 and gid > 0
    request = {"apps": choices(), "profile": ["Users", "Sample"], "data": True, "gaming": False}
    with tempfile.TemporaryDirectory(dir="/var/tmp") as tmp:
        work = Path(tmp)
        image = work / "fixture.ntfs"
        with image.open("xb") as file:
            file.truncate(128 * 1024 * 1024)
        subprocess.run(["mkntfs", "-F", "-Q", image], check=True, stdout=subprocess.DEVNULL)
        home = work / "new"
        home.mkdir(mode=0o700)
        os.chown(home, uid, gid)
        with mounted_volume(image, "ntfs", uid, gid, writable=True) as source:
            root = Path(f"/proc/self/fd/{source}")
            software = root.joinpath(*SOFTWARE)
            software.parent.mkdir(parents=True)
            make_hive(template, software, [(VERSION_KEY, {"SystemRoot": r"F:\Windows"})])
            profile = root.joinpath(*request["profile"])
            for name, content in profile_files().items():
                file = profile / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(content, encoding="utf-8")
            try:
                as_account(source, home, uid, gid, "/home/test", request)
            except subprocess.CalledProcessError:
                assert not list(home.iterdir())
            else:
                raise AssertionError("A writable import source was accepted")
        before = digest(image)
        with mounted_volume(image, "ntfs", uid, gid) as source:
            report = as_account(source, home, uid, gid, "/home/test", request)
            assert len(report) == 16 and set(report.values()) == {"imported", "copied"}, report
            assert report["VLC music playlists"] == "copied"
            assert report["Obsidian vaults"] == "imported"
            vaults = home / ".var/app/md.obsidian.Obsidian/config/obsidian/obsidian.json"
            paths = [v["path"] for v in json.loads(vaults.read_text())["vaults"].values()]
            assert paths == ["/home/test/Windows AppBridge/Obsidian vaults/Notes"]
            assert (home / "Windows AppBridge/Obsidian vaults/Notes/Folder/Résumé.md").read_text() == "note"
            assert "Music.flac" in "".join(p.read_text() for p in (home / "Windows AppBridge/VLC music playlists").iterdir())
            for path in home.rglob("*"):
                assert path.lstat().st_uid == uid
                if path.is_file():
                    assert b"SECRET" not in path.read_bytes()
            again = as_account(source, home, uid, gid, "/home/test", request)
            assert list(again.values()) == ["preserved"] * 16, again
        assert digest(image) == before
    print("All 16 imports across 12 apps passed on NTFS. Retries preserved every collection and the NTFS image.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
