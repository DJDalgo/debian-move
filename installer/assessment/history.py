"""Parse untrusted recovery records. A journal can block a write, never authorize one."""

import hashlib
import json
from pathlib import Path
import re
from uuid import UUID

from installer.assessment.windows import EvidenceError

DIRECTORY = "DebianMove"
STEPS = {
    "reviewed": {"shrinking", "prepared"},
    "shrinking": {"shrunk"},
    "shrunk": {"changing_table"},
    "changing_table": {"prepared"},
    "prepared": {"clearing", "clear"},
    "clearing": {"clear"},
    "clear": {"creating"},
    "creating": {"created"},
    "created": {"formatting"},
    "formatting": {"formatted"},
    "formatted": {"copying"},
    "copying": {"copied"},
    "copied": {"bootloader"},
    "bootloader": {"verified"},
    "verified": {"apps"},
    "apps": {"complete"},
    "complete": set(),
}
REVIEW = ("An earlier setup stopped during a disk change. Do not resize or format again. "
          "Export diagnostics and verify Windows and the partition layout before continuing.")
LIMIT = 128 * 1024


def digest(value):
    return hashlib.sha256(json.dumps(value, separators=(",", ":"), sort_keys=True,
                                     allow_nan=False).encode("utf-8")).hexdigest()


def outline(disk):
    return {"disk": disk["uuid"], "sector": disk["sector_bytes"], "total": disk["total_sectors"],
            "first": disk["first_usable_lba"], "last": disk["last_usable_lba"],
            "partitions": sorted([[p["uuid"], p["type_uuid"], p["start_lba"], p["sectors"],
                                  p.get("filesystem_uuid")] for p in disk["partitions"]])}


def _guid(text):
    return isinstance(text, str) and str(UUID(text)) == text and UUID(text).int != 0


def _amount(value):
    return type(value) is int and 0 < value < 2**63


def _layout(table):
    if (set(table) != {"disk", "sector", "total", "first", "last", "partitions"}
            or not _guid(table["disk"]) or type(table["sector"]) is not int
            or table["sector"] not in (512, 4096)
            or not all(_amount(table[k]) for k in ("first", "last", "total"))
            or not 1 < table["first"] < table["last"] < table["total"] - 1
            or table["sector"] * table["total"] >= 2**63
            or not isinstance(table["partitions"], list) or not 2 <= len(table["partitions"]) <= 4096):
        raise ValueError
    seen = {}
    end = table["first"]
    for row in sorted(table["partitions"], key=lambda part: part[2]):
        key, kind, start, count, volume = row
        if (not _guid(key) or not _guid(kind) or key in seen or not _amount(start) or not _amount(count)
                or not end <= start < start + count <= table["last"] + 1
                or volume is not None and not re.fullmatch(r"[a-zA-Z0-9._:-]{1,128}", volume)):
            raise ValueError
        seen[key] = row
        end = start + count
    return seen


def _validate(body):
    fields = {"version", "id", "generation", "approval", "system", "esp", "original", "prepared",
              "start", "count", "original_ntfs_bytes", "ntfs_bytes", "verify_windows", "root",
              "stage", "completed", "pending", "time", "resumed", "manifest", "error"}
    if "bootloader" in body["completed"]:
        fields.update(("bootloader", "original_windows"))
        if body["bootloader"] != "debian" or not re.fullmatch("[a-f0-9]{64}", body["original_windows"]):
            raise ValueError
    if "clearing" in body["completed"]:
        fields.add("signature")
        if body["signature"] not in ("ext2", "ext3", "ext4", "ntfs", "xfs"):
            raise ValueError
    manifest = body["manifest"]
    if (set(body) != fields or type(body["version"]) is not int
            or body["pending"] != sorted(STEPS[body["stage"]]) or not _amount(body["time"])
            or body["resumed"] is not None and not re.fullmatch("[a-f0-9]{64}", body["resumed"])
            or body["error"] is not None and not re.fullmatch(r"resize|allocation|R\d{2}", body["error"])
            or set(manifest) != {"apps", "imports", "gaming", "selection"}
            or type(manifest["apps"]) is not int or not 0 <= manifest["apps"] <= 10000
            or not all(type(manifest[k]) is bool for k in ("imports", "gaming"))
            or not re.fullmatch("[a-f0-9]{64}", manifest["selection"])):
        raise ValueError
    original, prepared = body["original"], body["prepared"]
    old, new = _layout(original), _layout(prepared)
    windows = body["system"]
    first, count = body["start"], body["count"]
    sector = prepared["sector"]
    if (dict(original, partitions=prepared["partitions"]) != prepared or old.keys() != new.keys()
            or body["esp"] == windows or body["esp"] not in new or windows not in new
            or new[body["esp"]][1] != "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
            or new[windows][1] != "ebd0a0a2-b9e5-4433-87c0-68b6b72699c7"
            or any(old[k] != new[k] for k in old if k != windows)
            or old[windows][:3] != new[windows][:3] or old[windows][4] != new[windows][4]
            or old[windows][3] < new[windows][3]
            or not prepared["first"] <= first < first + count <= prepared["last"] + 1
            or first * sector % 1048576 or count * sector % 1048576
            or any(row[2] < first + count and first < row[2] + row[3] for row in new.values())
            or not _amount(body["ntfs_bytes"]) or not _amount(body["original_ntfs_bytes"])
            or body["ntfs_bytes"] % sector or body["original_ntfs_bytes"] % sector
            or not body["ntfs_bytes"] <= body["original_ntfs_bytes"] <= old[windows][3] * sector
            or ("shrunk" in body["completed"] or old == new) and body["ntfs_bytes"] > new[windows][3] * sector
            or old != new and first != new[windows][2] + new[windows][3]
            or "prepared" in body["completed"] and ("shrunk" in body["completed"]) != (old != new)
            or ("creating" in body["completed"] and (not _guid(body["root"]) or body["root"] in new))
            or ("creating" not in body["completed"] and body["root"] is not None)):
        raise ValueError


