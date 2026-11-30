//! Plan Debian installation in existing unallocated GPT space.

use crate::{Firmware, ScanSource};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub const SETUP_SCHEMA_VERSION: u32 = 1;
pub const MINIMUM_GIB: u64 = 32;
pub const RECOMMENDED_GIB: u64 = 64;
const GIB: u64 = 1024 * 1024 * 1024;
const MIB: u64 = 1024 * 1024;
const EFI_TYPE: &str = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b";
const BASIC_DATA_TYPE: &str = "ebd0a0a2-b9e5-4433-87c0-68b6b72699c7";

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SecureBoot {
    Disabled,
    Enabled,
    Unsupported,
    Unknown,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum WindowsRelease {
    Windows10,
    Windows11,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Partition {
    pub uuid: String,
    pub type_uuid: String,
    pub start_lba: u64,
    pub sectors: u64,
    pub filesystem: Option<String>,
    #[serde(default)]
    pub filesystem_uuid: Option<String>,
    pub in_use: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GptDisk {
    pub uuid: String,
    pub name: String,
    pub sector_bytes: u64,
    pub total_sectors: u64,
    pub first_usable_lba: u64,
    pub last_usable_lba: u64,
    pub writable: bool,
    pub removable: bool,
    pub partitions: Vec<Partition>,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct WindowsInstallation {
    pub disk_uuid: String,
    pub system_uuid: String,
    pub efi_uuid: String,
    pub release: WindowsRelease,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SetupEvidence {
    pub schema_version: u32,
    pub source: ScanSource,
    pub firmware: Firmware,
    pub secure_boot: SecureBoot,
    pub layout_complete: bool,
    pub disks: Vec<GptDisk>,
    pub windows: Vec<WindowsInstallation>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SetupBlocker {
    UnsupportedEvidenceVersion,
    UefiRequired,
    SecureBootNeedsReview,
    LayoutUnverified,
    WindowsNotVerified,
    MultipleWindowsInstallations,
    UnsupportedDisk,
    DiskInUse,
    InsufficientUnallocatedSpace,
    RequestedCapacityUnavailable,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct InstallationPlan {
    pub preserve: GptDisk,
    pub windows: WindowsInstallation,
    pub windows_efi_path: &'static str,
    pub windows_grub_entry: String,
    pub debian_root_start_lba: u64,
    pub debian_root_sectors: u64,
    pub debian_root_filesystem: &'static str,
    pub capacity_gib: u64,
    pub maximum_gib: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct SetupProposal {
    pub schema_version: u32,
    pub source: ScanSource,
    pub blocker: Option<SetupBlocker>,
    pub maximum_gib: Option<u64>,
    pub plan: Option<InstallationPlan>,
}

pub fn propose(evidence: &SetupEvidence, requested_gib: Option<u64>) -> SetupProposal {
    let mut proposal = SetupProposal {
        schema_version: SETUP_SCHEMA_VERSION,
        source: evidence.source,
        blocker: None,
        maximum_gib: None,
        plan: None,
    };
    match plan(evidence, requested_gib, &mut proposal.maximum_gib) {
        Ok(plan) => proposal.plan = Some(plan),
        Err(blocker) => proposal.blocker = Some(blocker),
    }
    proposal
}

fn plan(
    evidence: &SetupEvidence,
    requested_gib: Option<u64>,
    maximum_gib: &mut Option<u64>,
) -> Result<InstallationPlan, SetupBlocker> {
    use SetupBlocker::*;

    if evidence.schema_version != SETUP_SCHEMA_VERSION {
        return Err(UnsupportedEvidenceVersion);
    }
    if evidence.firmware != Firmware::Uefi {
        return Err(UefiRequired);
    }
    if !matches!(
        evidence.secure_boot,
        SecureBoot::Disabled | SecureBoot::Unsupported
    ) {
        return Err(SecureBootNeedsReview);
    }
    if !evidence.layout_complete {
        return Err(LayoutUnverified);
    }
    let windows = match evidence.windows.as_slice() {
        [] => return Err(WindowsNotVerified),
        [windows] => windows,
        _ => return Err(MultipleWindowsInstallations),
    };

    let mut all_ids = BTreeSet::new();
    for disk in &evidence.disks {
        if !valid_guid(&disk.uuid) || !all_ids.insert(disk.uuid.as_str()) {
            return Err(LayoutUnverified);
        }
        for partition in &disk.partitions {
            if !valid_guid(&partition.uuid)
                || !valid_guid(&partition.type_uuid)
                || !all_ids.insert(partition.uuid.as_str())
            {
                return Err(LayoutUnverified);
            }
        }
    }
    let mut disk = evidence
        .disks
        .iter()
        .find(|disk| disk.uuid == windows.disk_uuid)
        .ok_or(LayoutUnverified)?
        .clone();
    if !disk.writable || disk.removable || !matches!(disk.sector_bytes, 512 | 4096) {
        return Err(UnsupportedDisk);
    }
    if disk.partitions.iter().any(|partition| partition.in_use) {
        return Err(DiskInUse);
    }
    if !disk.partitions.iter().any(|p| {
        p.uuid == windows.system_uuid
            && p.type_uuid == BASIC_DATA_TYPE
            && p.filesystem.as_deref() == Some("ntfs")
    }) {
        return Err(WindowsNotVerified);
    }
    let efi = disk
        .partitions
        .iter()
        .find(|p| {
            p.uuid == windows.efi_uuid
                && p.type_uuid == EFI_TYPE
                && p.filesystem.as_deref() == Some("vfat")
        })
        .ok_or(WindowsNotVerified)?;
    let fs_id = efi.filesystem_uuid.as_deref().ok_or(WindowsNotVerified)?;
    if evidence
        .disks
        .iter()
        .flat_map(|disk| &disk.partitions)
        .filter(|partition| {
            partition
                .filesystem_uuid
                .as_deref()
                .is_some_and(|id| id.eq_ignore_ascii_case(fs_id))
        })
        .count()
        != 1
    {
        return Err(LayoutUnverified);
    }
    let windows_grub_entry = windows_grub_entry(fs_id).ok_or(WindowsNotVerified)?;

    disk.partitions.sort_unstable_by_key(|p| p.start_lba);
    let (start, sectors) = largest_aligned_gap(&disk).ok_or(LayoutUnverified)?;
    let maximum = sectors / (GIB / disk.sector_bytes);
    *maximum_gib = Some(maximum);
    if maximum < MINIMUM_GIB {
        return Err(InsufficientUnallocatedSpace);
    }
    let capacity = requested_gib.unwrap_or(maximum.min(RECOMMENDED_GIB));
    if !(MINIMUM_GIB..=maximum).contains(&capacity) {
        return Err(RequestedCapacityUnavailable);
    }
    Ok(InstallationPlan {
        debian_root_start_lba: start,
        debian_root_sectors: capacity * (GIB / disk.sector_bytes),
        debian_root_filesystem: "ext4",
        windows_efi_path: "/EFI/Microsoft/Boot/bootmgfw.efi",
        windows_grub_entry,
        preserve: disk,
        windows: windows.clone(),
        capacity_gib: capacity,
        maximum_gib: maximum,
    })
}

/// Prepare a GRUB menu entry using only a validated FAT volume identifier.
pub fn windows_grub_entry(efi_filesystem_uuid: &str) -> Option<String> {
    let bytes = efi_filesystem_uuid.as_bytes();
    if bytes.len() != 9
        || !bytes.iter().enumerate().all(|(i, c)| {
            if i == 4 {
                *c == b'-'
            } else {
                c.is_ascii_hexdigit()
            }
        })
    {
        return None;
    }
    let uuid = efi_filesystem_uuid.to_ascii_uppercase();
    // The EFI chainloader uses GRUB's root device to locate the startup files.
    Some(format!(
        concat!(
            "menuentry 'Windows Boot Manager' --class windows --class os {{\n",
            "    insmod part_gpt\n",
            "    insmod fat\n",
            "    insmod chain\n",
            "    if search --no-floppy --fs-uuid --set=root {uuid}; then\n",
            "        chainloader /EFI/Microsoft/Boot/bootmgfw.efi\n",
            "    fi\n",
            "}}\n",
        ),
        uuid = uuid
    ))
}

fn largest_aligned_gap(disk: &GptDisk) -> Option<(u64, u64)> {
    let last_exclusive = disk.last_usable_lba.checked_add(1)?;
    if disk.first_usable_lba < 2
        || disk.first_usable_lba >= last_exclusive
        || last_exclusive >= disk.total_sectors
    {
        return None;
    }
    let alignment = MIB / disk.sector_bytes;
    let mut cursor = disk.first_usable_lba;
    let mut best = (cursor, 0);
    for next in disk.partitions.iter().map(Some).chain([None]) {
        let end = next.map_or(last_exclusive, |partition| partition.start_lba);
        if end < cursor || end > last_exclusive {
            return None;
        }
        let aligned = cursor.div_ceil(alignment).checked_mul(alignment)?;
        let usable = end.saturating_sub(aligned);
        if usable > best.1 {
            best = (aligned, usable);
        }
        if let Some(partition) = next {
            cursor = end.checked_add(partition.sectors)?;
            if partition.sectors == 0 || cursor > last_exclusive {
                return None;
            }
        }
    }
    Some(best)
}

fn valid_guid(value: &str) -> bool {
    value.len() == 36
        && value != "00000000-0000-0000-0000-000000000000"
        && value.bytes().enumerate().all(|(index, byte)| {
            if matches!(index, 8 | 13 | 18 | 23) {
                byte == b'-'
            } else {
                byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte)
            }
        })
}
