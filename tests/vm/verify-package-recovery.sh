#!/usr/bin/env bash
# Debian 13 build VM only, in a private mount namespace. No installer or real disks.
set -euo pipefail
[[ $EUID = 0 && $1 = --disposable-guest ]]
systemd-detect-virt --vm --quiet
[[ $(readlink /proc/self/ns/mnt) != "$(readlink /proc/1/ns/mnt)" ]]
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
trap 'umount /var/lib/dpkg || true; rm -rf -- "$work"' EXIT
cp -a /var/lib/dpkg "$work/db"
mount --bind "$work/db" /var/lib/dpkg
[[ "$work/db/status" -ef /var/lib/dpkg/status ]]
mkdir -p "$work/pkg/DEBIAN"
cat > "$work/pkg/DEBIAN/control" <<'EOF'
Package: move-fixture
Version: 1.0
Architecture: all
Maintainer: Test <test@example.invalid>
Description: Unpacked-only package recovery fixture
EOF
cat > "$work/pkg/DEBIAN/postinst" <<'EOF'
#!/bin/sh
echo "synthetic-private-output" >&2
exit 23
EOF
chmod 755 "$work/pkg/DEBIAN/postinst"
dpkg-deb --build "$work/pkg" "$work/probe.deb" >/dev/null
dpkg --unpack "$work/probe.deb" >/dev/null
python3 -B - <<'PY'
import json
from pathlib import Path
import subprocess
from apps import maintenance as m
assert m.audit()["code"] == "configure"
job = subprocess.run(["target/debug/debian-move","appbridge-install","--events"],
                     text=True, capture_output=True, input='["7zip","vlc","gimp"]', timeout=60, check=False)
events = list(map(json.loads,job.stdout.splitlines()))
assert job.returncode == 1 and len(events) == 2, events
assert events[-1]["problem"]["code"] == "configure" and len(events[-1]["packages"]) == 3, events
assert "synthetic-private-output" not in job.stdout + job.stderr
failure = m.recover("configure", {})
assert failure["code"] == "script" and failure["package"] == "move-fixture", failure
assert "synthetic-private-output" not in str(failure)
Path("/var/lib/dpkg/info/move-fixture.postinst").write_text("#!/bin/sh\nexit 0\n")
assert m.recover("configure", {}) is None
assert m.audit() is None
print("Pending dpkg, single queue block, failed maintainer script, redaction, recovery and APT check passed.")
PY
# Interrupt only our configure child, after the synthetic package's own
# postinst has confirmed that the copied database is mid-transaction.
dpkg --unpack "$work/probe.deb" >/dev/null
python3 -B - "$work" <<'PY'
import os
from pathlib import Path
import subprocess
import sys
import time
from apps import maintenance as m
temp = Path(sys.argv[1])
script = Path("/var/lib/dpkg/info/move-fixture.postinst")
assert os.path.samefile(script, temp / "db/info/move-fixture.postinst")
script.write_text(f"""#!/bin/sh
set -e
echo ready > "{temp}/ready"
while [ ! -e "{temp}/done" ]; do sleep 0.1; done
""")
with subprocess.Popen(["dpkg", "--configure", "move-fixture"], stdout=subprocess.DEVNULL,
                      start_new_session=True) as child:
    try:
        for _ in range(300):
            if (temp / "ready").exists():
                break
            time.sleep(0.1)
        assert (temp / "ready").exists() and child.poll() is None
        child.kill()
        assert child.wait(timeout=10) == -9
    finally:
        (temp / "done").touch()
time.sleep(0.25)
assert m.audit()["code"] == "configure"
assert m.recover("configure", {}) is None
assert m.audit() is None
print("Interrupted private dpkg configuration recovered and re-audited.")
PY
sed -i '/^Version:/a Depends: move-no-such-fixture-dependency' "$work/pkg/DEBIAN/control"
printf '#!/bin/sh\nexit 0\n' > "$work/pkg/DEBIAN/postinst"
dpkg-deb --build "$work/pkg" "$work/broken.deb" >/dev/null
dpkg --unpack "$work/broken.deb" >/dev/null
python3 -B - <<'PY'
from apps import maintenance as m
assert m.recover("configure", {})["code"] == "dependencies"
report = {}
result = m.recover("preview", report)
assert result["code"] == "removal" and "proposal" not in report, result
assert m.audit()["code"] == "configure"
print("Broken dependency detected. Proposed package removal refused without changes.")
PY
dpkg --unpack "$work/probe.deb" >/dev/null
printf '#!/bin/sh\nexit 0\n' > /var/lib/dpkg/info/move-fixture.postinst
dpkg --configure move-fixture >/dev/null
test -z "$(dpkg --audit)"
apt-get -s --no-remove upgrade >/dev/null
echo "Ordinary APT upgrade simulation passed."
