//! Read-only Linux storage inventory and synthetic-fixture decoding.

use std::collections::BTreeSet;
use std::fmt;
use std::io::Read;

use move_core::{
    BlockDevice, DeviceIdentifiers, DeviceKind, Finding, FindingCode, Firmware, PartitionGeometry,
    SCAN_SCHEMA_VERSION, ScanReport, ScanSource, Severity,
};
use serde::Deserialize;

const MAX_INPUT_BYTES: u64 = 8 * 1024 * 1024;
const LINUX_SECTOR_BYTES: u64 = 512;
const MICROSOFT_BASIC_DATA: &str = "ebd0a0a2-b9e5-4433-87c0-68b6b72699c7";
const MICROSOFT_LDM_METADATA: &str = "5808c8aa-7e8f-42e0-85d2-e1e90434cfb3";
const MICROSOFT_LDM_DATA: &str = "af9b60a0-1431-4f62-bc68-3311714a69ad";

#[derive(Debug)]
pub enum ScanError {
    InvalidInput,
    InputTooLarge,
    InputUnreadable,
    ProbeUnavailable,
    ProbeFailed,
    PlatformUnsupported,
}

impl ScanError {
    pub fn code(&self) -> &'static str {
        match self {
            Self::InvalidInput => "invalid_input",
            Self::InputTooLarge => "input_too_large",
            Self::InputUnreadable => "input_unreadable",
            Self::ProbeUnavailable => "probe_unavailable",
            Self::ProbeFailed => "probe_failed",
            Self::PlatformUnsupported => "platform_unsupported",
        }
    }
}

impl fmt::Display for ScanError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::InvalidInput => "Storage inventory has an invalid format or device geometry.",
            Self::InputTooLarge => "Storage inventory exceeds the 8 MiB diagnostic limit.",
            Self::InputUnreadable => "Could not read the storage inventory.",
            Self::ProbeUnavailable => "The Linux lsblk tool is unavailable.",
            Self::ProbeFailed => "Linux could not inventory the available storage. Retry the scan.",
            Self::PlatformUnsupported => {
                "Live discovery requires Linux. Use a fixture on this platform."
            }
        })
    }
}

impl std::error::Error for ScanError {}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Fixture {
    schema_version: u32,
    firmware: Firmware,
    lsblk: Lsblk,
}

#[derive(Deserialize)]
struct Lsblk {
    blockdevices: Vec<RawDevice>,
}

#[derive(Deserialize)]
struct RawDevice {
    kname: String,
    #[serde(rename = "type")]
    kind: String,
    path: Option<String>,
    size: u64,
    pttype: Option<String>,
    ptuuid: Option<String>,
    parttype: Option<String>,
    partuuid: Option<String>,
    fstype: Option<String>,
    uuid: Option<String>,
    wwn: Option<String>,
    start: Option<u64>,
    #[serde(rename = "log-sec")]
    logical_sector_bytes: Option<u32>,
    ro: bool,
    rm: bool,
    tran: Option<String>,
    mountpoints: Option<Vec<Option<String>>>,
    #[serde(default)]
    children: Vec<RawDevice>,
}

fn read_inventory(reader: impl Read) -> Result<Vec<u8>, ScanError> {
    let mut bytes = Vec::new();
    reader
        .take(MAX_INPUT_BYTES + 1)
        .read_to_end(&mut bytes)
        .map_err(|_| ScanError::InputUnreadable)?;
    if bytes.len() as u64 > MAX_INPUT_BYTES {
        return Err(ScanError::InputTooLarge);
    }
    Ok(bytes)
}

/// Decode a versioned synthetic fixture. This function only reads the supplied input.
pub fn scan_fixture(reader: impl Read, include_identifiers: bool) -> Result<ScanReport, ScanError> {
    let bytes = read_inventory(reader)?;
    let fixture: Fixture = serde_json::from_slice(&bytes).map_err(|_| ScanError::InvalidInput)?;
    if fixture.schema_version != SCAN_SCHEMA_VERSION {
        return Err(ScanError::InvalidInput);
    }
    report(
        fixture.lsblk,
        ScanSource::Fixture,
        fixture.firmware,
        include_identifiers,
    )
}

