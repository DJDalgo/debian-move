#!/usr/bin/env bash
set -euo pipefail

if (( EUID != 0 || $# != 2 )); then
    printf '%s\n' 'Run in the tagged disposable QEMU guest with the compiled lab worker and reviewed proposal.' >&2
    exit 2
fi
if [[ "$(cat /sys/class/dmi/id/sys_vendor)" != QEMU ||
      "$(findmnt -n -o SOURCE /)" != /dev/vda1 ||
      "$(lsblk -dn -o SERIAL /dev/vdb)" != MOVELABWINDOWSFIXTUR ||
      "$(lsblk -b -dn -o SIZE /dev/vdb)" != 68719476736 ]]; then
    printf '%s\n' 'The tagged disposable disk was not found.' >&2
    exit 1
fi

work=$(mktemp -d)
printf 'Storage lab evidence directory %s\n' "$work"
sfdisk --json /dev/vdb > "$work/before.json"
sha256sum /dev/vdb{1,2,3,4} > "$work/before.sha256"
python3 - "$2" "$work/overlapping.json" <<'PY'
import json
import sys
from pathlib import Path

plan = json.loads(Path(sys.argv[1]).read_text())
plan["plan"]["debian_root_start_lba"] = plan["plan"]["preserve"]["partitions"][2]["start_lba"]
Path(sys.argv[2]).write_text(json.dumps(plan))
PY
if "$1" --apply-tagged-fixture < "$work/overlapping.json"; then
    printf '%s\n' 'The storage worker unexpectedly accepted an overlapping proposal.' >&2
    exit 1
fi
sfdisk --json /dev/vdb | cmp - "$work/before.json"

"$1" --apply-tagged-fixture < "$2"
udevadm settle
sfdisk --json /dev/vdb > "$work/after.json"
sha256sum -c "$work/before.sha256"
python3 - "$work" "$2" <<'PY'
import json
import sys
from pathlib import Path

work = Path(sys.argv[1])
before = json.loads((work / "before.json").read_text())["partitiontable"]
after = json.loads((work / "after.json").read_text())["partitiontable"]
reviewed = json.loads(Path(sys.argv[2]).read_text())["plan"]
before_partitions = before.pop("partitions")
after_partitions = after.pop("partitions")
assert before == after
assert all(partition in after_partitions for partition in before_partitions)
new = [partition for partition in after_partitions if partition not in before_partitions]
assert len(new) == 1
assert new[0]["node"] == "/dev/vdb5"
assert new[0]["start"] == reviewed["debian_root_start_lba"]
assert new[0]["size"] == reviewed["debian_root_sectors"]
PY
[[ "$(blkid -s TYPE -o value /dev/vdb5)" == ext4 ]]
if "$1" --apply-tagged-fixture < "$2"; then
    printf '%s\n' 'The storage worker unexpectedly accepted an already executed proposal.' >&2
    exit 1
fi
printf '%s\n' 'The existing partitions are byte-for-byte unchanged. The reviewed ext4 partition is ready.'