def decode(raw):
    try:
        if len(raw) > LIMIT:
            raise ValueError
        item = json.loads(raw)
        body = item["transaction"]
        if (set(item) != {"transaction", "digest"} or item["digest"] != digest(body) or body["version"] != 1
                or str(UUID(body["id"])) != body["id"] or type(body["generation"]) is not int
                or not 1 <= body["generation"] <= 10000 or body["stage"] not in STEPS
                or type(body["start"]) is not int or type(body["count"]) is not int
                or min(body["start"], body["count"]) < 1 or type(body["verify_windows"]) is not bool
                or not re.fullmatch(r"[a-f0-9]{64}", body["approval"])
                or not isinstance(body["completed"], list) or not body["completed"]
                or body["completed"][0] != "reviewed" or body["completed"][-1] != body["stage"]
                or any(right not in STEPS[left] for left, right in zip(body["completed"], body["completed"][1:]))):
            raise ValueError
        _validate(body)
        return body
    except (ValueError, KeyError, IndexError, TypeError, RecursionError, AttributeError) as error:
        raise EvidenceError("The previous installation record is damaged. " + REVIEW) from error


def read(esp):
    folder = Path(esp) / "EFI" / DIRECTORY
    if not folder.exists():
        return None
    if folder.is_symlink() or not folder.is_dir():
        raise EvidenceError(REVIEW)
    entries = []
    for slot in (0, 1):
        path = folder / f"setup-{slot}.json"
        if path.exists():
            if path.is_symlink() or not path.is_file():
                raise EvidenceError(REVIEW)
            with path.open("rb") as stream:
                item = decode(stream.read(LIMIT+1))
            if item["generation"] % 2 != slot:
                raise EvidenceError(REVIEW)
            entries.append(item)
    if not entries or any(child.name not in ("setup-0.json", "setup-1.json") for child in folder.iterdir()):
        raise EvidenceError(REVIEW)
    entries.sort(key=lambda item: item["generation"])
    if len(entries) == 1 and entries[0]["generation"] != 1:
        raise EvidenceError(REVIEW)
    if len(entries) == 2:
        older, newer = entries
        if newer["generation"] != older["generation"] + 1:
            raise EvidenceError(REVIEW)
        if newer["id"] == older["id"]:
            fixed = ("original", "prepared", "start", "count", "approval", "manifest", "system",
                     "esp", "original_ntfs_bytes", "resumed")
            if (any(older[key] != newer[key] for key in fixed)
                    or newer["completed"] not in (older["completed"], [*older["completed"], newer["stage"]])):
                raise EvidenceError(REVIEW)
        elif newer["resumed"] != digest(older) or newer["stage"] != "reviewed":
            raise EvidenceError(REVIEW)
    return entries[-1]


def recovery(item, disk, windows):
    """Only reuse a verified free gap. An in-progress filesystem write is never replayed."""
    if not item:
        return None
    if item["stage"] == "complete":
        raise EvidenceError("A previous Debian Move installation was completed. Start it from the boot menu.")
    current = outline(disk)
    if (item.get("system") != windows["system_uuid"] or item.get("esp") != windows["efi_uuid"]
            or item["stage"] not in ("reviewed", "changing_table", "prepared", "clearing", "clear", "creating")
            or current != item.get("prepared")):
        raise EvidenceError(REVIEW)
    from installer.assessment.region import extent
    extent(disk, item["start"], item["count"])
    return {"start": item["start"], "count": item["count"], "token": digest(item),
            "capacity": item["count"] * disk["sector_bytes"] // 1024**3,
            "stage": item["stage"]}
