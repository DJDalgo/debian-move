"""Defensive checks before exposing asynchronous results to Qt bindings."""

import re
from installer.assessment.folders import DRIVE, valid_profile, allowed_folder
from installer.assessment.windows import FOLDERS

GUID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}")


def number(n):
    return type(n) is int and 0 < n <= 2**53-1


def identifier(value):
    return isinstance(value, str) and bool(GUID.fullmatch(value))


def valid_disk(disk):
    if (not isinstance(disk, dict) or not identifier(disk.get("uuid"))
            or not isinstance(disk.get("name"), str)
            or not all(number(disk.get(k)) for k in ("sector_bytes", "total_sectors", "first_usable_lba", "last_usable_lba"))
            or disk["sector_bytes"] not in (512, 4096)
            or not disk["first_usable_lba"] < disk["last_usable_lba"] < disk["total_sectors"]
            or not isinstance(disk.get("partitions"), list)):
        return False
    if (type(disk.get("writable")) is not bool or type(disk.get("removable")) is not bool
            or disk["total_sectors"] * disk["sector_bytes"] > 2**63 - 1
            or len(disk["partitions"]) > 4096):
        return False
    seen = set()
    bounds = []
    for part in disk["partitions"]:
        if (not isinstance(part, dict) or not identifier(part.get("uuid")) or part["uuid"] in seen
                or not identifier(part.get("type_uuid")) or type(part.get("in_use")) is not bool
                or not number(part.get("start_lba")) or not number(part.get("sectors"))
                or not disk["first_usable_lba"] <= part["start_lba"]
                or part["start_lba"] + part["sectors"] > disk["last_usable_lba"] + 1):
            return False
        seen.add(part["uuid"])
        bounds.append((part["start_lba"], part["start_lba"] + part["sectors"]))
    bounds.sort()
    return all(a[1] <= b[0] for a, b in zip(bounds, bounds[1:]))


def valid_plan(report, fixture):
    if (not isinstance(report, dict) or type(report.get("schema_version")) is not int
            or report["schema_version"] != 1 or report.get("source") != ("fixture" if fixture else "live")):
        return False
    plan = report.get("plan")
    if plan is None:
        return isinstance(report.get("blocker"), str) and bool(report["blocker"])
    if (not isinstance(plan, dict) or report.get("blocker") is not None
            or not valid_disk(plan.get("preserve")) or not isinstance(plan.get("windows"), dict)
            or not all(number(plan.get(key)) for key in ("debian_root_start_lba", "debian_root_sectors",
                                                          "capacity_gib", "maximum_gib"))
            or not 32 <= plan["capacity_gib"] <= plan["maximum_gib"] < 2**31
            or plan.get("debian_root_filesystem") != "ext4"):
        return False
    disk, windows = plan["preserve"], plan["windows"]
    parts = {p["uuid"]: p for p in disk["partitions"]}
    if (not disk["writable"] or disk["removable"] or any(p["in_use"] for p in parts.values())
            or windows.get("disk_uuid") != disk["uuid"] or not identifier(windows.get("system_uuid"))
            or not identifier(windows.get("efi_uuid"))
            or parts.get(windows["system_uuid"], {}).get("filesystem") != "ntfs"
            or parts.get(windows["efi_uuid"], {}).get("filesystem") != "vfat"
            or plan["debian_root_sectors"] * disk["sector_bytes"] != plan["capacity_gib"] * 1024**3):
        return False
    start, size = plan["debian_root_start_lba"], plan["debian_root_sectors"]
    if not disk["first_usable_lba"] <= start < start + size <= disk["last_usable_lba"] + 1:
        return False
    if start * disk["sector_bytes"] % 1024**2:
        return False
    shrink = plan.get("windows_shrink")
    if shrink is not None:
        system = parts[windows["system_uuid"]]
        if (not isinstance(shrink, dict) or shrink.get("partition_uuid") != system["uuid"]
                or not number(shrink.get("new_sectors")) or not number(shrink.get("original_sectors"))
                or not shrink["new_sectors"] < shrink["original_sectors"] == system["sectors"]
                or start != system["start_lba"] + shrink["new_sectors"]):
            return False
    return all((shrink and p["uuid"] == windows["system_uuid"]) or
               start >= p["start_lba"] + p["sectors"] or start + size <= p["start_lba"]
               for p in parts.values())


def valid_assessment(report):
    if not isinstance(report, dict) or not isinstance(report.get("evidence"), dict):
        return False
    evidence = report["evidence"]
    if (evidence.get("source") != "live" or evidence.get("schema_version") != 1
            or not isinstance(evidence.get("disks"), list) or not all(map(valid_disk, evidence["disks"]))
            or not isinstance(evidence.get("windows"), list)
            or not all(isinstance(report.get(k), list) for k in ("profiles", "apps", "drives", "problems"))
            or not all(isinstance(m, str) for m in report["problems"])):
        return False
    disks = {disk["uuid"]: disk for disk in evidence["disks"]}
    if (len(disks) != len(evidence["disks"]) or type(evidence.get("layout_complete")) is not bool
            or type(evidence["schema_version"]) is not int):
        return False
    for windows in evidence["windows"]:
        if not isinstance(windows, dict) or not all(identifier(windows.get(k)) for k in
                                                    ("disk_uuid", "efi_uuid", "system_uuid")):
            return False
        parts = {p["uuid"]: p for p in disks.get(windows["disk_uuid"], {}).get("partitions", [])}
        if (parts.get(windows["system_uuid"], {}).get("filesystem") != "ntfs"
                or parts.get(windows["efi_uuid"], {}).get("filesystem") != "vfat"):
            return False
    findings = report.get("findings", [])
    if not isinstance(findings, list) or not all(
            isinstance(f, dict) and f.get("severity") in ("blocking", "recoverable", "warning", "info")
            and all(isinstance(f.get(k), str) and f[k] for k in ("evidence", "action", "device", "code"))
            for f in findings):
        return False
    recovery = report.get("recovery")
    if recovery is not None and (not isinstance(recovery, dict) or not number(recovery.get("capacity"))
            or not number(recovery.get("start")) or not number(recovery.get("count"))
            or not isinstance(recovery.get("token"), str) or not re.fullmatch("[0-9a-f]{64}", recovery["token"])):
        return False
    for drive in report["drives"]:
        if (not isinstance(drive, dict) or not isinstance(drive.get("letter"), str)
                or not DRIVE.fullmatch(drive["letter"]) or type(drive.get("system")) is not bool
                or not identifier(drive.get("partition_uuid")) or not isinstance(drive.get("filesystem_uuid"), str)):
            return False
    for profile in report["profiles"]:
        if (not isinstance(profile, dict) or not valid_profile(profile.get("path"))
                or not isinstance(profile.get("name"), str) or not isinstance(profile.get("folders"), list)
                or not all(name in FOLDERS for name in profile["folders"])
                or not isinstance(profile.get("locations", {}), dict)):
            return False
        for name, row in profile.get("locations", {}).items():
            if (name not in FOLDERS or not isinstance(row, dict) or not isinstance(row.get("drive"), str)
                    or not DRIVE.fullmatch(row["drive"]) or not allowed_folder(row.get("path"), profile["path"])):
                return False
    return all(isinstance(a, dict) and all(isinstance(a.get(key), str) for key in ("name", "windows_name", "match"))
               and (a.get("package") is None or isinstance(a.get("package"), str)) for a in report["apps"])