/// Run the fixed util-linux metadata probe without shell expansion or elevated privileges.
#[cfg(target_os = "linux")]
pub fn scan_live(include_identifiers: bool) -> Result<ScanReport, ScanError> {
    use std::process::{Command, Stdio};

    let firmware = match std::fs::metadata("/sys/firmware/efi") {
        Ok(metadata) if metadata.is_dir() => Firmware::Uefi,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Firmware::LegacyOrUnavailable,
        _ => Firmware::Unknown,
    };
    let mut child = Command::new("/usr/bin/lsblk")
        .args([
            "--json",
            "--bytes",
            "--tree",
            "--properties-by",
            "udev,none",
            "--output",
            "KNAME,TYPE,PATH,SIZE,PTTYPE,PTUUID,PARTTYPE,PARTUUID,FSTYPE,UUID,WWN,START,LOG-SEC,RO,RM,TRAN,MOUNTPOINTS",
        ])
        .env_clear()
        .env("LC_ALL", "C")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| ScanError::ProbeUnavailable)?;
    let output = read_inventory(child.stdout.take().ok_or(ScanError::ProbeFailed)?);
    if output.is_err() {
        let _ = child.kill();
    }
    let status = child.wait().map_err(|_| ScanError::ProbeFailed)?;
    let output = output?;
    if !status.success() {
        return Err(ScanError::ProbeFailed);
    }
    let layout = serde_json::from_slice(&output).map_err(|_| ScanError::InvalidInput)?;
    report(layout, ScanSource::Live, firmware, include_identifiers)
}

#[cfg(not(target_os = "linux"))]
pub fn scan_live(_include_identifiers: bool) -> Result<ScanReport, ScanError> {
    Err(ScanError::PlatformUnsupported)
}

fn report(
    layout: Lsblk,
    source: ScanSource,
    firmware: Firmware,
    include_identifiers: bool,
) -> Result<ScanReport, ScanError> {
    let devices = layout
        .blockdevices
        .into_iter()
        .map(|raw| device(raw, include_identifiers))
        .collect::<Result<Vec<_>, _>>()?;
    let mut findings = Vec::new();
    if firmware != Firmware::Uefi {
        findings.push(Finding {
            code: FindingCode::UefiNotVerified,
            severity: Severity::AttentionRequired,
            device: None,
        });
    }
    if !devices.iter().any(|device| device.kind == DeviceKind::Disk) {
        findings.push(Finding {
            code: FindingCode::NoDisksObserved,
            severity: Severity::AttentionRequired,
            device: None,
        });
    }
    classify(&devices, &mut BTreeSet::new(), &mut findings);
    Ok(ScanReport {
        schema_version: SCAN_SCHEMA_VERSION,
        source,
        firmware,
        devices,
        findings,
    })
}

