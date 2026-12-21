use std::collections::BTreeMap;

use move_core::plan::{GptDisk, Partition, SecureBoot, SetupEvidence, WindowsInstallation};
use move_core::{Firmware, ScanSource};
use serde::{Deserialize, Serialize};
use serde_json::Value;

const EFI_TYPE: &str = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b";
const LINUX_TYPES: [&str; 2] = [
    "0fc63daf-8483-4772-8e79-3d69d8477de4",
    "4f68bce3-e8cd-4db1-96e7-fbcaf984b709",
];

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    proposal: Proposal,
    assessment: SetupEvidence,
}

#[derive(Deserialize)]
struct Proposal {
    schema_version: u32,
    source: ScanSource,
    blocker: Option<serde_json::Value>,
    plan: Option<Plan>,
}

#[derive(Deserialize)]
struct Plan {
    preserve: GptDisk,
    windows: WindowsInstallation,
    debian_root_start_lba: u64,
    debian_root_sectors: u64,
    debian_root_filesystem: String,
    windows_shrink: Option<Shrink>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Shrink {
    partition_uuid: String,
    original_sectors: u64,
    new_sectors: u64,
}

pub fn approve(note: Value) -> Result<Value, &'static str> {
    let review = "Review the setup and confirm your backup before installing.";
    let fields = note.as_object().ok_or(review)?;
    let required = ["proposal", "share", "backup_acknowledged"];
    let booleans = [
        "basic_graphics",
        "resize_checked",
        "resize_acknowledged",
        "windows_first",
    ];
    if !required.iter().all(|key| fields.contains_key(*key))
        || fields.keys().any(|key| {
            !required.contains(&key.as_str())
                && !booleans.contains(&key.as_str())
                && !matches!(key.as_str(), "appbridge" | "signature" | "resume")
        })
        || note["backup_acknowledged"] != true
        || booleans
            .iter()
            .any(|key| fields.get(*key).is_some_and(|value| !value.is_boolean()))
    {
        return Err(review);
    }
    let proposal = &note["proposal"];
    let error = "The installer needs a reviewed live disk layout.";
    let plan = proposal["plan"]
        .as_object()
        .filter(|plan| !plan.is_empty())
        .ok_or(error)?;
    if proposal["schema_version"].as_u64() != Some(1)
        || proposal["source"] != "live"
        || !proposal["blocker"].is_null()
    {
        return Err(error);
    }
    if plan
        .get("windows_shrink")
        .is_some_and(|resize| !resize.is_null())
        && (note["resize_checked"] != true || note["resize_acknowledged"] != true)
    {
        return Err("Review and confirm the Windows resize before installing.");
    }
    if let Some(resume) = fields.get("resume") {
        if !resume
            .as_str()
            .is_some_and(|s| s.len() == 64 && s.bytes().all(|c| c.is_ascii_hexdigit()))
            || !proposal["plan"]["windows_shrink"].is_null()
        {
            return Err(review);
        }
    }
    if let Some(sig) = fields.get("signature") {
        let p = &proposal["plan"];
        let conditional = sig["kind"] == "ext_after_resize";
        if sig.as_object().map(|o| o.len()) != Some(6)
            || sig["disk"] != p["preserve"]["uuid"]
            || sig["sector"] != p["preserve"]["sector_bytes"]
            || !matches!(sig["sector"].as_u64(), Some(512 | 4096))
            || sig["start"] != p["debian_root_start_lba"]
            || sig["count"] != p["debian_root_sectors"]
            || sig["start"].as_u64().unwrap_or(0) == 0
            || sig["count"].as_u64().unwrap_or(0) == 0
            || conditional == p["windows_shrink"].is_null()
            || if conditional {
                sig["fingerprint"] != ""
            } else {
                !matches!(
                    sig["kind"].as_str(),
                    Some("ext4" | "ext3" | "ext2" | "xfs" | "ntfs")
                ) || !sig["fingerprint"]
                    .as_str()
                    .is_some_and(|s| s.len() == 64 && s.bytes().all(|c| c.is_ascii_hexdigit()))
            }
        {
            return Err(
                "Review the exact installation region before clearing old filesystem markers.",
            );
        }
    }
    Ok(note)
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Mounts {
    firmware_type: &'static str,
    efi_system_partition: &'static str,
    partitions: [Mount; 2],
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Mount {
    device: String,
    partuuid: String,
    uuid: String,
    claimed: bool,
    fs: &'static str,
    fs_name: &'static str,
    mount_point: &'static str,
}

fn hex_segments(id: &str, lengths: &[usize], uppercase: bool) -> bool {
    let segments: Vec<_> = id.split('-').collect();
    segments.len() == lengths.len()
        && segments.iter().zip(lengths).all(|(segment, length)| {
            segment.len() == *length
                && segment.bytes().all(|byte| {
                    byte.is_ascii_hexdigit() && (uppercase || !byte.is_ascii_uppercase())
                })
        })
}

fn mount(partition: &Partition, efi: bool) -> Result<Mount, &'static str> {
    let (fs, mount_point) = if efi {
        ("fat32", "/boot/efi")
    } else {
        ("ext4", "/")
    };
    let uuid = partition.filesystem_uuid.as_ref().filter(|id| {
        if efi {
            hex_segments(id, &[4, 4], true)
        } else {
            hex_segments(id, &[8, 4, 4, 4, 12], false)
        }
    });
    match uuid {
        Some(uuid)
            if !partition.in_use && hex_segments(&partition.uuid, &[8, 4, 4, 4, 12], false) =>
        {
            Ok(Mount {
                device: format!("/dev/disk/by-partuuid/{}", partition.uuid),
                partuuid: partition.uuid.clone(),
                uuid: uuid.clone(),
                claimed: true,
                fs,
                fs_name: fs,
                mount_point,
            })
        }
        _ => Err("An installation mount could not be identified safely."),
    }
}

pub fn verify(request: Request) -> Result<Mounts, &'static str> {
    let Request {
        proposal,
        assessment,
    } = request;
    if proposal.schema_version != 1
        || proposal.source != ScanSource::Live
        || proposal.blocker.is_some()
        || assessment.schema_version != 1
        || assessment.source != ScanSource::Live
        || !assessment.layout_complete
        || assessment.firmware != Firmware::Uefi
        || !matches!(
            assessment.secure_boot,
            SecureBoot::Disabled | SecureBoot::Unsupported
        )
    {
        return Err("The setup proposal and storage assessment require a fresh live check.");
    }
    let mut plan = proposal
        .plan
        .ok_or("The reviewed storage plan is missing.")?;
    let mut candidates = assessment
        .disks
        .iter()
        .filter(|disk| disk.uuid == plan.preserve.uuid);
    let disk = candidates
        .next()
        .ok_or("The reviewed Windows drive could not be identified.")?;
    if candidates.next().is_some()
        || assessment.windows.as_slice() != std::slice::from_ref(&plan.windows)
        || plan.windows.disk_uuid != plan.preserve.uuid
    {
        return Err("The reviewed Windows drive or startup files changed.");
    }
    if disk.name != plan.preserve.name
        || disk.sector_bytes != plan.preserve.sector_bytes
        || disk.total_sectors != plan.preserve.total_sectors
        || disk.first_usable_lba != plan.preserve.first_usable_lba
        || disk.last_usable_lba != plan.preserve.last_usable_lba
        || disk.writable != plan.preserve.writable
        || disk.removable != plan.preserve.removable
    {
        return Err("The reviewed drive geometry changed.");
    }
    if let Some(resize) = plan.windows_shrink {
        let valid = "The reviewed Windows partition change is invalid.";
        let windows = plan
            .preserve
            .partitions
            .iter_mut()
            .find(|part| part.uuid == plan.windows.system_uuid)
            .ok_or(valid)?;
        if resize.partition_uuid != windows.uuid
            || resize.original_sectors != windows.sectors
            || resize.new_sectors == 0
            || resize.new_sectors >= windows.sectors
            || windows.start_lba.checked_add(resize.new_sectors) != Some(plan.debian_root_start_lba)
        {
            return Err(valid);
        }
        windows.sectors = resize.new_sectors;
    }
    let previous: BTreeMap<_, _> = plan
        .preserve
        .partitions
        .iter()
        .map(|p| (&p.uuid, p))
        .collect();
    let current: BTreeMap<_, _> = disk.partitions.iter().map(|p| (&p.uuid, p)).collect();
    if previous.len() != plan.preserve.partitions.len()
        || current.len() != disk.partitions.len()
        || previous
            .iter()
            .any(|(uuid, part)| current.get(uuid) != Some(part))
    {
        return Err("An existing Windows partition changed.");
    }
    let mut added = current
        .iter()
        .filter(|(uuid, _)| !previous.contains_key(*uuid));
    let error = "The new Debian partition could not be identified uniquely.";
    let (_, root) = added.next().ok_or(error)?;
    if added.next().is_some() {
        return Err(error);
    }
    let efi = previous
        .get(&plan.windows.efi_uuid)
        .ok_or("The reviewed startup partition is missing.")?;
    if root.start_lba != plan.debian_root_start_lba
        || root.sectors != plan.debian_root_sectors
        || root.filesystem.as_deref() != Some("ext4")
        || plan.debian_root_filesystem != "ext4"
        || !LINUX_TYPES.contains(&root.type_uuid.as_str())
        || efi.type_uuid != EFI_TYPE
        || efi.filesystem.as_deref() != Some("vfat")
    {
        return Err("The Debian or startup partition differs from the reviewed plan.");
    }
    let published = [mount(root, false)?, mount(efi, true)?];
    for selected in &published {
        let parts = || assessment.disks.iter().flat_map(|disk| &disk.partitions);
        let matching_fs = parts()
            .filter_map(|part| part.filesystem_uuid.as_ref())
            .filter(|id| id.eq_ignore_ascii_case(&selected.uuid))
            .count();
        let matching_part = parts()
            .filter(|part| part.uuid.eq_ignore_ascii_case(&selected.partuuid))
            .count();
        if matching_fs != 1 || matching_part != 1 {
            return Err("The installation filesystem identifier is ambiguous.");
        }
    }
    Ok(Mounts {
        firmware_type: "efi",
        efi_system_partition: "/boot/efi",
        partitions: published,
    })
}