fn device(raw: RawDevice, include_identifiers: bool) -> Result<BlockDevice, ScanError> {
    if raw.kname.is_empty() || raw.kname.chars().any(char::is_control) {
        return Err(ScanError::InvalidInput);
    }
    let kind = match raw.kind.as_str() {
        "disk" => DeviceKind::Disk,
        "part" => DeviceKind::Partition,
        "rom" => DeviceKind::Optical,
        "loop" => DeviceKind::Loop,
        "lvm" | "crypt" | "dm" | "mpath" | "md" => DeviceKind::ComplexStorage,
        value if value.starts_with("raid") => DeviceKind::ComplexStorage,
        _ => DeviceKind::Other,
    };
    let geometry = match (kind == DeviceKind::Partition, raw.start) {
        (true, Some(sector)) => {
            let start_bytes = sector
                .checked_mul(LINUX_SECTOR_BYTES)
                .ok_or(ScanError::InvalidInput)?;
            start_bytes
                .checked_add(raw.size)
                .ok_or(ScanError::InvalidInput)?;
            Some(PartitionGeometry {
                start_bytes,
                length_bytes: raw.size,
            })
        }
        _ => None,
    };
    let mount_points = raw
        .mountpoints
        .map(|points| points.into_iter().flatten().collect::<Vec<_>>());
    let mounted = mount_points.as_ref().map(|points| !points.is_empty());
    let identifiers = include_identifiers.then_some(DeviceIdentifiers {
        device_path: raw.path,
        partition_table_uuid: raw.ptuuid,
        partition_uuid: raw.partuuid,
        filesystem_uuid: raw.uuid,
        wwn: raw.wwn,
        mount_points,
    });
    let children = raw
        .children
        .into_iter()
        .map(|child| device(child, include_identifiers))
        .collect::<Result<_, _>>()?;
    Ok(BlockDevice {
        kernel_name: raw.kname,
        kind,
        size_bytes: raw.size,
        partition_table: token(raw.pttype),
        partition_type: token(raw.parttype),
        filesystem: token(raw.fstype),
        geometry,
        logical_sector_bytes: raw.logical_sector_bytes,
        read_only: raw.ro,
        removable: raw.rm,
        transport: token(raw.tran),
        mounted,
        identifiers,
        children,
    })
}

fn token(value: Option<String>) -> Option<String> {
    value
        .filter(|value| {
            !value.is_empty()
                && value
                    .bytes()
                    .all(|c| c.is_ascii_alphanumeric() || b"-_+.".contains(&c))
        })
        .map(|value| value.to_ascii_lowercase())
}

fn classify(devices: &[BlockDevice], seen: &mut BTreeSet<String>, findings: &mut Vec<Finding>) {
    for device in devices {
        if seen.insert(device.kernel_name.clone()) {
            let filesystem = device.filesystem.as_deref();
            let partition_type = device.partition_type.as_deref();
            let evidence = if filesystem == Some("bitlocker") {
                Some((FindingCode::BitlockerSignature, Severity::Unsupported))
            } else if device.kind == DeviceKind::ComplexStorage
                || matches!(
                    filesystem,
                    Some(
                        "linux_raid_member" | "isw_raid_member" | "ddf_raid_member" | "ldm2_member"
                    )
                )
                || matches!(
                    partition_type,
                    Some(MICROSOFT_LDM_METADATA | MICROSOFT_LDM_DATA | "0x42")
                )
            {
                Some((FindingCode::ComplexStorage, Severity::Unsupported))
            } else if device.kind == DeviceKind::Disk
                && device
                    .partition_table
                    .as_deref()
                    .is_some_and(|table| table != "gpt")
            {
                Some((FindingCode::NonGptDisk, Severity::Unsupported))
            } else if device.kind == DeviceKind::Partition
                && filesystem == Some("ntfs")
                && matches!(partition_type, None | Some(MICROSOFT_BASIC_DATA | "0x7"))
            {
                Some((FindingCode::NtfsCandidate, Severity::AttentionRequired))
            } else {
                None
            };
            if let Some((code, severity)) = evidence {
                findings.push(Finding {
                    code,
                    severity,
                    device: Some(device.kernel_name.clone()),
                });
            }
        }
        classify(&device.children, seen, findings);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_normalizes_valid_display_metadata() {
        assert_eq!(
            token(Some("BitLocker".to_owned())).as_deref(),
            Some("bitlocker")
        );
        assert_eq!(
            token(Some("isw_raid_member".to_owned())).as_deref(),
            Some("isw_raid_member")
        );
        assert_eq!(token(Some("GPT\u{1b}[31m".to_owned())), None);
        assert_eq!(token(Some("".to_owned())), None);
    }

    #[test]
    fn an_empty_uefi_inventory_requires_attention() {
        let inventory = report(
            Lsblk {
                blockdevices: vec![],
            },
            ScanSource::Fixture,
            Firmware::Uefi,
            false,
        )
        .unwrap();
        assert_eq!(
            inventory.findings,
            vec![Finding {
                code: FindingCode::NoDisksObserved,
                severity: Severity::AttentionRequired,
                device: None,
            }]
        );
    }
}
